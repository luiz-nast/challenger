"""O vídeo agrega? Um modelo de linguagem pequeno, no seu computador, lê título e canal e responde.

Só liga se existir `~/.config/challenger/filter.json`:

    {"command": ["llama-server", "-m", "modelo.gguf", ...], "env": {...}, "criteria": "texto"}

O programa sobe quando você abre o YouTube e sai `IDLE` depois que você o deixa (devolve a placa de
vídeo). Só fala com 127.0.0.1. Cada título é perguntado uma vez; dúvida ou erro nunca bloqueia.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import threading
import time
import urllib.request

from . import presence, store

log = logging.getLogger("challenger")
IDLE = 600  # s longe do YouTube até o modelo sair da memória
LOAD_SECONDS = 120  # o modelo tem isso para subir (medido: 7 s; 43 s com o disco ocupado)
RETRY = 60  # s até perguntar de novo depois de um erro
PORT = 18473
GRAMMAR = 'root ::= "PASSA" | "BLOQUEIA"'


class Filter:
    def __init__(self, channels=presence.media_channels, ask=None) -> None:
        self.channels, self.ask = channels, ask or self._ask
        self.config = store.load_filter()
        # shortcut: a chave é só o título; se dois canais usarem o mesmo ("Vlog"), guardar também o canal.
        self.verdicts: dict[str, bool] = store.load_verdicts()  # título -> agrega
        self._asked: dict[str, float] = {}  # título -> quando pode perguntar de novo (inf: na fila)
        self._queue: queue.Queue[str] = queue.Queue()
        self._server: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None

    def blocked(self, title: str) -> bool:
        return bool(self.config) and self.verdicts.get(title) is False

    def warm(self) -> None:
        """Você está no YouTube: o modelo sobe antes do primeiro vídeo e fica enquanto você estiver lá."""
        self.pending({""})

    def pending(self, titles: set[str]) -> set[str]:
        """Põe na fila os títulos novos; devolve os que ainda esperam resposta."""
        if not self.config:
            return set()
        for t in titles - self.verdicts.keys():
            if time.monotonic() >= self._asked.get(t, 0):
                self._asked[t] = float("inf")
                self._queue.put(t)
        if self._thread is None and not self._queue.empty():
            self._thread = threading.Thread(target=self._work, name="challenger-filtro", daemon=True)
            self._thread.start()
        return {t for t in titles - self.verdicts.keys() if self._asked.get(t) == float("inf")}

    def _work(self) -> None:
        while True:
            title = ""
            try:
                title = self._queue.get(timeout=IDLE if self._server else None)
                self._judge(title) if title else self._start()
                self._asked.pop(title, None)
            except queue.Empty:
                self.close()
            except Exception as e:  # noqa: BLE001 - sem modelo, o vídeo passa e o contador segue
                log.warning("Filtro sem resposta (o vídeo passa): %s", e)
                self._asked[title] = time.monotonic() + RETRY

    def _judge(self, title: str) -> None:
        started = time.monotonic()
        channel = self.channels().get(title, "")
        answer = self.ask(f"Título: {title}" + (f"\nCanal: {channel}" if channel else ""))
        if answer not in ("PASSA", "BLOQUEIA"):
            raise ValueError(f"resposta {answer!r}")
        self.verdicts[title] = answer == "PASSA"
        store.save_verdicts(self.verdicts)
        log.info("Filtro: %s em %.1f s", answer, time.monotonic() - started)

    def _post(self, path: str, body: dict | None, timeout: float) -> dict:
        # Sem proxy: o pedido nunca sai do computador.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        request = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", json.dumps(body).encode() if body else None,
                                         {"Content-Type": "application/json"})
        with opener.open(request, timeout=timeout) as reply:
            return json.load(reply)

    def _start(self) -> None:
        if self._server and self._server.poll() is None:
            return
        self._server = subprocess.Popen([*self.config["command"], "--host", "127.0.0.1", "--port", str(PORT)],
                                        env={**os.environ, **self.config.get("env", {})},
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        limit = time.monotonic() + LOAD_SECONDS
        while time.monotonic() < limit and self._server.poll() is None:
            try:
                self._post("/health", None, 1)
                if self._server.poll() is None:  # senão quem respondeu foi outro programa na mesma porta
                    return
            except OSError:
                time.sleep(0.3)
        self.close()
        raise RuntimeError("o modelo não subiu")

    def _ask(self, video: str) -> str:
        self._start()
        reply = self._post("/v1/chat/completions", {
            "messages": [{"role": "system", "content": self.config["criteria"]},
                         {"role": "user", "content": f"{video}\n\nResposta:"}],
            "temperature": 0, "max_tokens": 6, "grammar": GRAMMAR}, 30)
        return reply["choices"][0]["message"]["content"].strip()

    def close(self) -> None:
        server, self._server = self._server, None
        if server:
            server.terminate()
            server.wait(10)
