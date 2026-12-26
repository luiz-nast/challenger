"""Daemon. A cada segundo: janela em foco → site da lista? → tem gente? → conta 1 s;
desenha a pílula e, com o site em descanso, a tela de descanso. Fora de foco: vídeo seu
tocando (atrás de outra janela, minimizado, em outra aba, em Picture-in-Picture) também conta,
e no descanso é pausado; toda janela de site em descanso ganha o véu da extensão.

Duas linhas de execução, como no Maverick: a de trabalho pergunta ao D-Bus
(podem demorar); a principal só desenha a partir do último retrato, num relógio próprio.
"""

from __future__ import annotations

import logging
import os
import signal
import threading
import time
from dataclasses import dataclass

from . import engine, focus, presence as presence_mod, store
from .filter import Filter
from .presence import COUNTS
from .shorts import Shorts, normal

log = logging.getLogger("challenger")
HIDE_AFTER_SECONDS = 2  # a pílula fica 2 s com o último conteúdo, como no Maverick
STALE_SECONDS = 5  # linha de trabalho travada: a tela de descanso sai para não prender o desktop
HUNG_SECONDS = 10  # linha de desenho travada com a tela por cima: o daemon sai e o systemd religa
SLOW_SECONDS = 1.5
PLAY_SECONDS = 5  # no descanso, vídeo que começa sem teclado/mouse há mais que isso: foi a IA que deu play
RENDER_MS = 250
SHORTS, DULL = "YouTube Shorts bloqueado", "Este vídeo não agrega"


@dataclass
class Snapshot:
    """O que a linha de trabalho viu no último ciclo; a principal desenha a partir disso."""
    at: float  # relógio monotônico
    site: engine.SiteStatus | None
    counting: bool
    block: str = ""  # SHORTS ou DULL em foco: coberto sempre, com ou sem cota


