"""É um YouTube Short? O título da janela não diz (é igual ao de um vídeo comum); o endereço sim.

O endereço vem do histórico local do navegador (Chrome e parentes gravam em até ~10 s) ou, no
Firefox, do player de mídia (MPRIS). Só leitura, só as linhas do YouTube, só na memória: nada é
gravado, vai para o log ou sai do computador.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from . import engine, presence

BROWSERS = ("google-chrome", "chromium", "BraveSoftware/Brave-Browser", "microsoft-edge", "vivaldi")
RECENT = 500  # páginas do YouTube, da mais nova para a mais velha
QUERY = """SELECT title, url FROM urls
           WHERE (url >= 'https://www.youtube.com/' AND url < 'https://www.youtube.com0')
              OR (url >= 'https://m.youtube.com/' AND url < 'https://m.youtube.com0')
           ORDER BY last_visit_time DESC LIMIT ?"""


def normal(title: str) -> str:
    """Título comparável: sem contador "(3) ", sem " - YouTube" e com os espaços normalizados."""
    return " ".join(engine.video_title(title).split())


def is_url(url: str) -> bool:
    return "youtube.com/shorts/" in url


class Shorts:
    def __init__(self, root: Path | None = None, media_urls=presence.media_urls) -> None:
        self.root = root or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.media_urls = media_urls
        self._files: dict[Path, tuple] = {}  # histórico -> (carimbo do arquivo, {título: é Short})
        self._windows: dict[int, bool] = {}  # janela -> última resposta certa

    def _history(self, title: str) -> bool | None:
        """O título na visita mais nova; None se não está lá (acabou de abrir, ou janela anônima)."""
        for name in BROWSERS:
            for path in (self.root / name).glob("*/History"):
                try:
                    st = path.stat()
                    stamp = (st.st_mtime_ns, st.st_size)
                    if self._files.get(path, (None,))[0] != stamp:
                        # immutable: não cria trava nem espera o navegador; leitura no meio de uma gravação dá erro.
                        db = sqlite3.connect(f"{path.as_uri()}?mode=ro&immutable=1", uri=True)
                        try:
                            rows = db.execute(QUERY, (RECENT,)).fetchall()
                        finally:
                            db.close()
                        self._files[path] = (stamp, {normal(t): is_url(u) for t, u in reversed(rows)})
                except (OSError, sqlite3.Error):
                    pass  # fica a leitura anterior; tenta de novo no próximo segundo
                if path in self._files and title in self._files[path][1]:
                    return self._files[path][1][title]
        return None

    def title(self, title: str) -> bool | None:
        """`title`: título de um vídeo. None: ainda não dá para saber."""
        title = normal(title)
        if not title or title.lower() == "youtube":  # página inicial, ou Short ainda abrindo
            return None
        for media, url in self.media_urls().items():
            if url and normal(media) == title:
                return is_url(url)
        return self._history(title)

    def window(self, wid: int, title: str) -> bool:
        """A janela `wid`, de título `title` e no YouTube, mostra um Short? Enquanto não dá para
        saber do próximo, vale a última resposta: passar de um Short para outro não abre brecha."""
        tab = engine.tab_title(title)
        if normal(tab).lower() == "youtube":
            self._windows[wid] = False
        elif (known := self.title(tab)) is not None:
            self._windows[wid] = known
        return self._windows.get(wid, False)

    def keep(self, wids: set[int]) -> None:
        """Esquece as janelas que saíram do YouTube ou fecharam."""
        self._windows = {w: s for w, s in self._windows.items() if w in wids}
