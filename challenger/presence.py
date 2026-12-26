"""Tem gente ou é agente? Sem câmera: o GNOME diz há quanto tempo ninguém mexe no teclado
ou no mouse, e o MPRIS diz se o navegador está tocando mídia (e pausa o vídeo seu bloqueado e dá
play nele de volta, se você pedir).

Os agentes mexem no Chrome por dentro (pela extensão): não geram teclado nem mouse no
sistema, e quase nunca dão play em vídeo.

| Leitura  | Conta? | Por quê                                            |
|----------|--------|----------------------------------------------------|
| mexendo  | sim    | teclado ou mouse nos últimos `idle_seconds`        |
| video    | sim    | mídia do navegador tocando (vídeo deitado, escuro) |
| ausente  | não    | ninguém mexe e nada toca: agente sozinho           |

GNOME sem resposta conta como "mexendo" (falha fechada).
"""

from __future__ import annotations

from gi.repository import GLib

from .bus import call

COUNTS = {"mexendo", "video"}
LABELS = {"mexendo": "você está mexendo", "video": "vídeo tocando", "ausente": "ninguém mexendo",
          "repouso": "sem contagem agora"}
BROWSERS = ("firefox", "chrom", "brave", "vivaldi", "opera", "edge")


def classify(idle_s: float | None, playing: bool, limit: float) -> str:
    if idle_s is None or idle_s < limit:
        return "mexendo"
    return "video" if playing else "ausente"


def idle_seconds() -> float | None:
    try:
        return call("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core",
                    "org.gnome.Mutter.IdleMonitor", "GetIdletime", "(t)", timeout_ms=300)[0] / 1000
    except GLib.Error:
        return None


def _players():
    """(nome no D-Bus, título com espaços normalizados, tocando, endereço, canal) de cada player MPRIS
    de navegador. Só o Firefox diz o endereço; nos outros vem ""."""
    try:
        names = call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", "(as)")[0]
    except GLib.Error:
        return
    for name in names:
        if not name.startswith("org.mpris.MediaPlayer2.") or not any(b in name.lower() for b in BROWSERS):
            continue
        try:
            props = call(name, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "GetAll", "(a{sv})",
                         GLib.Variant("(s)", ("org.mpris.MediaPlayer2.Player",)), 300)[0]
        except GLib.Error:
            continue
        meta = props.get("Metadata", {})
        title = " ".join(str(meta.get("xesam:title", "")).split())
        artist = " ".join(str(a) for a in meta.get("xesam:artist", ()))
        yield name, title, props.get("PlaybackStatus") == "Playing", str(meta.get("xesam:url", "")), artist


def browser_media() -> list[tuple[str, bool]]:
    """(título, tocando) de cada player de navegador; título "" se ele não diz. O título vem
    também pausado (o vídeo da aba)."""
    return [(title, playing) for _, title, playing, *_ in _players()]


def media_urls() -> dict[str, str]:
    return {title: url for _, title, _, url, _ in _players() if url}


def media_channels() -> dict[str, str]:
    return {title: artist for *_, title, _, _, artist in _players() if artist}


def pause(titles: set[str]) -> list[str]:
    """Pausa o player de navegador que está tocando um destes títulos (vídeo seu de um site em
    descanso) e devolve os pausados. O título é conferido na hora do pedido: se o player passou a
    tocar outra coisa (de um agente), nada é pausado. Nunca dá play."""
    paused = []
    for name, title, playing, *_ in _players():
        if playing and title in titles:
            try:
                call(name, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "Pause", "()", timeout_ms=300)
                paused.append(title)
            except GLib.Error:
                continue
    return paused


def resume(title: str) -> None:
    """Dá play de volta no vídeo que a pergunta pausou. Só no clique em "Sim", só nesse título."""
    for name, playing_title, playing, *_ in _players():
        if playing_title == title and not playing:
            try:
                call(name, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "Play", "()", timeout_ms=300)
            except GLib.Error:
                continue


def media_playing() -> bool:
    return any(playing for _, playing in browser_media())


def sample(limit: float) -> str:
    """Leitura de agora. Só pergunta pela mídia quando ninguém mexe há `limit` segundos."""
    idle = idle_seconds()
    return classify(idle, idle is not None and idle >= limit and media_playing(), limit)
