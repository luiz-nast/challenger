"""Short ou vídeo comum: pelo histórico local do navegador (um arquivo de teste) ou pelo MPRIS."""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from challenger.shorts import Shorts


class HistoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "google-chrome", "Default", "History")
        self.path.parent.mkdir(parents=True)
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE urls (url TEXT, title TEXT, last_visit_time INTEGER)")
        self.shorts, self.when = Shorts(root=Path(tmp.name), media_urls=dict), 0

    def visit(self, url, title):
        self.when += 1
        self.db.execute("INSERT INTO urls VALUES (?, ?, ?)", (url, title, self.when))
        self.db.commit()
        os.utime(self.path, ns=(self.when, self.when))

    def test_short_video_and_unknown(self):
        self.visit("https://www.youtube.com/shorts/a", "(3) Curto  #shorts - YouTube")
        self.visit("https://www.youtube.com/watch?v=b", "Aula - YouTube")
        self.visit("https://example.com/youtube.com/shorts/c", "Outro site")
        self.assertIs(self.shorts.title("Curto #shorts"), True)
        self.assertIs(self.shorts.title("Aula"), False)
        self.assertIsNone(self.shorts.title("Outro site"))
        self.assertIsNone(self.shorts.title("Acabou de abrir"))

    def test_same_video_as_short_and_as_video_uses_the_last_visit(self):
        self.visit("https://www.youtube.com/shorts/a", "Curto - YouTube")
        self.assertIs(self.shorts.title("Curto"), True)
        self.visit("https://www.youtube.com/watch?v=a", "Curto - YouTube")
        self.assertIs(self.shorts.title("Curto"), False)

    def test_home_title_never_blocks(self):
        self.visit("https://www.youtube.com/shorts/a", "YouTube")
        self.assertFalse(self.shorts.window(1, "(2) YouTube - Google Chrome"))

    def test_history_is_never_written(self):
        self.visit("https://www.youtube.com/shorts/a", "Curto - YouTube")
        before = self.path.read_bytes()
        self.shorts.title("Curto")
        self.assertEqual((before, [p.name for p in self.path.parent.iterdir()]), (self.path.read_bytes(), ["History"]))

    def test_broken_history_keeps_last_answer(self):
        self.visit("https://www.youtube.com/shorts/a", "Curto - YouTube")
        self.assertIs(self.shorts.title("Curto"), True)
        self.path.write_bytes(b"lixo" * 500)
        self.assertIs(self.shorts.title("Curto"), True)

    def test_firefox_address_from_mpris(self):
        self.shorts.media_urls = lambda: {"Curto": "https://www.youtube.com/shorts/a"}
        self.assertTrue(self.shorts.window(1, "Curto - YouTube — Mozilla Firefox"))


if __name__ == "__main__":
    unittest.main()
