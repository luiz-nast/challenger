"""Daemon. A cada segundo: janela em foco → site da lista? → tem gente? → conta 1 s;
desenha a pílula e, com o site em descanso, a tela de descanso. No YouTube, vídeo de lazer tem cota
própria e a tela pergunta antes (Sim ou Voltar). Fora de foco: vídeo seu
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
from .engine import LEISURE, YOUTUBE
from .filter import Filter
from .presence import COUNTS
from .shorts import Shorts, normal

log = logging.getLogger("challenger")
HIDE_AFTER_SECONDS = 2  # a pílula fica 2 s com o último conteúdo, como no Maverick
STALE_SECONDS = 5  # linha de trabalho travada: a tela de descanso sai para não prender o desktop
HUNG_SECONDS = 10  # linha de desenho travada com a tela por cima: o daemon sai e o systemd religa
SLOW_SECONDS = 1.5
AUTOPLAY_SECONDS = 45  # do fim de um vídeo seu ao começo do próximo na mesma janela (contagem e anúncio)
PLAY_SECONDS = 5  # no descanso, vídeo que começa sem teclado/mouse há mais que isso: foi a IA que deu play
RENDER_MS = 250
SHORTS, ASK = "YouTube Shorts bloqueado", "Quer ver esse vídeo?"
CLICK_SECONDS = 1.5  # clique duplo em Voltar não volta duas páginas
HOLD_SECONDS = 0.35  # depois do Sim a tela ainda segura um segundo clique, que cairia no vídeo


def tab_video(window_title: str) -> str:
    """`(3) Vídeo - YouTube - Google Chrome` -> `Vídeo`."""
    return normal(engine.tab_title(window_title))


def shows(window_title: str, video: str) -> bool:
    """A janela mostra o vídeo? Título curto ("DNA") casaria com tudo: só vale inteiro."""
    return tab_video(window_title) == normal(video) or len(video) >= 4 and video in " ".join(window_title.split())


@dataclass
class Snapshot:
    """O que a linha de trabalho viu no último ciclo; a principal desenha a partir disso."""
    at: float  # relógio monotônico
    site: engine.SiteStatus | None
    counting: bool
    block: str = ""  # SHORTS, ou ASK esperando a sua resposta: coberto mesmo com cota
    title: str = ""  # título da janela em foco
    other: engine.SiteStatus | None = None  # a outra cota do YouTube
    ai: bool = False  # o vídeo em foco é da IA: a tela não oferece Voltar, que mexeria na aba dela


class Daemon:
    def __init__(self, ui: bool = True, get_focus=focus.get, presence=None, clock=time.time,
                 windows=focus.windows, media=presence_mod.browser_media, veil=focus.veil,
                 pause=presence_mod.pause, shorts=None, content=None,
                 back=focus.back, resume=presence_mod.resume) -> None:
        self.config, self._config_mtime = store.load_config(), self._config_stamp()
        self.state = store.load_state()
        self.get_focus, self.clock = get_focus, clock
        self.presence = presence or presence_mod.sample  # presence(limite) -> "mexendo"/"video"/"ausente"
        self.windows, self.media, self.veil, self.pause = windows, media, veil, pause
        self._veiled = False
        self.shorts = shorts or Shorts()  # YouTube Shorts: bloqueado para você, livre para a IA
        self.filter = content or Filter()  # vídeo do YouTube: educativo ou lazer
        self.back, self.resume = back, resume
        self._ok: set[str] = set()  # vídeos de lazer em que você respondeu "Sim"
        self._click: tuple[str, str] | None = None  # (botão, título da janela), à espera da linha de trabalho
        self._clicked_at = self._hold_until = float("-inf")
        self._wake = threading.Event()
        self._played: dict[int, float] = {}  # janela sua -> última vez com um vídeo seu tocando nela
        self._yours: set[str] = set()  # vídeos seus (título normalizado), tocando ou não
        self._stopped: set[str] = set()  # vídeos que o Challenger pausou
        self._was_on: set[str] = set()  # vídeos que tocavam na última vez que o player os mostrou
        self._front: tuple[int | None, str] = (None, "")  # janela em foco e o vídeo dela, no último ciclo
        self._seen_at: dict[int, float] = {}  # janela sua -> última vez vendo nela um vídeo da IA
        self._watched: set[str] = set()  # vídeos da IA que você está vendo
        self._mine: dict[int, str] = {}  # janelas suas: id -> site (estiveram em foco nele com teclado/mouse)
        self._heard: dict[str, str] = self.state["heard"]  # título do vídeo (MPRIS) visto numa janela sua -> site
        self._since: dict[str, float] | None = None  # títulos tocando, seus ou não -> desde quando
        self._front_at = float("-inf")  # última vez com um site da lista em foco
        self._free: set[str] = set(self.state["free"])  # vídeos da IA (tocando ou pausados): nunca pausados
        self.pill = self.cover = None
        if ui:
            from .overlay import Cover, Pill  # GTK só quando há tela

            self.pill, self.cover = Pill(), Cover(self.on_yes, self.on_back)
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
        self._answer()
        now = self.clock()
        self._reload_config()
        rules = engine.rules_today(self.config, engine.day_of(now))
        if not self.filter.config:  # sem o modelo ninguém separa os vídeos: uma cota só
            rules = {k: r for k, r in rules.items() if k != LEISURE}
        f = self.get_focus()
        if f.wm_class.lower() == store.OWN_WM_CLASS and self.snapshot:  # clique na própria tela: nada mudou
            f = self._last_focus
        self._last_focus = f
        sites, seen = self.state["sites"], f.source and not f.locked
        site = engine.site_for_window(f.wm_class, f.title, rules) if seen else None
        before = self._quota(rules, site, f.title, now) if site else None
        who = self.presence(self.config["idle_seconds"]) if before and not before.resting else "repouso"
        counting = bool(site) and who in COUNTS
        # Janela sua: em foco com você mexendo; em descanso ela já está coberta, quem a pôs em foco foi você.
        yours = who == "mexendo" or bool(before and before.resting)
        known = set(self._heard)
        if site:
            self._front_at = now
        wins = self.windows() if seen else None
        self._claim(site, f, wins)
        media = self._listen(rules, now)
        listed, heard = self._media(rules, f, yours, media, wins) if seen else ([], {})
        if site == YOUTUBE and not before.resting:
            self.filter.warm()
        self._owners(now, f, who, listed, heard, known)
        blocks, blocked = self._blocks(rules, now, f, listed, heard)
        heard = {t: self._box(rules, k, t) for t, k in heard.items()}
        block = next((blocks[wid] for wid, _, title in listed if wid in blocks and title == f.title), "")
        # Bloqueado não gasta cota. Com as duas cotas, o YouTube só conta vídeo tocando (`playing`).
        counting = counting and not block and not (site == YOUTUBE and LEISURE in rules)
        playing = {k for t, k in heard.items() if t not in blocked and (
            t not in self._free or t in self._watched and who in COUNTS and shows(f.title, t))}
        # O Chrome só mostra um player: com outra mídia tocando nele (a IA), o vídeo em foco conta pela janela.
        hidden = site == YOUTUBE and not block and tab_video(f.title) in self._yours & self._was_on \
            and any(on for _, on in media) and not any(shows(f.title, t) for t, _ in media)
        if hidden and who == "mexendo":
            playing.add(before.key)
        counted = ({before.key} if counting else set()) | playing
        changed = engine.tick(sites, rules, now, counted, busy=hidden or bool(site) and who == "mexendo")
        after = self._quota(rules, site, f.title, now) if site else None
        self._veil(rules, now, f, listed, blocks)
        # Vídeo seu bloqueado (descanso, Short ou à espera do Sim), tocando onde for (aba de fundo, atrás, PiP): pausa.
        if rest := self._yours_blocked(rules, now, heard, blocked):
            log.info("Pausado (bloqueado): %s", self.pause(rest))
            self._stopped |= rest
            self._played.clear()  # pausado não emenda no próximo: o que começar agora sem você é da IA
        live = {"focus": after and after.key, "presence": who, "source": f.source,
                "counting": bool(after) and after.key in counted}
        free = sorted(self._free)
        if changed or live != self.state.get("live") or len(self._heard) != len(known) or free != self.state["free"]:
            self.state["live"], self.state["free"] = live, free
            store.save_state(self.state)
        event = (site, who, after.resting if after else None, f.source, sorted(playing), block)
        if event != self._last_log:
            log.info("foco=%s presença=%s descanso=%s extensão=%s tocando=%s bloqueio=%s", *event)
            self._last_log = event
        # Sem site em foco, a pílula mostra o site que conta por trás: você sabe que o tempo corre.
        behind = [st for k in sorted(playing) if not (st := engine.status(rules, sites, k, now)).resting]
        shown = after or (behind[0] if behind else None)
        other = LEISURE if after and after.key == YOUTUBE else YOUTUBE
        self.snapshot = Snapshot(
            time.monotonic(), shown, bool(shown) and shown.key in counted, block, f.title if site else "",
            engine.status(rules, sites, other, now) if site == YOUTUBE and LEISURE in rules else None,
            any(shows(f.title, t) for t in self._free))
        if self._threaded:
            from gi.repository import GLib

            GLib.idle_add(self.render)
        else:
            self.render()
        return self.snapshot

    def _answer(self) -> None:
        """O botão que você clicou na tela de bloqueio. Só na linha de trabalho, entre dois ciclos."""
        click, self._click = self._click, None
        if not click:
            return
        button, title = click
        if button == "sim":
            for video in [t for t in self._stopped if normal(t) == tab_video(title)]:  # só o que o Challenger pausou
                self._stopped.discard(video)
                self.resume(video)
        elif tab_video(self.get_focus().title) == tab_video(title):  # a janela em foco ainda é a que estava coberta
            self.back()
            for _ in range(10):  # a página leva um instante para trocar
                time.sleep(0.1)
                if tab_video(self.get_focus().title) != tab_video(title):
                    break

    def _box(self, rules: dict, key: str, title: str) -> str:
        """A cota em que o vídeo conta: a de lazer, se ela existir e o filtro disse que é lazer."""
        return LEISURE if key == YOUTUBE and LEISURE in rules and self.filter.leisure(normal(title)) else key

    def _quota(self, rules: dict, key: str, title: str, now: float) -> engine.SiteStatus:
        """A cota que vale para uma janela. Vídeo do YouTube: a dele. Página sem vídeo (início, busca):
        uma que ainda tenha tempo; ela só descansa quando as duas acabam."""
        sites, video = self.state["sites"], tab_video(title)
        st = engine.status(rules, sites, self._box(rules, key, video), now)
        if key == YOUTUBE and LEISURE in rules and st.resting and not self._is_video(video):
            other = engine.status(rules, sites, LEISURE, now)
            return min(st, other, key=lambda s: s.rest_until)
        return st

    def _is_video(self, title: str) -> bool:
        """`title` (de `tab_video`) é de um vídeo que já tocou, não de uma página do YouTube."""
        return title.lower() != "youtube" and (title in self._heard or title in self.filter.verdicts)

    def _claim(self, site: str | None, f: focus.Focus, wins: list | None) -> None:
        """A janela em foco trocou de vídeo com você mexendo: o vídeo é seu, mesmo que só comece depois
        (anúncio, carregando). Trocar de janela não conta: o vídeo da outra pode ser da IA."""
        wid = next((wid for wid, _, title in wins or () if title == f.title), None)
        video = tab_video(f.title)
        if site and wid is not None and wid == self._front[0] and video != self._front[1] \
                and not any(shows(f.title, t) for t in self._free) and self.presence(PLAY_SECONDS) == "mexendo":
            self._yours.add(video)
        self._front = wid, video

    def _listen(self, rules: dict, now: float) -> list[tuple[str, bool]]:
        """Mídia dos navegadores agora. Anota de quem é cada vídeo que acabou de começar: sem
        teclado/mouse por perto, foi a IA (até com a tela bloqueada). Com você digitando em outro
        programa também, a não ser que seja um vídeo que você já viu (tecla de mídia)."""
        media = [(t, on) for t, on in self.media() if t]
        on, first, before = {t for t, playing in media if playing}, self._since is None, self._since or {}
        self._since = {t: before.get(t, now) for t in on}
        if not first and (new := on - before.keys()):
            if self.presence(PLAY_SECONDS) != "mexendo":
                # Vídeo seu que volta (fone, fim do anúncio) segue seu. O que o Challenger pausou, só a IA daria play.
                self._free |= {t for t in new if normal(t) not in self._yours
                               or t in self._stopped and not self._open(rules, t, now)}
            elif now - self._front_at > PLAY_SECONDS:
                self._free |= new - self._heard.keys()
        self._was_on = self._was_on - {normal(t) for t, _ in media} | {normal(t) for t in on}
        return media

    def _open(self, rules: dict, title: str, now: float) -> bool:
        """Vídeo que você já viu, com cota e sem pergunta pendente."""
        key = self._heard.get(title)
        return key in rules and not self._asks(rules, title, now) and \
            not engine.status(rules, self.state["sites"], self._box(rules, key, title), now).resting

    def _asks(self, rules: dict, title: str, now: float) -> bool:
        """Lazer com tempo sobrando: a tela pergunta, uma vez por vídeo."""
        return (self.filter.leisure(normal(title)) and normal(title) not in self._ok
                and not engine.status(rules, self.state["sites"], self._box(rules, YOUTUBE, title), now).resting)

    def _media(self, rules: dict, f: focus.Focus, yours: bool, media: list, wins: list | None) -> tuple[list, dict]:
        """Janelas de sites da lista (id, site, título) e os vídeos seus tocando agora (título -> site).

        Janela sua: esteve em foco no site com você (`yours`); a de um agente não é. O título do
        vídeo (MPRIS) visto numa janela sua fica guardado: tocando depois por trás, minimizado,
        em outra aba ou em Picture-in-Picture, ainda é seu."""
        # Extensão antiga (até o próximo login): só a janela em foco (id 0) ensina o título; sem véu.
        listed = [(wid, key, title) for wid, cls, title in (wins if wins is not None else [(0, f.wm_class, f.title)])
                  if (key := engine.site_for_window(cls, title, rules))]
        self._mine = {wid: key for wid, key, title in listed
                      if self._mine.get(wid) == key or (yours and title == f.title)}
        # Aprende também com o vídeo pausado: depois ele volta a tocar pelo controle de mídia do GNOME.
        for wid, key, title in listed:
            if wid in self._mine:
                self._heard.update({t: key for t, _ in media if shows(title, t)})
        # De quem é o vídeo só se esquece quando ele sai do player e de todas as janelas.
        playing, tabs = {t for t, _ in media}, [title for _, _, title in listed]
        for titles in (self._free, self._stopped, self._yours, self._was_on):
            titles &= {t for t in titles if t in playing or any(shows(tab, t) for tab in tabs)
                       or any(normal(m) == t for m in playing)}
        return listed, {t: self._heard[t] for t, on in media if on and self._heard.get(t) in rules}

    def _blocks(self, rules: dict, now: float, f: focus.Focus, listed: list, heard: dict) -> tuple[dict[int, str], set[str]]:
        """Bloqueado mesmo com cota: janelas (id -> motivo) e, dos vídeos tocando, os títulos. Manda ao
        filtro os vídeos novos que você vê."""
        yt = {wid: " ".join(title.split()) for wid, key, title in listed if key == YOUTUBE}
        self.shorts.keep(set(yt))
        shorts = {wid for wid, title in yt.items() if self.shorts.window(wid, title)}
        videos = {t for t, k in heard.items() if k == YOUTUBE}
        blocked = {t for t in videos if any(t in yt[wid] for wid in shorts) or self.shorts.title(t)}
        # Título de página ("YouTube", "Busca - YouTube") não é vídeo: não vai para o modelo.
        yours = {normal(t) for t in videos - blocked - (self._free - self._watched) if not t.endswith(" - YouTube")}
        if self._heard.get(video := tab_video(f.title)) == YOUTUBE and video not in self._free and not shorts:
            yours.add(video)  # em foco e pausado: o modelo pode ter falhado antes
        self.filter.pending({t for t in yours if t.lower() != "youtube"})
        asking = {wid: ASK for wid, title in yt.items() if self._asks(rules, tab_video(title), now)}
        return asking | dict.fromkeys(shorts, SHORTS), blocked | {t for t in videos if self._asks(rules, t, now)}

    def _owners(self, now: float, f: focus.Focus, who: str, listed: list, heard: dict, known: set[str]) -> None:
        """Acerta de quem é cada vídeo tocando, agora que se sabe em que janela ele está. O bloqueio é só
        seu: vídeo da IA (`_free`) nunca é pausado, e só gasta a sua cota enquanto você o assiste."""
        # Já tocava antes de você pôr a janela em foco: é da IA.
        self._free |= {t for t in heard.keys() - known if now - self._since[t] > PLAY_SECONDS
                       and normal(t) not in self._yours}
        for wid, _, title in listed:
            if wid in self._mine:
                shown = {t for t in heard if shows(title, t)}
                if now - self._played.get(wid, float("-inf")) <= AUTOPLAY_SECONDS:
                    # Começou agora, logo depois de um vídeo seu na mesma janela: autoplay.
                    self._free -= {t for t in shown if now - self._since[t] <= PLAY_SECONDS}
                if shown - self._free:
                    self._played[wid] = now
                    self._yours |= {normal(t) for t in shown - self._free}
                if now - self._seen_at.get(wid, float("-inf")) <= AUTOPLAY_SECONDS:
                    self._watched |= shown & self._free  # depois do vídeo da IA que você via
                if shown & self._watched and shows(f.title, next(iter(shown & self._watched))):
                    self._seen_at[wid] = now
        self._played = {wid: at for wid, at in self._played.items() if wid in self._mine}
        self._seen_at = {wid: at for wid, at in self._seen_at.items() if wid in self._mine}
        if who == "mexendo":
            self._watched |= {t for t in self._free if shows(f.title, t)}
        self._watched &= self._free

    def _yours_blocked(self, rules: dict, now: float, heard: dict, blocked: set[str]) -> set[str]:
        """Dos vídeos tocando bloqueados (descanso ou `blocked`), os que são seus (para pausar)."""
        return {t for t, k in heard.items() if t not in self._free
                and (t in blocked or engine.status(rules, self.state["sites"], k, now).resting)}

    def _veil(self, rules: dict, now: float, f: focus.Focus, listed: list, blocks: dict[int, str]) -> None:
        """Véu em cada janela bloqueada ou de site em descanso, em foco ou não; renovado a cada segundo."""
        listed = [w for w in listed if w[0]]  # id 0: extensão antiga, sem véu
        veils = [(wid, blocks[wid]) if wid in blocks else  # a pergunta se responde com a janela em foco
                 (wid, f"{st.name} em descanso\nLibera às {engine.fmt_clock(st.rest_until)}")
                 for wid, key, title in listed
                 if (st := self._quota(rules, key, title, now)).resting or wid in blocks]
        front = {wid for wid, _, title in listed if title == f.title}
        veils = [(wid, "" if wid in front else text) for wid, text in veils]  # em foco, quem fala é a tela
        if veils or self._veiled:
            self.veil(veils)
            self._veiled = bool(veils)

    def render(self) -> bool:
        """Só na linha principal. Site em descanso em foco: cobre a tela, e continua coberta
        mesmo se a linha de trabalho atrasar (falha fechada). Senão a pílula aparece enquanto
        o site está em foco, mais `HIDE_AFTER_SECONDS`."""
        self._rendered_at = time.monotonic()
        snap = self.snapshot
        if not self.pill or snap is None or time.monotonic() < self._hold_until:
            return False
        site = snap.site
        if snap.block == ASK and tab_video(snap.title) in self._ok:
            site = None  # retrato de um ciclo que começou antes do seu Sim
        if time.monotonic() - snap.at > STALE_SECONDS:
            site = None
        if site and (snap.block or site.resting):
            self.pill.hide()
            self.cover.show(self._view(snap, site))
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

    def _view(self, snap: Snapshot, site: engine.SiteStatus) -> engine.CoverView:
        back = "" if snap.ai else "Voltar"
        if snap.block == SHORTS:
            return engine.CoverView(SHORTS, back=back and "Voltar para o YouTube")
        if snap.block == ASK:
            return engine.CoverView(ASK, "O Challenger achou que ele não é educativo.", engine.fmt(site.left),
                                    "de lazer para gastar" if site.key == LEISURE else "para gastar", tab_video(snap.title), "Sim, quero ver", back)
        left = engine.fmt_long(site.rest_until - self.clock())
        until = f"para liberar, às {engine.fmt_clock(site.rest_until)}"
        if snap.other and not snap.other.resting:  # só uma das duas cotas do YouTube acabou
            leisure = site.key == LEISURE
            return engine.CoverView(f"Acabou o tempo de {'lazer' if leisure else 'vídeo educativo'}",
                                    "Vídeo educativo continua liberado." if leisure else
                                    f"Ainda restam {engine.fmt(snap.other.left)} de lazer.", left, until, back=back)
        name = "YouTube" if site.key == LEISURE else site.name
        return engine.CoverView(f"{name} em descanso", time=left, time_label=until, pill=engine.pill_view(site, False)[0])

    def on_yes(self, *_) -> None:
        if self.snapshot and self.snapshot.block == ASK and self._clicked("sim", self.snapshot.title):
            self._ok.add(tab_video(self.snapshot.title))
            self._hold_until = time.monotonic() + HOLD_SECONDS

    def on_back(self, *_) -> None:
        if self.snapshot:
            self._clicked("voltar", self.snapshot.title)

    def _clicked(self, button: str, title: str) -> bool:
        if time.monotonic() - self._clicked_at < CLICK_SECONDS:
            return False
        self._clicked_at, self._click = time.monotonic(), (button, title)
        self._wake.set()
        return True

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
            self._wake.wait(max(0.05, 1.0 - spent))  # um clique na tela adianta o próximo ciclo
            self._wake.clear()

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
            self._wake.set()
            self.filter.close()
            worker.join(timeout=3)
            if not worker.is_alive():
                store.save_state(self.state)
                if self._veiled:
                    self.veil([])
            log.info("Encerrado; estado salvo")
        return 0
