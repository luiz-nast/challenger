"""Daemon com foco falso, presença falsa e relógio falso: o caminho inteiro de um segundo."""

import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from challenger import engine, store
from challenger.daemon import Daemon
from challenger.focus import Focus
from challenger.shorts import Shorts
from tests import DEFAULT_RULES

CHROME, FIREFOX = "google-chrome", "firefox_firefox"
MIN, HOUR = 60, 3600
YT = engine.default_rules()["youtube.com"]["session_minutes"] * MIN  # sessão do YouTube


# Aqui se mede o que foi contado: sem o uso que volta aos poucos (esse está em GiveBackTest e test_engine).
_no_give_back = mock.patch.object(engine, "GIVE_BACK", 10**9)
setUpModule, tearDownModule = _no_give_back.start, _no_give_back.stop


class FakePresence:
    def __init__(self, state="mexendo"):
        self.state, self.samples, self.limits = state, 0, []

    def __call__(self, limit):
        self.samples += 1
        self.limits.append(limit)
        return self.state


class FakeClock:
    def __init__(self, text="2026-11-21 10:00:00"):
        self.now = datetime.strptime(text, "%Y-%m-%d %H:%M:%S").timestamp()

    def __call__(self):
        return self.now


class StubPill:
    def __init__(self):
        self.visible, self.text, self.state = False, None, None

    def show_message(self, text, state):
        self.visible, self.text, self.state = True, text, state

    def hide(self):
        self.visible = False


class StubCover:
    def __init__(self):
        self.visible, self.view, self.shown = False, None, 0

    def show(self, view):
        self.visible, self.view = True, view
        self.shown += 1

    def hide(self):
        self.visible = False


class FakeFilter:
    """`verdicts`: título -> é educativo. Fora dele: ainda na fila do modelo."""
    def __init__(self):
        self.verdicts, self.asked, self.warmed, self.config = {}, set(), 0, True

    def warm(self):
        self.warmed += 1

    def leisure(self, title):
        return self.verdicts.get(title) is False

    def pending(self, titles):
        self.asked |= titles


def fresh():
    # Nunca apaga os arquivos de verdade: só roda com o XDG temporário de tests/__init__.py.
    assert str(store.config_file()).startswith(tempfile.gettempdir()), store.config_file()
    shutil.rmtree(store.config_file().parent, ignore_errors=True)
    shutil.rmtree(store.state_file().parent, ignore_errors=True)


class Harness:
    def __init__(self, who="mexendo", clock=None):
        self.focus = Focus("challenger", "", "")
        self.who, self.clock = FakePresence(who), clock or FakeClock()
        # Outras janelas (id, wm_class, título), mídia tocando e pausada (títulos), véus pedidos à extensão.
        self.behind, self.titles, self.paused, self.veils, self.listing = [], [], [], [], True
        self.pauses = []  # títulos que o daemon mandou pausar
        self.backs, self.resumed = 0, []  # botões da tela: Voltar e Sim
        self.addresses = {}  # título -> endereço, como no histórico do navegador
        self.d = Daemon(ui=False, get_focus=lambda: self.focus, presence=self.who, clock=self.clock,
                        windows=self._windows, veil=self.veils.append, pause=self._pause,
                        back=self._back, resume=self._resume,
                        media=lambda: [(t, True) for t in self.titles] + [(t, False) for t in self.paused])
        self.d.pill, self.d.cover = StubPill(), StubCover()
        self.d.filter = self.content = FakeFilter()
        self.d.shorts = Shorts(root=Path("/nao-existe"), media_urls=lambda: self.addresses)

    def _pause(self, titles):
        """O player pausa: o título sai de `titles` e vai para `paused`."""
        done = [t for t in self.titles if t in titles]
        self.titles = [t for t in self.titles if t not in titles]
        self.paused += done
        self.pauses.append(sorted(titles))
        return done

    def _back(self):
        self.backs += 1
        self.window(CHROME, "YouTube - Google Chrome")

    def _resume(self, title):
        self.resumed.append(title)
        self.paused = [t for t in self.paused if t != title]
        self.titles.append(title)

    def _windows(self):
        """`behind` e a janela em foco (id 1, se ela não for uma das de `behind`)."""
        if not self.listing:
            return None
        f = self.focus
        mine = [] if any(t == f.title for *_, t in self.behind) else [(1, f.wm_class, f.title)]
        return [*self.behind, *mine]

    def window(self, wm_class, title):
        self.focus = Focus("challenger", wm_class, title)

    def run(self, seconds):
        for _ in range(seconds):
            self.d.tick()
            self.clock.now += 1

    def used(self, key):
        return self.d.state["sites"].get(key, {}).get("used", 0)


