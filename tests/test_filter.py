"""Filtro de conteúdo com modelo falso: fila, resposta guardada, erro que não classifica."""

import json
import shutil
import sys
import time
import unittest
from unittest import mock

from challenger import filter as filter_mod
from challenger import store
from challenger.filter import Filter

# Servidor mínimo com a mesma conversa do llama-server.
SERVER = """
import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def reply(self, d):
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(d).encode())
    def do_GET(self): self.reply({"status": "ok"})
    def do_POST(self):
        ask = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["messages"][1]["content"]
        self.reply({"choices": [{"message": {"content": "LAZER" if "GTA" in ask else "EDUCATIVO"}}]})
    def log_message(self, *a): pass
HTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
"""


def wait(done, seconds=10):
    limit = time.monotonic() + seconds
    while not done() and time.monotonic() < limit:
        time.sleep(0.02)
    return done()


class FilterTest(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(store.config_file().parent, ignore_errors=True)
        shutil.rmtree(store.state_file().parent, ignore_errors=True)

    def enable(self, command=("modelo",)):
        store.filter_file().parent.mkdir(parents=True, exist_ok=True)
        store.filter_file().write_text(json.dumps({"command": list(command), "criteria": "critério"}))

    def test_off_without_or_with_broken_file(self):
        f = Filter(channels=dict)
        f.pending({"a"})
        self.assertEqual(f._asked, {})
        self.enable(command=())
        f = Filter(channels=dict)
        f.verdicts["a"] = False
        f.pending({"b"})
        self.assertEqual((f._asked, f.leisure("a")), ({}, False))

    def test_asks_once_with_channel_and_remembers(self):
        self.enable()
        asked = []
        f = Filter(channels=lambda: {"Resumo": "Canal X"}, ask=lambda v: asked.append(v) or "LAZER")
        f.pending({"Resumo"})
        self.assertTrue(wait(lambda: f.leisure("Resumo")))
        f.pending({"Resumo"})
        self.assertTrue(wait(lambda: not f._asked))
        self.assertEqual((f._asked, asked), ({}, ["Título: Resumo\nCanal: Canal X"]))
        self.assertTrue(wait(lambda: Filter(channels=dict).leisure("Resumo")))  # o daemon reiniciado lembra

    def test_error_or_odd_answer_never_counts_as_leisure_and_is_asked_again(self):
        self.enable()
        for bad in (mock.Mock(side_effect=OSError("caiu")), mock.Mock(return_value="talvez")):
            with mock.patch.object(filter_mod, "RETRY", 0.05):
                f = Filter(channels=dict, ask=bad)
                f.pending({"a"})
                self.assertTrue(wait(lambda: f._asked["a"] != float("inf")))
                self.assertFalse(f.leisure("a"))
                time.sleep(0.06)
                f.pending({"a"})
                self.assertTrue(wait(lambda: bad.call_count == 2))

    def test_real_process_answers_and_leaves_when_idle(self):
        self.enable([sys.executable, "-c", SERVER])
        with mock.patch.object(filter_mod, "IDLE", 0.3), mock.patch.object(filter_mod, "PORT", 18474):
            f = Filter(channels=dict)
            self.addCleanup(f.close)
            f.warm()
            self.assertTrue(wait(lambda: f._server))
            self.assertEqual(f.verdicts, {})
            f.pending({"Resumo de GTA", "Aula"})
            self.assertTrue(wait(lambda: len(f.verdicts) == 2))
            self.assertEqual(f.verdicts, {"Resumo de GTA": False, "Aula": True})
            self.assertTrue(wait(lambda: f._server is None))
            f.pending({"Outra aula"})  # volta a subir sozinho
            self.assertTrue(wait(lambda: f.verdicts.get("Outra aula")))

    def test_program_that_does_not_start(self):
        self.enable(["/bin/false"])
        f = Filter(channels=dict)
        f.pending({"a"})
        self.assertTrue(wait(lambda: f._asked["a"] != float("inf")))
        self.assertEqual((f.leisure("a"), f._server), (False, None))


if __name__ == "__main__":
    unittest.main()
