"""O Challenger nunca mexe no navegador nem manda nada para fora.

Teste de código: nenhum módulo tem chamada que feche aba ou janela, recarregue, mude URL,
dê play, mate processo ou grave imagem; só `presence.pause` pausa (o vídeo seu de um site em
descanso); a extensão do GNOME só lê as janelas e desenha o véu.
"""

import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = sorted((ROOT / "challenger").glob("*.py"))
EXTENSION = ROOT / "data" / "gnome-extension" / "extension.js"

FORBIDDEN = {
    "fechar/matar processo": r"\bos\.kill\b|\bkillpg\b|\bpkill\b|\bkillall\b|\bsignal\.SIGKILL\b|send_signal",
    "automação de janela": r"xdotool|wmctrl|ydotool|XTest|\.activate\(|\.delete\(|\.minimize\(|move_resize",
    "navegador por dentro": r"remote-debugging|devtools|Page\.reload|chrome\.tabs|webdriver|playwright|selenium|CDP",
    "mexer na mídia (só pausar o vídeo seu, em presence.pause)": r"PlayPause|\"Play\"|\"Stop\"|\"Next\"|OpenUri|\"Seek\"",
    "gravar imagem em disco": r"imwrite|VideoWriter|imencode|\.tofile\(|np\.save|savez",
    "abrir URL": r"webbrowser|xdg-open|gio\", \"open|Gtk\.show_uri|launch_default_for_uri",
    "rede (nada sai do computador)": r"urllib\.request|http\.client|\brequests\b|\bsocket\b|aiohttp|websocket|SocketClient",
}


class SafetyTest(unittest.TestCase):
    def test_python_sources(self):
        self.assertTrue(SOURCES)
        for path in SOURCES:
            text = path.read_text()
            if path.name == "filter.py":  # fala só com o modelo local; ver o teste abaixo
                text = text.replace("urllib.request", "")
            if path.name == "presence.py":  # só `resume`, no clique em Sim; ver o teste abaixo
                text = text.replace('"org.mpris.MediaPlayer2.Player", "Play"', "", 1)
            if path.name == "focus.py":  # fecha a sessão do teclado virtual, não é mídia
                text = text.replace('send("Stop")', "", 1)
            for what, pattern in FORBIDDEN.items():
                self.assertIsNone(re.search(pattern, text), f"{path.name}: {what}")

    def test_only_pause_is_sent_to_media_and_only_in_presence(self):
        hits = {p.name: len(re.findall(r'"Pause"', p.read_text())) for p in SOURCES}
        self.assertEqual({k: v for k, v in hits.items() if v}, {"presence.py": 1})

    def test_play_and_keys_only_answer_your_click(self):
        """Play só no clique em Sim e Alt+← só no clique em Voltar: um lugar no código, um chamador."""
        texts = {p.name: p.read_text() for p in SOURCES}
        self.assertEqual({k: v.count("NotifyKeyboard") for k, v in texts.items() if "NotifyKeyboard" in v}, {"focus.py": 1})
        self.assertEqual(re.findall(r"^ +key\((\w+), \w+\)", texts["focus.py"], re.M), ["ALT", "LEFT", "LEFT", "ALT"])
        code = texts["daemon.py"]
        answer = code[code.index("def _answer"):code.index("def _box")]
        for call in ("self.back()", "self.resume(video)"):
            self.assertEqual((code.count(call), answer.count(call)), (1, 1), call)

    def test_filter_only_talks_to_this_computer(self):
        text = (ROOT / "challenger" / "filter.py").read_text()
        self.assertEqual(re.findall(r"https?://[^/\"{]*", text), ["http://127.0.0.1:"])
        self.assertEqual(len(re.findall(r"urllib\.request\.Request\(", text)), 1)
        self.assertIn("build_opener(urllib.request.ProxyHandler({}))", text)  # nem por proxy
        self.assertNotIn("urlopen", text)
        self.assertEqual(re.findall(r"subprocess\.(\w+)\((.*)", text),
                         [("Popen", '[*self.config["command"], "--host", "127.0.0.1", "--port", str(PORT)],')])
        self.assertNotRegex(text, r"log\.\w+\(.*(title|channel|video)")  # título não vai para o log

    def test_only_subprocess_is_starting_our_own_service(self):
        for path in SOURCES:
            if path.name == "filter.py":
                continue
            for line in path.read_text().splitlines():
                if "subprocess." in line:
                    self.assertIn('["systemctl", "--user", "start", "challenger.service"]', line, path.name)

    def test_browser_history_is_opened_read_only_and_only_for_youtube(self):
        hits = [p.name for p in SOURCES if "sqlite3" in p.read_text()]
        self.assertEqual(hits, ["shorts.py"])
        text = (ROOT / "challenger" / "shorts.py").read_text()
        self.assertEqual(re.findall(r"sqlite3\.connect\((.*)\)", text), ['f"{path.as_uri()}?mode=ro&immutable=1", uri=True'])
        self.assertNotRegex(text, r"\b(INSERT|UPDATE|DELETE|DROP|PRAGMA)\b|log\.")

    def test_gnome_extension_only_reads_and_veils(self):
        """Na janela só lê; o véu é um ator filho do ator dela (desenho do GNOME, não do navegador)."""
        js = EXTENSION.read_text()
        calls = set(re.findall(r"\bw\.(\w+)\(", js))
        self.assertEqual(calls, {"get_wm_class", "get_title", "get_pid", "get_id", "get_frame_rect",
                                 "get_buffer_rect", "connect", "disconnect"})
        self.assertNotRegex(js, r"activate|kill|close|move_|resize|minimize|make_above|raise|focus\(")

    def test_gnome_extension_metadata(self):
        meta = json.loads((EXTENSION.parent / "metadata.json").read_text())
        self.assertEqual(meta["uuid"], "challenger@luiz-nast.github.io")
        self.assertIn("50", meta["shell-version"])
        self.assertIn('EXT_ID=challenger@luiz-nast.github.io', (ROOT / "install.sh").read_text())

    def test_readme_has_what_the_prompt_asks(self):
        readme = (ROOT / "README.md").read_text()
        for needle in ("## Por que existe", "## Como conta o tempo", "Teclado ou mouse", "Vídeo tocando",
                       "Ninguém mexe", "## Regras", "1 h 30 min", "1 h 23 min", "7 min", "15 min",
                       "## Privacidade", "## Instalar e rodar", "inicia sozinho com a", "./install.sh --remove"):
            self.assertIn(needle, readme)

    def test_private_files_are_ignored(self):
        names = ["config.json", "state.json", "filter.json", "verdicts.json", "x.log", "frame.jpg", "frame.png", "a.npy", "state.json.1.2.tmp",
                 "video.webm", "PROMPT.md"]
        r = subprocess.run(["git", "check-ignore", *names], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(sorted(r.stdout.split()), sorted(names))
        r = subprocess.run(["git", "check-ignore", "docs/prints/janela-claro.png"], cwd=ROOT)
        self.assertEqual(r.returncode, 1)  # prints de exemplo vão para o repo

if __name__ == "__main__":
    unittest.main()