class StoreTest(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_broken_files_fall_back_to_defaults(self):
        store.config_file().parent.mkdir(parents=True, exist_ok=True)
        store.config_file().write_text('{"rules": {"x.com": {"name": 3}}, "idle_seconds": "30"}')
        store.state_file().parent.mkdir(parents=True, exist_ok=True)
        store.state_file().write_text("{corrompido")
        cfg = store.load_config()
        self.assertEqual(cfg["rules"], engine.default_rules())
        self.assertEqual(cfg["idle_seconds"], store.IDLE_DEFAULT)
        self.assertEqual(store.load_state()["sites"], {})

    def test_bad_values_are_dropped_not_crashed(self):
        store.state_file().parent.mkdir(parents=True, exist_ok=True)
        store.state_file().write_text('{"sites": {"a.com": {"used": null}, "b.com": {"used": "abc"},'
                                      ' "c.com": {"used": 5, "rest_until": 0}}}')
        self.assertEqual(store.load_state()["sites"], {"c.com": {"used": 5, "rest_until": 0.0}})
        store.config_file().parent.mkdir(parents=True, exist_ok=True)
        store.config_file().write_text('{"rules": {"x.com": {"name": "X", "domains": [1],'
                                       ' "session_minutes": 5, "rest_minutes": 5}}}')
        self.assertEqual(store.load_config()["rules"], engine.default_rules())
        Harness().run(1)  # o daemon sobe com o padrão

    def test_default_rules_change_reaches_running_daemon(self):
        """Sem config.json, mudar as regras padrão (como a sessão do YouTube) vale sem reiniciar."""
        import json
        import os

        rules = engine.default_rules()
        path = store.state_file().parent.parent / "default_rules.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rules))
        os.utime(path, (1, 1))
        with mock.patch.object(engine, "DEFAULT_RULES_FILE", path):
            h = Harness()
            rules["youtube.com"]["session_minutes"] = 1
            path.write_text(json.dumps(rules))
            h.window(CHROME, "Vídeo - YouTube - Google Chrome")
            h.run(61)
        self.assertGreater(h.d.state["sites"]["youtube.com"]["rest_until"], 0)

    def test_atomic_write_leaves_no_temp_files(self):
        store.save_state({"sites": {"youtube.com": {"used": 5, "rest_until": 0}}, "live": {}})
        self.assertEqual([p.name for p in store.state_file().parent.iterdir()], ["state.json"])


@mock.patch.object(engine, "GIVE_BACK", 3)
class GiveBackTest(unittest.TestCase):
    def setUp(self):
        fresh()
        self.h = Harness()
        self.h.window(CHROME, "Instagram - Google Chrome")
        self.h.run(60)

    def test_away_gives_back_and_the_site_in_front_does_not(self):
        h = self.h
        h.window("org.gnome.TextEditor", "notas.txt")
        h.run(31)
        self.assertEqual(h.used("instagram.com"), 50)
        h.window(CHROME, "Instagram - Google Chrome")
        h.run(10)
        self.assertEqual(h.used("instagram.com"), 60)

    def test_agent_on_the_site_does_not_hold_your_time(self):
        self.h.who.state = "ausente"
        self.h.run(31)
        self.assertEqual(self.h.used("instagram.com"), 50)

    def test_computer_off_and_locked_screen_give_back(self):
        h = self.h
        h.focus = Focus("locked", locked=True)
        h.run(31)
        self.assertEqual(h.used("instagram.com"), 50)
        h.clock.now += 60  # desligado
        again = Harness(clock=h.clock)
        again.run(1)
        self.assertEqual(again.used("instagram.com"), 30)

    def test_watching_while_the_player_shows_another_video_gives_nothing_back(self):
        fresh()
        with mock.patch.object(engine, "DEFAULT_RULES_FILE", DEFAULT_RULES):
            h = Harness()
            h.window(CHROME, "Aula - YouTube - Google Chrome")
            h.titles = ["Aula"]
            h.run(60)
            h.who.state, h.titles = "video", ["Vídeo da IA"]
            h.run(60)
        self.assertEqual(h.used("youtube.com"), 60)

    def test_without_the_model_youtube_has_one_quota(self):
        fresh()
        with mock.patch.object(engine, "DEFAULT_RULES_FILE", DEFAULT_RULES):
            h = Harness()
            h.content.config = {}
            h.window(CHROME, "YouTube - Google Chrome")
            h.run(HOUR + 5)
        self.assertEqual((h.used("youtube.com"), h.d.cover.visible, h.d.cover.view.title), (HOUR, True, "YouTube em descanso"))

    def test_rest_from_before_midnight_is_over_at_midnight(self):
        fresh()
        h = Harness(clock=FakeClock("2026-11-21 23:52:00"))
        h.window(CHROME, "Instagram - Google Chrome")
        h.run(7 * MIN + 1)
        self.assertTrue(h.d.cover.visible)
        h.run(MIN)
        self.assertFalse(h.d.cover.visible)
        self.assertLessEqual(h.used("instagram.com"), 1)


class CountingTest(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_counts_with_listed_site_in_front(self):
        h = Harness()
        h.window(CHROME, "Vídeo - YouTube - Google Chrome")
        h.run(30)
        self.assertEqual(h.used("youtube.com"), 30)

    def test_other_app_or_other_site_does_not_count(self):
        h = Harness()
        h.window("org.gnome.Nautilus", "YouTube")
        h.run(10)
        h.window(CHROME, "Notícias - G1 - Google Chrome")
        h.run(10)
        self.assertEqual(h.used("youtube.com"), 0)
        self.assertEqual(h.who.samples, 0)  # presença nem foi lida

    def test_chrome_and_firefox_count_the_same(self):
        results = []
        for wm_class, title in ((CHROME, "Login • Instagram - Google Chrome"),
                                (FIREFOX, "Login • Instagram — Mozilla Firefox")):
            fresh()
            h = Harness()
            h.window(wm_class, title)
            h.run(42)
            results.append(h.used("instagram.com"))
        self.assertEqual(results, [42, 42])

    def test_subdomain_title(self):
        h = Harness()
        h.window(CHROME, "m.youtube.com/watch?v=1 - Google Chrome")
        h.run(5)
        h.window(CHROME, "youtu.be/abc - Google Chrome")
        h.run(5)
        self.assertEqual(h.used("youtube.com"), 10)

    def test_no_extension_or_locked_screen_counts_nothing(self):
        h = Harness()
        h.focus = Focus(None)
        h.run(5)
        h.focus = Focus("locked", CHROME, "YouTube - Google Chrome", locked=True)
        h.run(5)
        self.assertEqual(h.used("youtube.com"), 0)


class PresencePathTest(unittest.TestCase):
    def setUp(self):
        fresh()

    def check(self, who, counts):
        h = Harness(who)
        h.window(CHROME, "TikTok - Make Your Day - Google Chrome")
        h.run(10)
        self.assertEqual(h.used("tiktok.com"), 10 if counts else 0, who)
        self.assertEqual(h.d.state["live"]["presence"], who)

    def test_typing_or_mouse(self):
        self.check("mexendo", True)

    def test_video_playing(self):
        self.check("video", True)

    def test_agent_alone(self):
        self.check("ausente", False)

    def test_idle_limit_comes_from_config(self):
        store.config_file().parent.mkdir(parents=True, exist_ok=True)
        store.config_file().write_text('{"idle_seconds": 5}')
        h = Harness()
        h.window(CHROME, "Vídeo - YouTube - Google Chrome")
        h.run(1)
        self.assertEqual(h.who.limits[-1], 5)

    def test_idle_limit_default_without_config(self):
        h = Harness()
        h.window(CHROME, "Vídeo - YouTube - Google Chrome")
        h.run(1)
        self.assertEqual(h.who.limits[-1], store.IDLE_DEFAULT)

    def test_presence_only_while_active_site_in_front(self):
        h = Harness()
        h.window(CHROME, "Pinterest - Google Chrome")
        h.run(7 * MIN)  # até o descanso
        samples = h.who.samples
        h.run(30)  # em descanso, em foco: não precisa perguntar
        self.assertEqual(h.who.samples, samples)


class RestAndOverlayTest(unittest.TestCase):
    def setUp(self):
        fresh()

    def test_pill_while_counting_and_idle_when_empty_room(self):
        h = Harness()
        h.window(CHROME, "Instagram - Google Chrome")
        h.run(3)
        self.assertTrue(h.d.pill.visible)
        self.assertEqual(h.d.pill.text, "Instagram 00:03 / 07:00")
        self.assertEqual(h.d.pill.state, "playing")
        h.who.state = "ausente"
        h.run(1)
        self.assertEqual(h.d.pill.state, "idle")

    def test_cover_shows_in_rest_and_hides_on_switch(self):
        h = Harness()
        h.window(CHROME, "Instagram - Google Chrome")
        h.run(7 * MIN + 1)
        self.assertTrue(h.d.cover.visible)
        self.assertFalse(h.d.pill.visible)
        title, pill = h.d.cover.view.title, h.d.cover.view.pill
        self.assertEqual(title, "Instagram em descanso")
        self.assertEqual(pill, "⛔ Instagram 07:00 / 07:00")
        h.window(CHROME, "Notícias - G1 - Google Chrome")  # outra aba
        h.run(1)
        self.assertFalse(h.d.cover.visible)
        h.window(CHROME, "Instagram - Google Chrome")
        h.run(1)
        self.assertTrue(h.d.cover.visible)
        h.window("org.gnome.TextEditor", "notas.txt")  # outro app
        h.run(1)
        self.assertFalse(h.d.cover.visible)

    def test_focus_on_own_cover_keeps_it(self):
        """Se o clique na tela de descanso desse foco a ela, nada muda: o site continua coberto."""
        h = Harness()
        h.window(CHROME, "Instagram - Google Chrome")
        h.run(7 * MIN + 1)
        self.assertTrue(h.d.cover.visible)
        h.window("Challenger-daemon", "Challenger")
        h.run(2)
        self.assertTrue(h.d.cover.visible)
        h.window("org.gnome.Nautilus", "Pasta")
        h.run(1)
        self.assertFalse(h.d.cover.visible)

    def test_hung_drawing_with_cover_restarts_daemon(self):
        """Tela de descanso por cima e a linha de desenho parada há 10 s: o daemon sai (o systemd religa)."""
        from unittest import mock

        from challenger import daemon as daemon_mod

        class Exited(Exception):
            pass

        h = Harness()
        h.d._cover_on = True  # a linha de desenho deixou a tela por cima
        h.d._rendered_at = -1e9
        h.d.render = lambda: False  # a linha de desenho não roda
        with mock.patch.object(daemon_mod.os, "_exit", side_effect=Exited):
            with self.assertRaises(Exited):
                h.d._work()

    def test_rest_survives_restart(self):
        h = Harness()
        h.window(CHROME, "Vídeo - YouTube - Google Chrome")
        h.run(YT)
        until = h.d.state["sites"]["youtube.com"]["rest_until"]
        self.assertGreater(until, 0)
        # reinício do app 10 min depois: o descanso continua, com o mesmo fim
        clock = FakeClock()
        clock.now = h.clock.now + 10 * MIN
        h2 = Harness(clock=clock)
        h2.window(CHROME, "Vídeo - YouTube - Google Chrome")
        h2.run(1)
        self.assertEqual(h2.d.state["sites"]["youtube.com"]["rest_until"], until)
        self.assertTrue(h2.d.cover.visible)
        self.assertEqual(h2.used("youtube.com"), YT)
        # e libera na hora certa, depois do reinício
        h2.clock.now = until
        h2.run(1)
        self.assertFalse(h2.d.cover.visible)
        self.assertEqual(h2.used("youtube.com"), 1)

    def test_rule_change_through_config_file_waits_for_midnight(self):
        clock = FakeClock("2026-11-21 23:59:00")
        h = Harness(clock=clock)
        cfg = store.load_config()
        wanted = engine.rules_wanted(cfg)
        wanted["instagram.com"]["session_minutes"] = 1
        store.save_config(engine.change_rules(cfg, wanted, "2026-11-21"))
        h.window(CHROME, "Instagram - Google Chrome")
        h.run(60)  # 23:59:00 a 23:59:59: regra antiga (7 min)
        self.assertFalse(engine.status(engine.default_rules(), h.d.state["sites"], "instagram.com", clock.now).resting)
        h.run(1)  # 00:00:00: vale 1 min, e o dia começa do zero
        self.assertEqual((h.used("instagram.com"), h.d.cover.visible), (1, False))
        h.run(59)
        self.assertGreater(h.d.state["sites"]["instagram.com"]["rest_until"], 0)
        self.assertTrue(h.d.cover.visible)


class BehindTest(unittest.TestCase):
    """A brecha: vídeo tocando numa janela à vista, atrás de uma janela pequena em foco."""

    YT = "(3) Vídeo legal - YouTube - Google Chrome"

    def setUp(self):
        fresh()

    def behind_youtube(self, h, playing=True, mine=True):
        """YouTube na janela 2. `mine`: você deu play nela (em foco, mexendo) antes da janela pequena."""
        h.behind = [(2, CHROME, self.YT)]
        h.titles = ["Vídeo legal"] if playing else []
        if mine:
            h.window(CHROME, self.YT)
            h.run(1)
        h.window("org.gnome.TextEditor", "notas.txt")

    def test_your_video_behind_small_window_counts_and_shows_pill(self):
        h = Harness()
        self.behind_youtube(h)
        h.who.state = "ausente"  # só assistindo
        h.run(5)
        self.assertEqual(h.used("youtube.com"), 6)
        self.assertTrue(h.d.pill.visible)
        self.assertEqual((h.d.pill.text, h.d.pill.state), (f"YouTube 00:06 / {engine.fmt(YT)}", "playing"))
        self.assertFalse(h.d.cover.visible)

    def test_agent_video_or_other_media_does_not_count(self):
        h = Harness()
        self.behind_youtube(h, mine=False)  # agente deu play no YouTube atrás do editor
        h.run(5)
        self.behind_youtube(h, playing=False)  # sua janela do YouTube, mas o que toca é outra coisa
        h.titles = ["Música boa"]
        h.run(5)
        self.assertEqual(h.used("youtube.com"), 1)  # só o segundo em que você estava nela
        self.assertEqual(h.veils, [])

    def test_your_video_keeps_counting_in_other_tab_minimized_or_pip(self):
        h = Harness(who="ausente")
        h.who.state = "mexendo"
        self.behind_youtube(h)
        h.who.state = "ausente"
        h.behind = [(2, CHROME, "Notícias - G1 - Google Chrome"), (3, CHROME, "Picture in picture")]
        h.run(5)
        self.assertEqual(h.used("youtube.com"), 6)

    def test_rest_pauses_your_video_and_veils_every_window(self):
        h = Harness()
        self.behind_youtube(h)
        h.run(YT)
        self.assertEqual(h.used("youtube.com"), YT)
        until = h.d.state["sites"]["youtube.com"]["rest_until"]
        text = f"YouTube em descanso\nLibera às {engine.fmt_clock(until)}"
        self.assertEqual(h.veils[-1], [(2, text)])
        self.assertEqual(h.pauses, [["Vídeo legal"]])  # no segundo em que o descanso começou
        self.assertEqual(h.titles, [])
        self.assertFalse(h.d.cover.visible)  # em foco está o editor: a tela fica livre, o véu fica
        h.titles = ["Vídeo legal"]  # dá play de novo (tecla ⏯ ou controle de mídia do GNOME)
        h.run(1)
        self.assertEqual((h.titles, len(h.pauses)), ([], 2))
        calls = len(h.veils)
        h.run(3)
        self.assertEqual(len(h.veils), calls + 3)  # renovado a cada segundo (a extensão tira em 5 s sem pedido)
        self.assertEqual(h.veils[-1], [(2, text)])
        h.window(CHROME, self.YT)  # você clica nela: tela inteira
        h.run(1)
        self.assertTrue(h.d.cover.visible)
        h.window("org.gnome.TextEditor", "notas.txt")
        h.clock.now = until
        h.run(1)
        self.assertEqual(h.veils[-1], [])  # acabou o descanso: véu sai, com um pedido só
        h.run(3)
        self.assertEqual(h.veils.count([]), 1)

    def test_agent_video_in_rest_gets_veil_but_is_never_paused(self):
        h = Harness()
        h.window(CHROME, "Vídeo - YouTube - Google Chrome")
        h.run(YT)  # você usou o YouTube até o descanso
        self.behind_youtube(h, mine=False)  # depois um agente toca um vídeo atrás do editor
        h.run(3)
        self.assertEqual(h.veils[-1][0][0], 2)
        self.assertEqual((h.pauses, h.titles), ([], ["Vídeo legal"]))
        self.assertFalse(h.d.cover.visible)

    def test_switching_tab_in_that_window_lifts_its_veil(self):
        h = Harness()
        self.behind_youtube(h, playing=False)
        h.window(CHROME, self.YT)
        h.run(YT)
        self.assertEqual(h.veils[-1][0][0], 2)
        h.behind = [(2, CHROME, "Notícias - G1 - Google Chrome")]  # Ctrl+Tab nela
        h.window(CHROME, "Notícias - G1 - Google Chrome")
        h.run(1)
        self.assertEqual(h.veils[-1], [])
        self.assertFalse(h.d.cover.visible)

    def test_short_media_title_is_ignored(self):
        h = Harness()
        self.behind_youtube(h, playing=False)
        h.titles = ["a"]  # casaria com qualquer título
        h.run(5)
        self.assertEqual(h.used("youtube.com"), 1)

    def test_old_extension_learns_from_the_focused_window_without_veil(self):
        """Extensão do Maverick ou do Challenger antes do novo login: só a janela em foco é vista,
        mas ela basta para aprender o título; o vídeo atrás conta e é pausado no descanso."""
        h = Harness()
        h.listing = False
        self.behind_youtube(h)
        h.run(YT)
        self.assertEqual(h.used("youtube.com"), YT)
        self.assertEqual(h.pauses, [["Vídeo legal"]])
        self.assertFalse(h.d.cover.visible)
        self.assertEqual(h.veils, [])

    def test_paused_in_focus_then_played_from_gnome_media_controls(self):
        """Pausa, sai da janela e dá play pelo controle de mídia do GNOME, sem pôr em foco."""
        h = Harness()
        h.listing = False
        h.window(CHROME, self.YT)
        h.paused = ["Vídeo legal"]
        h.run(YT)
        h.window("org.gnome.TextEditor", "notas.txt")
        h.run(1)
        self.assertFalse(h.d.cover.visible)
        h.paused, h.titles = [], ["Vídeo legal"]
        h.run(1)
        self.assertEqual((h.titles, h.pauses), ([], [["Vídeo legal"]]))
        self.assertFalse(h.d.cover.visible)

    def test_focusing_ai_video_in_rest_covers_you_but_does_not_stop_it(self):
        """Você põe em foco a janela onde a IA já tocava: tela inteira para você, a IA segue."""
        h = Harness()
        h.window(CHROME, self.YT)
        h.run(YT)  # em descanso, sem mídia aprendida
        h.d._heard.clear()
        self.behind_youtube(h, mine=False)
        h.run(10)
        self.assertEqual(h.pauses, [])
        h.window(CHROME, self.YT)
        h.run(3)
        self.assertTrue(h.d.cover.visible)
        self.assertEqual((h.pauses, h.titles), ([], ["Vídeo legal"]))
        h.titles = []  # parou e voltou: pode ser a IA, então segue dela
        h.run(1)
        h.titles = ["Vídeo legal"]
        h.run(1)
        self.assertEqual((h.pauses, h.d.cover.visible), ([], True))

    def test_ai_plays_video_you_already_watched_in_rest(self):
        """Cota batida, você longe do teclado: a IA abre o mesmo vídeo (atrás ou na janela em foco)."""
        for front in (False, True):
            fresh()
            h = Harness()
            self.behind_youtube(h)
            h.run(YT)
            self.assertEqual(h.pauses, [["Vídeo legal"]])  # o seu parou
            if front:
                h.window(CHROME, self.YT)
            h.who.state = "ausente"
            h.run(60)
            h.titles = ["Vídeo legal"]
            h.run(30)
            h.who.state = "mexendo"  # você volta a mexer: o vídeo dela continua
            h.run(30)
            self.assertEqual((len(h.pauses), h.titles), (1, ["Vídeo legal"]), front)

    def test_ai_new_video_in_your_window_while_you_type_elsewhere(self):
        h = Harness()
        self.behind_youtube(h)
        h.run(YT)
        h.run(20)  # você digita no editor
        h.behind = [(2, CHROME, "Aula nova - YouTube - Google Chrome")]
        h.titles = ["Aula nova"]
        h.run(20)
        self.assertEqual((len(h.pauses), h.titles), (1, ["Aula nova"]))

    def test_ai_video_started_with_screen_locked_survives_unlock(self):
        h = Harness()
        self.behind_youtube(h)
        h.run(YT)
        h.focus, h.who.state = Focus("locked", locked=True), "ausente"
        h.run(5)
        h.titles = ["Vídeo legal"]
        h.run(5)
        h.who.state = "mexendo"
        h.window("org.gnome.TextEditor", "notas.txt")
        h.run(5)
        self.assertEqual((len(h.pauses), h.titles), (1, ["Vídeo legal"]))

    def test_your_video_is_paused_at_rest_even_if_you_only_watch(self):
        """Só assistindo, sem tocar em nada, quando a sessão acaba: é seu, pausa."""
        h = Harness()
        self.behind_youtube(h)
        h.who.state = "ausente"
        h.run(YT)
        self.assertEqual(h.pauses, [["Vídeo legal"]])

    def test_learned_videos_survive_restart(self):
        h = Harness()
        self.behind_youtube(h)
        h.run(1)
        h2 = Harness()  # o daemon reiniciou (atualização, reboot) com o vídeo tocando por trás
        h2.window("org.gnome.TextEditor", "notas.txt")
        h2.behind, h2.titles = h.behind, ["Vídeo legal"]
        h2.run(3)
        self.assertEqual(h2.used("youtube.com"), 5)

    def test_locked_screen_lists_nothing(self):
        h = Harness()
        self.behind_youtube(h)
        h.focus = Focus("locked", locked=True)
        h.run(5)
        self.assertEqual(h.used("youtube.com"), 1)



class LeisureTest(unittest.TestCase):
    """Duas cotas no YouTube: educativo gasta direto; lazer pergunta antes e gasta a dele. A IA segue livre."""
    GTA, AULA, LAZER = "Resumo de GTA", "Aula de negócios", "youtube.com/lazer"

    def setUp(self):
        fresh()
        rules = {"youtube.com": {"name": "YouTube", "domains": ["youtube.com"], "session_minutes": 2, "rest_minutes": 5},
                 self.LAZER: {"name": "YouTube lazer", "domains": [], "session_minutes": 1, "rest_minutes": 4}}
        store.save_config({"rules": rules, "next": None, "idle_seconds": 30})
        self.h = Harness()
        self.h.content.verdicts = {self.GTA: False, self.AULA: True}

    def open(self, title):
        self.h.window(CHROME, f"(2) {title} - YouTube - Google Chrome")
        self.h.titles = [title]

    def click(self, button):
        getattr(self.h.d, f"on_{button}")()
        self.h.d._clicked_at = self.h.d._hold_until = float("-inf")
        self.h.run(1)

    def again(self):
        """Outro daemon, com as mesmas regras e o estado zerado."""
        shutil.rmtree(store.state_file().parent, ignore_errors=True)
        return Harness()

    def spent(self):
        return self.h.used("youtube.com"), self.h.used(self.LAZER)

    def test_educational_video_spends_its_own_time_without_asking(self):
        self.open(self.AULA)
        self.h.run(10)
        self.assertEqual((self.spent(), self.h.d.cover.visible, self.h.d.pill.text), ((10, 0), False, "YouTube 00:10 / 02:00"))

    def test_leisure_video_waits_for_your_yes(self):
        h = self.h
        self.open(self.GTA)
        h.run(5)
        view = h.d.cover.view
        self.assertEqual((view.title, view.video, view.time, view.yes, view.back),
                         ("Quer ver esse vídeo?", self.GTA, "01:00", "Sim, quero ver", "Voltar"))
        self.assertEqual((h.titles, h.pauses, self.spent()), ([], [[self.GTA]], (0, 0)))
        self.click("yes")
        self.assertEqual((h.resumed, h.titles, h.d.cover.visible), ([self.GTA], [self.GTA], False))
        h.run(9)
        self.assertEqual((self.spent(), h.d.pill.text), ((0, 10), "YouTube lazer 00:10 / 01:00"))

    def test_each_leisure_video_asks_again(self):
        self.h.content.verdicts["Outro"] = False
        self.open(self.GTA)
        self.h.run(2)
        self.click("yes")
        self.open("Outro")
        self.h.run(2)
        self.assertEqual((self.h.d.cover.visible, self.h.d.cover.view.video), (True, "Outro"))

    def test_back_only_in_the_covered_window_and_once_per_click(self):
        h = self.h
        self.open(self.GTA)
        h.run(2)
        h.d.on_back()
        h.d.on_back()  # clique duplo
        h.run(1)
        self.assertEqual((h.backs, h.resumed), (1, []))
        h.d._clicked_at = float("-inf")
        h.d.on_back()
        h.window(CHROME, "Trabalho - Google Chrome")  # trocou de janela antes de a tecla sair
        h.run(1)
        self.assertEqual(h.backs, 1)

    def test_waits_for_the_model_spending_the_main_time(self):
        h = self.h
        h.content.verdicts = {}
        self.open(self.GTA)
        h.run(8)
        self.assertEqual((h.d.cover.visible, h.pauses, self.spent()), (False, [], (8, 0)))
        h.content.verdicts[self.GTA] = False
        h.run(2)
        self.assertEqual((h.d.cover.visible, h.titles, self.spent()), (True, [], (8, 0)))

    def test_leisure_over_keeps_educational_free(self):
        h = self.h
        self.open(self.GTA)
        h.run(1)
        self.click("yes")
        h.run(70)
        view = h.d.cover.view
        self.assertEqual((view.title, view.yes, view.back, view.text, h.titles), (
            "Acabou o tempo de lazer", "", "Voltar", "Vídeo educativo continua liberado.", []))
        h.window(CHROME, "YouTube - Google Chrome")
        h.run(1)
        self.assertFalse(h.d.cover.visible)
        self.open(self.AULA)
        h.run(5)
        self.assertEqual((h.d.cover.visible, h.titles, h.used("youtube.com")), (False, [self.AULA], 5))

    def test_educational_over_keeps_leisure_and_home_free_and_both_over_cover_the_site(self):
        h = self.h
        self.open(self.AULA)
        h.run(125)
        self.assertEqual((h.d.cover.view.title, h.titles), ("Acabou o tempo de vídeo educativo", []))
        h.window(CHROME, "gta - YouTube - Google Chrome")
        h.run(1)
        self.assertFalse(h.d.cover.visible)
        self.open(self.GTA)
        h.run(1)
        self.click("yes")
        h.run(65)
        h.window(CHROME, "YouTube - Google Chrome")
        h.run(1)
        view = h.d.cover.view
        self.assertEqual((view.title, view.yes, view.back), ("YouTube em descanso", "", ""))

    def test_only_a_playing_video_spends_time(self):
        h = self.h
        h.window(CHROME, "YouTube - Google Chrome")
        h.run(10)
        self.open(self.AULA)
        h.run(3)
        h.titles, h.paused = [], [self.AULA]
        h.run(10)
        self.assertEqual((self.spent(), h.d.state["live"]["counting"]), ((3, 0), False))

    def test_pages_without_a_video_are_never_asked(self):
        h = self.h
        h.window(CHROME, "gta - YouTube - Google Chrome")
        h.titles = ["gta - YouTube"]  # sem metadados, o Chrome manda o título da página
        h.run(3)
        h.window(CHROME, "YouTube - Google Chrome")
        h.titles = ["YouTube"]
        h.run(3)
        self.assertEqual((h.content.asked, h.content.warmed), (set(), 6))  # só adianta a carga

    def test_without_the_leisure_quota_yes_spends_the_main_one(self):
        cfg = store.load_config()
        del cfg["rules"][self.LAZER]
        store.save_config(cfg)
        self.h.d.config = store.load_config()
        self.open(self.GTA)
        self.h.run(2)
        self.assertEqual(self.h.d.cover.view.title, "Quer ver esse vídeo?")
        self.click("yes")
        self.h.run(4)
        self.assertEqual(self.spent(), (5, 0))

    def test_autoplay_with_you_lying_down_is_paused(self):
        h = self.h
        del h.content.verdicts[self.GTA]
        self.open(self.AULA)
        h.run(3)
        h.who.state = "video"
        h.titles = [self.GTA]  # o player muda antes do título da janela
        h.run(2)
        self.open(self.GTA)
        h.run(8)
        h.content.verdicts[self.GTA] = False
        h.run(1)
        self.assertEqual((h.titles, h.d.cover.visible), ([], True))

    def test_ai_video_is_never_asked_nor_paused(self):
        h = self.h
        h.run(1)
        h.who.state = "ausente"
        h.behind = [(7, CHROME, f"{self.GTA} - YouTube - Google Chrome")]
        h.titles = [self.GTA]
        h.run(10)
        self.assertEqual((h.content.asked, h.content.warmed, h.pauses, h.titles), (set(), 0, [], [self.GTA]))

    def test_looking_at_the_ai_window_covers_without_pause_nor_back_button(self):
        h = self.h
        del h.content.verdicts[self.GTA]
        h.run(1)
        h.who.state = "ausente"
        title = f"{self.GTA} - YouTube - Google Chrome"
        h.behind, h.titles = [(7, CHROME, title)], [self.GTA]
        h.run(10)
        h.who.state = "mexendo"
        h.window(CHROME, title)
        h.run(8)
        h.content.verdicts[self.GTA] = False
        h.run(3)
        self.assertEqual((h.pauses, h.titles, h.d.cover.visible, h.d.cover.view.back), ([], [self.GTA], True, ""))
        h.titles, h.paused = [], [self.GTA]  # a IA pausou: a aba continua dela
        h.run(1)
        self.assertEqual(h.d.cover.view.back, "")

    def ai_plays_behind(self, title):
        self.h.run(1)
        self.h.who.state = "ausente"
        self.h.behind, self.h.titles = [(7, CHROME, f"{title} - YouTube - Google Chrome")], [title]
        self.h.run(10)

    def test_a_glance_at_the_ai_video_does_not_make_it_yours(self):
        h = self.h
        self.ai_plays_behind(self.AULA)
        h.who.state = "mexendo"
        h.window(CHROME, f"{self.AULA} - YouTube - Google Chrome")
        h.run(3)
        self.assertEqual(self.spent(), (3, 0))  # enquanto você vê, conta
        h.window("org.gnome.TextEditor", "notas")
        h.run(200)
        self.assertEqual((self.spent(), h.pauses), ((3, 0), []))

    def test_ai_video_stays_hers_after_a_restart(self):
        h = self.h
        self.ai_plays_behind(self.GTA)
        h.who.state = "mexendo"
        h.window(CHROME, f"{self.GTA} - YouTube - Google Chrome")
        h.run(2)
        h.window("org.gnome.TextEditor", "notas")
        h.run(2)
        again = Harness()
        again.content.verdicts = h.content.verdicts
        again.behind, again.titles = h.behind, h.titles
        again.window("org.gnome.TextEditor", "notas")
        again.run(10)
        self.assertEqual((again.pauses, again.titles), ([], [self.GTA]))

    def test_ai_uses_the_window_you_left_on_youtube(self):
        """Você saiu do computador com o YouTube na frente; a IA navega nessa janela."""
        for title in (self.GTA, self.AULA):
            h = self.again()
            h.content.verdicts = {self.GTA: False, self.AULA: True}
            h.window(CHROME, "YouTube - Google Chrome")
            h.run(3)
            h.who.state = "ausente"
            h.run(120)
            h.who.state = "video"
            h.window(CHROME, f"{title} - YouTube - Google Chrome")
            h.titles = [title]
            h.run(130)
            self.assertEqual((h.pauses, h.titles, h.used("youtube.com"), h.used(self.LAZER)), ([], [title], 0, 0), title)

    def test_autoplay_into_the_quota_that_is_over_is_paused(self):
        for over, playing, following in ((self.LAZER, self.AULA, self.GTA), ("youtube.com", self.GTA, self.AULA)):
            h = self.h = self.again()
            h.content.verdicts = {self.GTA: False, self.AULA: True}
            h.d.state["sites"][over] = {"used": 0, "rest_until": h.clock.now + 9999, "at": h.clock.now}
            h.d._ok = {self.GTA}
            self.open(playing)
            h.run(3)
            h.who.state = "video"
            h.run(10)
            h.titles = []  # contagem do autoplay
            h.run(8)
            self.open(following)
            h.run(3)
            self.assertEqual((h.titles, h.d.cover.visible, h.d.cover.view.back), ([], True, "Voltar"), over)

    def test_resume_by_headset_keeps_the_video_yours(self):
        h = self.h
        self.open(self.AULA)
        h.run(5)
        h.who.state = "video"
        h.titles, h.paused = [], [self.AULA]
        h.run(100)
        h.titles, h.paused = [self.AULA], []
        h.run(5)
        self.assertEqual(self.spent(), (10, 0))

    def test_short_and_numbered_titles_count_and_are_asked(self):
        for title in ("DNA", "(2024) Melhores memes"):
            h = self.again()
            h.window(CHROME, f"{title} - YouTube - Google Chrome")
            h.titles = [title]
            h.run(3)
            self.assertEqual(h.content.asked, {title.removeprefix("(2024) ")})
            h.content.verdicts = dict.fromkeys(h.content.asked, False)
            h.run(1)
            self.assertEqual((h.titles, h.d.cover.view.title), ([], "Quer ver esse vídeo?"))
            self.assertEqual(h.used("youtube.com"), 3)

    def test_your_video_still_counts_when_the_player_shows_the_ai_one(self):
        """O Chrome só mostra um player por vez."""
        h = self.h
        self.open(self.AULA)
        h.run(3)
        h.titles = ["Vídeo da IA"]
        h.run(5)
        self.assertEqual(self.spent(), (8, 0))

    def test_title_of_a_removed_site_does_not_break_the_tick(self):
        self.h.d._heard["Instagram"] = "instagram.com"
        self.open(self.AULA)
        self.h.titles.append("Instagram")
        self.h.run(3)
        self.assertEqual(self.spent(), (3, 0))

    def test_paused_video_is_asked_again_after_the_model_fails(self):
        h = self.h
        h.content.verdicts = {}
        h.d.state["sites"]["youtube.com"] = {"used": 0, "rest_until": h.clock.now + 9999, "at": h.clock.now}
        self.open("Novo")
        h.run(2)
        self.assertEqual(h.titles, [])
        h.content.asked.clear()
        h.run(1)
        self.assertEqual(h.content.asked, {"Novo"})

    def test_ai_video_stays_hers_while_the_player_shows_yours(self):
        h = self.h
        self.ai_plays_behind(self.GTA)
        h.who.state = "mexendo"
        self.open(self.AULA)  # o player único do Chrome passa a mostrar o seu
        h.run(20)
        h.window(CHROME, f"{self.GTA} - YouTube - Google Chrome")
        h.titles = [self.GTA]
        h.run(5)
        self.assertEqual((h.titles, h.d.cover.view.back), ([self.GTA], ""))

    def test_your_video_that_starts_after_an_ad_is_yours(self):
        h = self.h
        h.window(CHROME, "YouTube - Google Chrome")
        h.run(3)
        self.open(self.GTA)
        h.titles = ["Anúncio"]
        h.run(2)
        h.who.state = "video"
        h.run(60)
        h.titles = [self.GTA]
        h.run(2)
        self.assertEqual((h.titles, h.d.cover.visible, h.d.cover.view.back), ([], True, "Voltar"))

    def test_your_video_is_yours_again_after_a_long_ad(self):
        h = self.h
        self.open(self.AULA)
        h.run(5)
        h.who.state = "video"
        h.titles = ["Anúncio"]
        h.run(100)
        h.titles = [self.AULA]
        h.run(200)
        self.assertEqual((h.used("youtube.com"), h.titles), (120, []))

    def test_autoplay_after_an_ai_video_you_watch_counts(self):
        h = self.h
        h.content.verdicts["Aula 2"] = True
        self.ai_plays_behind(self.AULA)
        h.who.state = "mexendo"
        h.window(CHROME, f"{self.AULA} - YouTube - Google Chrome")
        h.behind = []
        h.run(3)
        h.who.state = "video"
        h.run(10)
        self.open("Aula 2")
        h.run(10)
        self.assertEqual((self.spent(), h.pauses), ((23, 0), []))

    def test_your_paused_video_is_free_while_the_ai_plays(self):
        h = self.h
        self.open(self.AULA)
        h.run(3)
        h.titles, h.paused = [], [self.AULA]
        h.run(2)
        h.titles, h.paused = ["Vídeo da IA"], []
        h.run(20)
        self.assertEqual(self.spent(), (3, 0))

    def test_yes_does_not_play_what_the_ai_paused(self):
        h = self.h
        self.ai_plays_behind(self.GTA)
        h.titles, h.paused = [], [self.GTA]
        h.who.state = "mexendo"
        h.window(CHROME, f"{self.GTA} - YouTube - Google Chrome")
        h.run(2)
        self.assertEqual(h.d.cover.view.title, "Quer ver esse vídeo?")
        self.click("yes")
        self.assertEqual((h.resumed, h.d.cover.visible), ([], False))

    def test_yes_with_counter_and_numbered_title(self):
        h = self.h
        h.content.verdicts = {"Retrospectiva": False}
        h.window(CHROME, "(3) (2024) Retrospectiva - YouTube - Google Chrome")
        h.titles = ["(2024) Retrospectiva"]
        h.run(2)
        self.click("yes")
        h.run(4)
        self.assertEqual((h.resumed, h.titles, self.spent()), (["(2024) Retrospectiva"],) * 2 + ((0, 5),))

    def test_switching_to_the_ai_tab_right_after_your_video_does_not_take_it(self):
        h = self.h
        self.open(self.AULA)
        h.run(10)
        h.who.state = "ausente"
        h.titles = [self.GTA]  # a IA dá play numa aba de fundo da sua janela
        h.run(12)
        h.who.state = "mexendo"
        self.open(self.GTA)
        h.run(3)
        self.assertEqual((h.pauses, h.titles, h.d.cover.view.back), ([], [self.GTA], ""))

    def test_back_survives_the_notification_counter(self):
        h = self.h
        self.open(self.GTA)
        h.run(2)
        h.window(CHROME, f"(3) {self.GTA} - YouTube - Google Chrome")
        h.d.on_back()
        h.run(1)
        self.assertEqual(h.backs, 1)


class ShortsTest(unittest.TestCase):
    SHORT, NEXT = "Poço do cangaço - YouTube - Google Chrome", "Outro curto - YouTube - Google Chrome"

    def setUp(self):
        fresh()

    def short(self):
        h = Harness()
        h.addresses = {"Poço do cangaço": "https://www.youtube.com/shorts/abc"}
        h.titles = ["Poço do cangaço"]
        h.window(CHROME, self.SHORT)
        return h

    def test_short_is_covered_paused_and_free_of_quota(self):
        h = self.short()
        h.run(3)
        self.assertTrue(h.d.cover.visible)
        self.assertEqual(h.d.cover.view.title, "YouTube Shorts bloqueado")
        self.assertEqual((h.used("youtube.com"), h.titles), (0, []))
        self.assertEqual(h.veils[-1], [(1, "")])  # em foco quem fala é a tela
        h.window("org.gnome.TextEditor", "notas")
        h.behind = [(1, CHROME, self.SHORT)]
        h.run(1)
        self.assertEqual(h.veils[-1], [(1, "YouTube Shorts bloqueado")])

    def test_video_starts_before_the_window_title_changes(self):
        h = self.short()
        h.window(CHROME, "YouTube - Google Chrome")
        h.titles = []
        h.run(1)
        h.titles = ["Poço do cangaço"]
        h.run(2)
        h.window(CHROME, self.SHORT)
        h.run(1)
        self.assertEqual(h.titles, [])

    def test_next_short_opens_no_gap_and_normal_video_lifts_it(self):
        h = self.short()
        h.run(1)
        h.window(CHROME, self.NEXT)  # seta para baixo: o histórico ainda não tem o próximo
        h.titles = ["Outro curto"]
        h.run(2)
        self.assertTrue(h.d.cover.visible)
        self.assertEqual((h.used("youtube.com"), h.titles), (0, []))
        h.addresses["Aula boa"] = "https://www.youtube.com/watch?v=1"
        h.window(CHROME, "Aula boa - YouTube - Google Chrome")
        h.run(2)
        self.assertFalse(h.d.cover.visible)
        self.assertEqual(h.used("youtube.com"), 2)
        self.assertEqual(h.veils[-1], [])

    def test_home_page_lifts_it(self):
        h = self.short()
        h.run(1)
        h.window(CHROME, "YouTube - Google Chrome")
        h.run(1)
        self.assertFalse(h.d.cover.visible)

    def test_ai_short_is_never_paused(self):
        h = self.short()
        h.titles = []
        h.who.state = "ausente"
        h.run(1)
        h.titles = ["Poço do cangaço"]
        h.run(5)
        self.assertEqual((h.pauses, h.titles), ([], ["Poço do cangaço"]))


if __name__ == "__main__":
    unittest.main()
