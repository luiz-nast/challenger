"""Janelas por cima de tudo: a pílula (a mesma do Maverick) e a tela de descanso.

A pílula é a do Maverick sem mudar nada: janela GTK 3 via XWayland, tipo DOCK, sempre
no topo, no canto superior direito, `Instagram 03:12 / 07:00`.

A tela de bloqueio cobre cada monitor enquanto um site em descanso (ou um vídeo que espera a
sua resposta) está em foco. O relógio tem 60 riscos, um por minuto: verde é tempo que você ainda
tem, cinza é espera. Ela não pega o foco do teclado: a aba continua em foco, então Ctrl+Tab,
Ctrl+W e Alt+Tab funcionam e a tela some no segundo seguinte. Só os botões respondem ao clique, e
quem age é o daemon (`on_yes`, `on_back`): nada aqui toca no navegador.
"""

from __future__ import annotations

import os
from functools import lru_cache

# No GNOME Wayland janela nativa não pode pedir "sempre no topo"; via XWayland pode.
os.environ["GDK_BACKEND"] = "x11"

import gi  # noqa: E402
from gi.repository import GLib  # noqa: E402

# WM_CLASS das janelas X daqui ("Challenger-daemon"): o daemon reconhece foco nelas. Antes do GTK.
GLib.set_prgname("challenger-daemon")  # = store.OWN_WM_CLASS
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkPixbuf, GdkX11, Gtk, Pango  # noqa: E402

from . import engine, store  # noqa: E402

# Pílula: CSS do Maverick (maverick/overlay.py), igual; o texto mora no engine.
PILL_CSS = engine.PILL_CSS.encode()
# Tela de descanso: tema Dose (Hallmark), chão "night". Quase opaca de propósito (0,96, como no
# Maverick): coberto por janela opaca, o GNOME para de desenhar o Chrome, e os agentes que tiram
# print da aba ficariam esperando.
COVER_CSS = b"""
@define-color paper #040807;
@define-color surface #0f1815;
@define-color surface_2 #17231f;
@define-color rule #27302d;
@define-color ink #ecf4ef;
@define-color ink_2 #c9d6cf;
@define-color muted #9aa9a1;
@define-color accent #00a066;
@define-color accent_deep #005f3a;
@define-color mint #a9e8c6;
@define-color on_accent #04140d;

.cover { background-color: alpha(@paper, 0.96); color: @ink; font-family: "Ubuntu Sans", sans-serif; }
.cover-brand { font-size: 15px; font-weight: 500; color: @muted; }
.cover-time { font-family: "Ubuntu Sans Mono", monospace; font-size: 82px; font-weight: 500; letter-spacing: -3px; color: @ink; }
.cover-time.budget { color: @mint; }
.cover-time.long { font-size: 52px; letter-spacing: -2px; }
.cover-time-label { font-size: 17px; color: @muted; }
.cover-title { font-size: 40px; font-weight: 700; letter-spacing: -1px; }
.cover-video { font-size: 20px; font-weight: 500; color: @ink_2; background-color: @surface;
               border-radius: 14px; padding: 12px 22px; }
.cover-text, .cover-hint { font-size: 17px; color: @muted; }
.cover-hint { font-size: 15px; }

.cover-btn { min-height: 62px; padding: 0 32px; border-radius: 14px; font-size: 19px; font-weight: 700;
             background-image: none; text-shadow: none; -gtk-icon-shadow: none; outline: none; }
.cover-back { min-width: 236px; color: @on_accent; background-color: @accent; border: 1px solid @accent;
              box-shadow: 0 4px 0 @accent_deep; }
.cover-back:hover { background-color: shade(@accent, 1.15); }
.cover-yes { min-width: 150px; color: @ink_2; background-color: @surface; border: 1px solid @rule;
             box-shadow: 0 4px 0 @rule; }
.cover-yes:hover { color: @ink; background-color: @surface_2; border-color: @muted; }
.cover-btn:active { box-shadow: none; margin-top: 4px; margin-bottom: -4px; }
.cover-back:active { background-color: shade(@accent, 0.85); }
.cover-btn:focus { box-shadow: 0 0 0 3px @paper, 0 0 0 6px @mint; }
"""
DIAL = 360
# Riscos do relógio (mint, ink_2 e rule do CSS): o SVG não enxerga o CSS do GTK.
MINT, INK_2, RULE = "#a9e8c6", "#c9d6cf", "#27302d"
PILL_MARGIN = 12
_css_done = False