class Daemon:
    def __init__(self, ui: bool = True, get_focus=focus.get, presence=None, clock=time.time,
                 windows=focus.windows, media=presence_mod.browser_media, veil=focus.veil,
                 pause=presence_mod.pause, shorts=None, content=None) -> None:
        self.config, self._config_mtime = store.load_config(), self._config_stamp()
        self.state = store.load_state()
        self.get_focus, self.clock = get_focus, clock
        self.presence = presence or presence_mod.sample  # presence(limite) -> "mexendo"/"video"/"ausente"
        self.windows, self.media, self.veil, self.pause = windows, media, veil, pause
        self._veiled = False
        self.shorts = shorts or Shorts()  # YouTube Shorts: bloqueado para você, livre para a IA
        self.filter = content or Filter()  # vídeo do YouTube que não agrega: idem
        self._titles: dict[int, str] = {}  # janelas suas -> título no último ciclo
        self._mine: dict[int, str] = {}  # janelas suas: id -> site (estiveram em foco nele com teclado/mouse)
        self._heard: dict[str, str] = self.state["heard"]  # título do vídeo (MPRIS) visto numa janela sua -> site
        self._since: dict[str, float] | None = None  # títulos tocando, seus ou não -> desde quando
        self._front_at = float("-inf")  # última vez com um site da lista em foco
        self._free: set[str] = set()  # vídeos da IA tocando: nunca pausados no descanso
        self.pill = self.cover = None
        if ui:
            from .overlay import Cover, Pill  # GTK só quando há tela

            self.pill, self.cover = Pill(), Cover()
        self.snapshot: Snapshot | None = None
        self._threaded = False
        self._stop = threading.Event()
        self._visible_until = 0.0
        self._pill = ("", "idle")  # o que a pílula mostra; fica igual nos segundos finais
        self._last_log = None
        self._last_focus = focus.Focus(None)
        self._rendered_at = time.monotonic()
        self._cover_on = False  # escrito só pela linha de desenho; a de trabalho só lê

    @staticmethod
    def _config_stamp() -> float:
        """Sem config.json valem as regras padrão do repositório: elas também são vigiadas."""
        return store.mtime(store.config_file()) or store.mtime(engine.DEFAULT_RULES_FILE)

    def _reload_config(self) -> None:
        """A janela grava a config; o daemon a relê quando o arquivo muda."""
        if (m := self._config_stamp()) != self._config_mtime:
            self._config_mtime, self.config = m, store.load_config()
            log.info("Config recarregada")

    def tick(self) -> Snapshot:
        now = self.clock()
        self._reload_config()
        rules = engine.rules_today(self.config, engine.day_of(now))
        f = self.get_focus()
        if f.wm_class.lower() == store.OWN_WM_CLASS and self.snapshot:  # clique na própria tela: nada mudou
            f = self._last_focus
        self._last_focus = f
        sites, seen = self.state["sites"], f.source and not f.locked
        site = engine.site_for_window(f.wm_class, f.title, rules) if seen else None
        before = engine.status(rules, sites, site, now) if site else None
        who = self.presence(self.config["idle_seconds"]) if before and not before.resting else "repouso"
        counting = bool(site) and who in COUNTS
        # Janela sua: em foco com você mexendo; em descanso ela já está coberta, quem a pôs em foco foi você.
        yours = who == "mexendo" or bool(before and before.resting)
        known = set(self._heard)
        if site:
            self._front_at = now
        media = self._listen(now)
        listed, heard = self._media(rules, f, yours, media) if seen else ([], {})
        if site == "youtube.com" and not before.resting:
            self.filter.warm()
        blocks, blocked, pending = self._blocks(listed, heard)
        block = next((blocks[wid] for wid, _, title in listed if wid in blocks and title == f.title), "")
        counting = counting and not block  # bloqueado sempre não gasta a cota
        playing = {k for t, k in heard.items() if t not in blocked}
        counted = ({site} if counting else set()) | playing
        changed = engine.tick(sites, rules, now, counted)
        after = engine.status(rules, sites, site, now) if site else None
        self._veil(rules, now, listed, blocks)
        # Vídeo seu bloqueado (descanso, Short ou não agrega), tocando onde for (aba de fundo, atrás, PiP): pausa.
        if rest := self._yours_blocked(rules, now, f, listed, heard, known, blocked, pending):
            log.info("Pausado (bloqueado): %s", self.pause(rest))
        live = {"focus": site, "presence": who, "source": f.source}
        if changed or live != self.state.get("live") or len(self._heard) != len(known):
            self.state["live"] = live
            store.save_state(self.state)
        event = (site, who, after.resting if after else None, f.source, sorted(playing), block)
        if event != self._last_log:
            log.info("foco=%s presença=%s descanso=%s extensão=%s tocando=%s bloqueio=%s", *event)
            self._last_log = event
        # Sem site em foco, a pílula mostra o site que conta por trás: você sabe que o tempo corre.
        behind = [st for k in sorted(playing) if not (st := engine.status(rules, sites, k, now)).resting]
        shown = after or (behind[0] if behind else None)
        self.snapshot = Snapshot(time.monotonic(), shown, bool(shown) and shown.key in counted, block)
        if self._threaded:
            from gi.repository import GLib

            GLib.idle_add(self.render)
        else:
            self.render()
        return self.snapshot

    def _listen(self, now: float) -> list[tuple[str, bool]]:
        """Mídia dos navegadores agora. Anota de quem é cada vídeo que acabou de começar: sem
        teclado/mouse por perto, foi a IA (até com a tela bloqueada). Com você digitando em outro
        programa também, a não ser que seja um vídeo que você já viu (tecla de mídia)."""
        # Título curto casaria com tudo (os espaços já vêm normalizados, como no título da aba).
        media = [(t, on) for t, on in self.media() if len(t) >= 4]
        on, first, before = {t for t, playing in media if playing}, self._since is None, self._since or {}
        self._since = {t: before.get(t, now) for t in on}
        if not first and (new := on - before.keys()):
            if self.presence(PLAY_SECONDS) != "mexendo":
                self._free |= new
            elif now - self._front_at > PLAY_SECONDS:
                self._free |= new - self._heard.keys()
        self._free &= on
        return media

    def _media(self, rules: dict, f: focus.Focus, yours: bool, media: list) -> tuple[list, dict]:
        """Janelas de sites da lista (id, site, título) e os vídeos seus tocando agora (título -> site).

        Janela sua: esteve em foco no site com você (`yours`); a de um agente não é. O título do
        vídeo (MPRIS) visto numa janela sua fica guardado: tocando depois por trás, minimizado,
        em outra aba ou em Picture-in-Picture, ainda é seu."""
        wins = self.windows()
        # Extensão antiga (até o próximo login): só a janela em foco (id 0) ensina o título; sem véu.
        listed = [(wid, key, title) for wid, cls, title in (wins if wins is not None else [(0, f.wm_class, f.title)])
                  if (key := engine.site_for_window(cls, title, rules))]
        self._mine = {wid: key for wid, key, title in listed
                      if self._mine.get(wid) == key or (yours and title == f.title)}
        # Aprende também com o vídeo pausado: depois ele volta a tocar pelo controle de mídia do GNOME.
        for wid, key, title in listed:
            if wid in self._mine:
                self._heard.update({t: key for t, _ in media if t in " ".join(title.split())})
        return listed, {t: self._heard[t] for t, on in media if on and t in self._heard}

    def _blocks(self, listed: list, heard: dict) -> tuple[dict[int, str], set[str], set[str]]:
        """Bloqueado com ou sem cota: janelas (id -> motivo) e, dos vídeos seus tocando, os títulos
        bloqueados e os que ainda esperam o filtro."""
        yt = {wid: " ".join(title.split()) for wid, key, title in listed if key == "youtube.com"}
        self.shorts.keep(set(yt))
        shorts = {wid for wid, title in yt.items() if self.shorts.window(wid, title)}
        videos = {t for t, k in heard.items() if k == "youtube.com"}
        blocked = {t for t in videos if any(t in yt[wid] for wid in shorts) or self.shorts.title(t)}
        pending = self.filter.pending(videos - blocked)
        dull = {wid: DULL for wid, title in yt.items() if self.filter.blocked(normal(engine.tab_title(title)))}
        return dull | dict.fromkeys(shorts, SHORTS), blocked | {t for t in videos if self.filter.blocked(t)}, pending

    def _yours_blocked(self, rules: dict, now: float, f: focus.Focus, listed: list, heard: dict, known: set[str],
                       blocked: set[str], pending: set[str]) -> set[str]:
        """Dos vídeos tocando bloqueados (descanso ou `blocked`), os que são seus (para pausar). O bloqueio é só seu:
        a IA continua usando o site. É dela o que começou a tocar sem teclado/mouse por perto, mesmo
        que você já tenha visto esse vídeo, e o que já tocava antes de você pôr a janela em foco."""
        resting = {t for t, k in heard.items() if engine.status(rules, self.state["sites"], k, now).resting}
        rest = resting | blocked
        wait = rest | pending  # sem resposta do filtro ainda não dá para dizer que contou como seu
        self._free -= heard.keys() - wait  # contou na sua sessão (autoplay, por exemplo): é seu
        self._free |= {t for t in wait - known if now - self._since[t] > PLAY_SECONDS}
        # Fora do descanso, o vídeo que entra na janela em foco que já era sua (autoplay com você deitado) é seu.
        titles = {wid: " ".join(title.split()) for wid, _, title in listed if wid in self._mine}
        for wid, title in titles.items():
            if wid in self._titles and title == " ".join(f.title.split()):
                self._free -= {t for t in wait - resting if t in title
                               and (t not in self._titles[wid] or self._since[t] == now)}
        self._titles = titles
        return rest - self._free

    def _veil(self, rules: dict, now: float, listed: list, blocks: dict[int, str]) -> None:
        """Véu em cada janela bloqueada ou de site em descanso, em foco ou não; renovado a cada segundo."""
        listed = [w for w in listed if w[0]]  # id 0: extensão antiga, sem véu
        veils = [(wid, blocks[wid]) if wid in blocks else
                 (wid, f"{st.name} em descanso\nLibera às {engine.fmt_clock(st.rest_until)}")
                 for wid, key, _ in listed
                 if (st := engine.status(rules, self.state["sites"], key, now)).resting or wid in blocks]
        if veils or self._veiled:
            self.veil(veils)
            self._veiled = bool(veils)

    def render(self) -> bool:
        """Só na linha principal. Site em descanso em foco: cobre a tela, e continua coberta
        mesmo se a linha de trabalho atrasar (falha fechada). Senão a pílula aparece enquanto
        o site está em foco, mais `HIDE_AFTER_SECONDS`."""
        self._rendered_at = time.monotonic()
        snap = self.snapshot
        if not self.pill or snap is None:
            return False
        site = snap.site
        if time.monotonic() - snap.at > STALE_SECONDS:
            site = None
        if site and snap.block:
            self.pill.hide()
            self.cover.show_block(snap.block, "", "Volte ao YouTube com Alt+←.",
                                  "⛔ Shorts" if snap.block == SHORTS else "⛔ Vídeo")
            self._cover_on = True
            return False
        if site and site.resting:
            self.pill.hide()
            left = site.rest_until - self.clock()
            self.cover.show_block(f"{site.name} em descanso", engine.fmt_long(left),
                                  f"Libera às {engine.fmt_clock(site.rest_until)}.", engine.pill_view(site, False)[0])
            self._cover_on = True
            return False
        self.cover.hide()
        self._cover_on = False
        if site:
            self._pill = engine.pill_view(site, snap.counting)
            self._visible_until = max(self._visible_until, snap.at + HIDE_AFTER_SECONDS)
        if time.monotonic() >= self._visible_until:
            self.pill.hide()
        else:
            self.pill.show_message(*self._pill)
        return False

    def _render_timer(self) -> bool:
        self.render()
        return True

    def _work(self) -> None:
        """Linha de trabalho: um ciclo por segundo, descontando o tempo gasto no ciclo."""
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - o contador não pode morrer por um ciclo ruim
                log.exception("Erro no ciclo")
            spent = time.monotonic() - started
            if spent > SLOW_SECONDS:
                log.warning("Ciclo lento: %.1f s (conta só 1 s)", spent)
            if self._cover_on and time.monotonic() - self._rendered_at > HUNG_SECONDS:
                # Janela por cima de tudo e ninguém desenhando: sair destrói as janelas X; o systemd religa.
                log.error("Linha de desenho travada com a tela de descanso; reiniciando")
                os._exit(1)
            self._stop.wait(max(0.05, 1.0 - spent))

    def run(self) -> int:
        import gi
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        # Um daemon só; a janela vê pelo nome no D-Bus se o contador está rodando.
        reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "RequestName", GLib.Variant("(su)", (store.BUS_NAME, 4)), GLib.VariantType("(u)"),
                              Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
        if reply != 1:
            log.error("Já existe um Challenger rodando.")
            return 1
        try:
            gi.require_version("GLibUnix", "2.0")
            from gi.repository import GLibUnix

            signal_add = GLibUnix.signal_add
        except (ValueError, ImportError):  # GLib antiga
            signal_add = GLib.unix_signal_add
        loop = GLib.MainLoop()
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal_add(GLib.PRIORITY_HIGH, sig, lambda *_: loop.quit() or False)
        log.info("Challenger iniciado")
        self._threaded = True
        worker = threading.Thread(target=self._work, name="challenger-trabalho", daemon=True)
        worker.start()
        GLib.timeout_add(RENDER_MS, self._render_timer)
        try:
            loop.run()
        finally:
            self._stop.set()
            self.filter.close()
            worker.join(timeout=3)
            if not worker.is_alive():
                store.save_state(self.state)
                if self._veiled:
                    self.veil([])
            log.info("Encerrado; estado salvo")
        return 0
