"""Janela em foco, perguntada ao GNOME Shell pela extensão do Challenger (data/gnome-extension).

No Wayland só o GNOME sabe qual janela está em foco. Até o próximo login a extensão do
Challenger ainda não carregou; nesse meio-tempo vale a do Maverick, que responde igual.
Tela bloqueada: nada em foco. A extensão do Challenger também lista as janelas e põe o
véu escuro por cima das de um site em descanso; a do Maverick e a versão antiga não sabem
(até o próximo login): aí só a janela em foco vale.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from gi.repository import GLib

from .bus import call

SOURCES = (
    ("challenger", "/io/github/luiz_nast/Challenger/Focus", "io.github.luiz_nast.Challenger.Focus"),
    ("maverick", "/io/github/luiz_nast/Maverick/Focus", "io.github.luiz_nast.Maverick.Focus"),
)


@dataclass
class Focus:
    source: str | None  # extensão que respondeu; None = nenhuma (nada conta)
    wm_class: str = ""
    title: str = ""
    locked: bool = False


def get() -> Focus:
    try:
        if call("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver", "GetActive", "(b)")[0]:
            return Focus("locked", locked=True)
    except GLib.Error:
        pass
    for name, path, iface in SOURCES:
        try:
            wm_class, title, _pid = call("org.gnome.Shell", path, iface, "Get", "(ssu)")
            return Focus(name, wm_class, title)
        except GLib.Error:
            continue
    return Focus(None)


def windows() -> list[tuple[int, str, str]] | None:
    """Todas as janelas: (id, wm_class, título). None: a extensão carregada não lista janelas."""
    _, path, iface = SOURCES[0]
    try:
        return call("org.gnome.Shell", path, iface, "Windows", "(a(tss))")[0]
    except GLib.Error:
        return None


def veil(veils: list[tuple[int, str]]) -> None:
    """Véu escuro por cima de cada janela (id, texto); as que ficam de fora perdem o véu.
    Sem pedido novo em 5 s, a extensão tira todos (daemon parado não prende a tela)."""
    _, path, iface = SOURCES[0]
    try:
        call("org.gnome.Shell", path, iface, "Veil", "()", GLib.Variant("(a(ts))", (veils,)))
    except GLib.Error:
        pass


REMOTE = "org.gnome.Mutter.RemoteDesktop"
ALT, LEFT = 56, 105  # códigos evdev das teclas


def back() -> None:
    """Alt+← na janela em foco, pelo teclado virtual do GNOME: a página volta, como se você apertasse.
    Só no clique em Voltar da tela de bloqueio. O navegador recebe a tecla, nada mais."""
    try:
        session = call(REMOTE, "/org/gnome/Mutter/RemoteDesktop", REMOTE, "CreateSession", "(o)")[0]

        def send(method: str, args=None) -> None:
            call(REMOTE, session, f"{REMOTE}.Session", method, "()", args)

        def key(code: int, down: bool) -> None:
            send("NotifyKeyboardKeycode", GLib.Variant("(ub)", (code, down)))
            time.sleep(0.02)

        send("Start")
        try:
            time.sleep(0.1)  # sem estas pausas o GNOME perde as teclas (medido: 0 de 8)
            key(ALT, True)
            key(LEFT, True)
            key(LEFT, False)
            key(ALT, False)
            time.sleep(0.1)
        finally:
            send("Stop")  # solta também o que tiver ficado apertado
    except GLib.Error:
        pass