def _css() -> None:
    global _css_done
    if not _css_done:
        provider = Gtk.CssProvider()
        provider.load_from_data(PILL_CSS + COVER_CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        _css_done = True


def _workarea() -> Gdk.Rectangle:
    """Área de trabalho do monitor principal: sem a barra superior e o dock do GNOME."""
    display = Gdk.Display.get_default()
    return (display.get_primary_monitor() or display.get_monitor(0)).get_workarea()


def _no_frame_sync(widget) -> None:
    """Sem sincronizar quadros com o compositor: com ela a janela congela e fica preta
    sob XWayland quando a confirmação para de vir (lição do Maverick)."""
    window = widget.get_window()
    if isinstance(window, GdkX11.X11Window):
        window.set_frame_sync_enabled(False)


def pill_label(text: str = "", state: str = "idle") -> Gtk.Label:
    label = Gtk.Label(label=text)
    label.get_style_context().add_class("pill")
    label.get_style_context().add_class(state)
    return label


class Pill(Gtk.Window):
    """A pílula do Maverick: janela X11 sem decoração, sem foco, fixa acima das outras."""

    def __init__(self) -> None:
        super().__init__(title="Challenger", decorated=False, resizable=False, accept_focus=False,
                         skip_taskbar_hint=True, skip_pager_hint=True, type_hint=Gdk.WindowTypeHint.DOCK)
        _css()
        self.set_keep_above(True)
        self.stick()
        screen = self.get_screen()
        if (visual := screen.get_rgba_visual()) and screen.is_composited():
            self.set_visual(visual)  # transparência
        self.set_app_paintable(True)
        self.connect("delete-event", lambda *_: True)  # não deixa fechar
        self.connect("realize", _no_frame_sync)
        self.label = pill_label()
        self.add(self.label)
        self._state = "idle"
        self.connect("size-allocate", lambda *_: self._place())

    def _place(self) -> None:
        area = _workarea()
        self.move(area.x + area.width - self.get_size()[0] - PILL_MARGIN, area.y + PILL_MARGIN)

    def show_message(self, text: str, state: str) -> None:
        self.label.set_text(text)
        ctx = self.label.get_style_context()
        ctx.remove_class(self._state)
        ctx.add_class(state)
        self._state = state
        if not self.get_visible():
            # Janela X nova a cada aparição: a anterior pode ter parado de ser pintada.
            self.unrealize()
            self.show_all()
        self._place()


def seconds(text: str) -> int:
    """'22:10' ou '1:12:40' em segundos."""
    total = 0
    for part in text.split(":"):
        total = total * 60 + int(part)
    return total


@lru_cache(maxsize=4)  # o tempo muda a cada segundo, os riscos só a cada minuto
def dial(minutes: int, color: str) -> GdkPixbuf.Pixbuf:
    """60 riscos, um por minuto, a partir das 12 h; cada hora cheia vira um aro por dentro.
    SVG e não Cairo: o python do sistema não tem o python3-gi-cairo."""
    hours, rest = divmod(minutes, 60)
    shapes = []
    for i in range(60):
        lit = i < rest
        shapes.append(f'<line y1="{-DIAL / 2 + 6}" y2="{-DIAL / 2 + (30 if lit else 22)}" '
                      f'transform="rotate({i * 6})" stroke="{color if lit else RULE}"/>')
    for hour in range(min(hours, 3)):  # shortcut: desenha até 3 h; o maior descanso hoje é menor
        shapes.append(f'<circle r="{DIAL / 2 - 42 - 10 * hour}" fill="none" stroke="{color}" '
                      f'stroke-opacity="0.55"/>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{DIAL}" height="{DIAL}">'
           f'<g transform="translate({DIAL / 2} {DIAL / 2})" stroke-width="6" stroke-linecap="round">'
           f'{"".join(shapes)}</g></svg>')
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(svg.encode())
    loader.close()
    return loader.get_pixbuf()


class CoverContent(Gtk.Box):
    """Marca, relógio, pergunta, botões e a pílula. Campo vazio some."""

    def __init__(self, on_yes, on_back) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.CENTER,
                         valign=Gtk.Align.CENTER)
        _css()
        self._view: engine.CoverView | None = None
        self._add(self._label("cover-brand", text="Challenger"), 0)

        self.dial = Gtk.Overlay(halign=Gtk.Align.CENTER)
        self.ticks = Gtk.Image()
        self.dial.add(self.ticks)
        middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER,
                         halign=Gtk.Align.CENTER)
        self.time = self._label("cover-time")
        self.time_label = self._label("cover-time-label", chars=24)
        middle.add(self.time)
        middle.add(self.time_label)
        self.dial.add_overlay(middle)
        self.dial.show_all()
        self.dial.set_no_show_all(True)
        self._add(self.dial, 18)

        self.title = self._label("cover-title", chars=36)
        self.video = self._label("cover-video", chars=50)
        self.video.set_lines(2)
        self.video.set_ellipsize(Pango.EllipsizeMode.END)
        self.text = self._label("cover-text", chars=60)
        self._add(self.title, 22)
        self._add(self.video, 14)
        self._add(self.text, 12)

        # "Voltar" fica à direita, maior e verde: é o caminho fácil. "Sim" é legível, sem esconder.
        self.buttons = Gtk.Box(spacing=18, halign=Gtk.Align.CENTER)
        self.yes = self._button("cover-yes", on_yes)
        self.back = self._button("cover-back", on_back)
        self._add(self.buttons, 32)

        self.pill = self._label("pill", "blocked")
        self.hint = self._label("cover-hint")
        self._add(self.pill, 30)
        self._add(self.hint, 24)
        # O GTK foca o primeiro botão ao mostrar ("Sim" ganharia o anel). Sem teclado, sem foco inicial.
        self.connect("map", lambda *_: GLib.idle_add(lambda: self.get_toplevel().set_focus(None)))

    def _add(self, widget, gap: int) -> None:
        widget.set_margin_top(gap)
        self.pack_start(widget, False, False, 0)

    @staticmethod
    def _label(*classes: str, text: str = "", chars: int = 0) -> Gtk.Label:
        label = Gtk.Label(label=text, justify=Gtk.Justification.CENTER, halign=Gtk.Align.CENTER)
        for name in classes:
            label.get_style_context().add_class(name)
        if chars:
            label.set_line_wrap(True)
            label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            label.set_max_width_chars(chars)
        return label

    def _button(self, css: str, callback) -> Gtk.Button:
        button = Gtk.Button(focus_on_click=False)
        for name in ("cover-btn", css):
            button.get_style_context().add_class(name)
        button.connect("clicked", lambda *_: callback())
        button.connect("realize", lambda b: b.get_event_window().set_cursor(
            Gdk.Cursor.new_from_name(b.get_display(), "pointer")))
        self.buttons.pack_start(button, False, False, 0)
        return button

    def update(self, view: engine.CoverView) -> None:
        if view == self._view:  # quatro vezes por segundo; quase sempre igual
            return
        self._view = view
        for widget, value in ((self.title, view.title), (self.video, view.video), (self.text, view.text),
                              (self.pill, view.pill), (self.time_label, view.time_label)):
            widget.set_text(value)
            self._show(widget, value)
        for button, value in ((self.yes, view.yes), (self.back, view.back)):
            button.set_label(value)
            self._show(button, value)
        self._show(self.buttons, view.yes or view.back)
        # Sem Voltar, só o teclado tira a pessoa dali; com ele, aba nova não tem para onde voltar.
        self.hint.set_text("Voltar não mudou nada? Feche esta aba com Ctrl+W." if view.back else
                           "Troque de aba (Ctrl+Tab) ou de aplicativo (Alt+Tab).\n"
                           "Não feche a janela: os agentes continuam trabalhando nela.")

        self.time.set_text(view.time)
        self._show(self.dial, view.time)
        style = self.time.get_style_context()
        for name, on in (("budget", view.yes), ("long", len(view.time) > 5)):
            (style.add_class if on else style.remove_class)(name)
        if view.time:
            try:
                self.ticks.set_from_pixbuf(dial(seconds(view.time) // 60, MINT if view.yes else INK_2))
            except GLib.Error:  # o relógio é enfeite: sem ele a tela ainda cobre
                self.ticks.clear()

    @staticmethod
    def _show(widget, value) -> None:
        widget.set_no_show_all(not value)
        widget.set_visible(bool(value))


class CoverWindow(Gtk.Window):
    """Uma tela de descanso num monitor. Janela X "override-redirect" (POPUP): fica acima
    de tudo, inclusive de navegador em tela cheia, e nunca recebe o foco do teclado."""

    def __init__(self, geometry: Gdk.Rectangle, on_yes, on_back) -> None:
        super().__init__(type=Gtk.WindowType.POPUP, title="Challenger")
        _css()
        self.get_style_context().add_class("cover")
        self.connect("delete-event", lambda *_: True)  # não fecha
        self.connect("key-press-event", lambda *_: True)  # Esc e afins: nada
        self.connect("button-press-event", lambda *_: True)  # clique fora dos botões: nada
        self.connect("realize", _no_frame_sync)
        screen = self.get_screen()
        if (visual := screen.get_rgba_visual()) and screen.is_composited():
            self.set_visual(visual)  # 0,96 de opacidade
        self.set_app_paintable(False)
        self.content = CoverContent(on_yes, on_back)
        self.add(self.content)
        self.set_size_request(geometry.width, geometry.height)
        self.move(geometry.x, geometry.y)


class Cover:
    """Telas de descanso em todos os monitores."""

    def __init__(self, on_yes=lambda: None, on_back=lambda: None) -> None:
        self.windows: list[CoverWindow] = []
        self._places: list[tuple] = []  # monitores cobertos
        self.on_yes, self.on_back = on_yes, on_back

    @property
    def visible(self) -> bool:
        return any(w.get_visible() for w in self.windows)

    def show(self, view: engine.CoverView) -> None:
        display = Gdk.Display.get_default()
        geometries = [display.get_monitor(i).get_geometry() for i in range(display.get_n_monitors())]
        places = [(g.x, g.y, g.width, g.height) for g in geometries]
        if not self.visible or places != self._places:
            self._places = places
            # Janelas X novas a cada aparição (ver Pill.show_message); monitores podem ter mudado.
            for w in self.windows:
                w.destroy()
            self.windows = [CoverWindow(g, self.on_yes, self.on_back) for g in geometries]
        for w in self.windows:
            w.content.update(view)
            if not w.get_visible():
                w.show_all()

    def hide(self) -> None:
        for w in self.windows:
            w.hide()
