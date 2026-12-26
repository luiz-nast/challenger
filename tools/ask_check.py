"""A pergunta do vídeo de lazer, com cliques de verdade, num GNOME Shell headless à parte.

    /usr/bin/python3 tools/ask_check.py

Shell com XWayland, barramento, HOME e XDG próprios; daemon do repositório (porta do filtro
trocada, modelo falso: "GTA" no título = LAZER); Chrome de teste, mudo, em páginas locais com
título de YouTube; os botões da tela são clicados com o ponteiro virtual do Mutter. As páginas trocam
pelas teclas 1, 2, 3 e 0: no shell headless o botão do ponteiro virtual não chega a janela Wayland. Não sai da sua sessão nem usa a placa.

Imprime um JSON (medidas, conferências e a pasta dos prints); sai com 1 se algo falhar.
CHALLENGER_PRINTS escolhe a pasta dos prints; CHALLENGER_ROOT, o repositório.
"""

from __future__ import annotations

import http.server
import io
import json
import math
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

ROOT = Path(os.environ.get("CHALLENGER_ROOT") or Path(__file__).resolve().parent.parent)
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from veil_check import EXT_ID, HELPER, HELPER_JS  # noqa: E402

RD = "org.gnome.Mutter.RemoteDesktop"
MODEL = """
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
KEYS = {"aula": 2, "gta1": 3, "gta2": 4, "inicio": 11}  # evdev das teclas 1, 2, 3 e 0
NAV = ("<script>addEventListener('keydown',e=>{const to={Digit1:'/aula',Digit2:'/gta1',Digit3:'/gta2',"
       "Digit0:'/inicio'}[e.code];if(to)location.href=to})</script>")
VIDEOS = {"aula": "Aula de negócios", "gta1": "Resumo de GTA", "gta2": "Trailer de GTA 6"}
BUTTON = lambda r, g, b: r < 40 and 140 < g < 200 and 85 < b < 125  # o "Voltar", verde, da tela


def page(name: str) -> str:
    keys = ("<script>for(const t of ['keydown','keyup'])addEventListener(t,e=>"
            "fetch(`/k?${t}:${e.code}:alt=${e.altKey}`,{keepalive:true}))</script>") + NAV
    if name == "inicio":
        return (f'<!doctype html><meta charset=utf-8><title>YouTube</title><body style="background:#222">'
                f'{keys}')
    title = VIDEOS[name]
    return (f'<!doctype html><meta charset=utf-8><title>{title} - YouTube</title><body style="background:#222">'
            f'<audio src="/som.wav" autoplay loop></audio><script>'
            f'navigator.mediaSession.metadata=new MediaMetadata({{title:{json.dumps(title)},artist:"Canal de teste"}})'
            f'</script>{keys}')


def tone() -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(i / 3))) for i in range(8000 * 12)))
    return out.getvalue()


def daemon(port: str) -> int:
    import logging

    from challenger import filter as filter_mod
    from challenger.daemon import Daemon

    filter_mod.PORT = int(port)  # 18473 é do daemon real
    logging.basicConfig(level=logging.INFO, format="%(asctime)s.%(msecs)03d %(message)s", datefmt="%S")
    return Daemon().run()


def inside() -> int:
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, Gio, GLib

    from challenger import presence

    tmp, prints = Path(os.environ["HOME"]), Path(os.environ["CHALLENGER_PRINTS"])
    keys, wav = [], tone()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.strip("/")
            if path.startswith("k?"):
                keys.append(path[2:])
            body = wav if path == "som.wav" else page(path if path in VIDEOS else "inicio").encode()
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav" if path == "som.wav" else "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    procs, out, checks = [], {}, {}

    def start(cmd, log="/dev/null", **env):
        procs.append(subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=open(log, "w"),
                                      start_new_session=True, env={**os.environ, **env}))

    def call(dest, path, iface, method, args=None, reply=None):
        return bus.call_sync(dest, path, iface, method, args, GLib.VariantType(reply) if reply else None,
                             Gio.DBusCallFlags.NONE, 3000, None).unpack()

    focus = ("org.gnome.Shell", "/io/github/luiz_nast/Challenger/Focus", "io.github.luiz_nast.Challenger.Focus")
    title = lambda: call(*focus, "Get")[1]

    def wait(cond, timeout=8.0, what=""):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if (r := cond()):
                    return r
            except (GLib.Error, OSError, KeyError):
                pass
            time.sleep(0.05)
        if what:
            raise AssertionError(f"não aconteceu em {timeout:.0f} s: {what}")

    def shot(name):
        """Print do shell; devolve {"voltar": centro e beiradas} se o botão verde está à vista."""
        path = str(prints / f"{name}.png")
        call("org.gnome.Shell", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot", "Screenshot",
             GLib.Variant("(bbs)", (False, False, path)))
        pix = GdkPixbuf.Pixbuf.new_from_file(path)
        data, n, stride = pix.get_pixels(), pix.get_n_channels(), pix.get_rowstride()
        pts = []
        for y in range(0, pix.get_height(), 6):
            for x in range(0, pix.get_width(), 6):
                p = y * stride + x * n
                if BUTTON(data[p], data[p + 1], data[p + 2]):
                    pts.append((x, y))
        if len(pts) <= 20:
            return {}
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return {"voltar": ((min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2, min(xs), max(xs))}

    display = xauth = None

    def covered_now():
        """A janela da tela de bloqueio (do tamanho do monitor) está mapeada? Barato: print do shell
        em laço trava o shell de teste e estraga a medida."""
        x = lambda *a: subprocess.run(["xwininfo", "-display", display, *a], capture_output=True, text=True,
                                      env={**os.environ, "XAUTHORITY": str(xauth)}, timeout=3).stdout
        return any("IsViewable" in x("-id", line.split()[0]) for line in x("-root", "-tree").splitlines()
                   if '"Challenger"' in line and "1920x1080" in line)

    session = None

    def rd(method, args=None):
        call(RD, session, RD + ".Session", method, args)

    def pointer():
        f = tmp / "ptr"
        f.unlink(missing_ok=True)
        call("org.gnome.Shell", "/teste", "teste.LookingGlass", "Eval", GLib.Variant("(s)", (
            f"GLib.file_set_contents('{f}', `${{global.get_pointer().slice(0, 2)}}`)",)))
        return [int(float(v)) for v in wait(lambda: f.read_text(), 3, "posição do ponteiro").split(",")]

    def click(x, y):
        # Em laço fechado: um movimento relativo só pode parar nas barreiras das bordas do GNOME.
        for _ in range(8):
            px, py = pointer()
            if abs(px - x) <= 3 and abs(py - y) <= 3:
                break
            rd("NotifyPointerMotionRelative", GLib.Variant("(dd)", (float(x - px), float(y - py))))
            time.sleep(0.1)
        else:
            raise AssertionError(f"o ponteiro não chegou a {x},{y}: está em {pointer()}")
        rd("NotifyPointerButton", GLib.Variant("(ib)", (0x110, True)))
        time.sleep(0.05)
        rd("NotifyPointerButton", GLib.Variant("(ib)", (0x110, False)))
        return time.monotonic()

    def tap(code):
        for down in (True, False):
            rd("NotifyKeyboardKeycode", GLib.Variant("(ub)", (code, down)))
            time.sleep(0.03)

    def used():
        sites = json.loads((tmp / "data/challenger/state.json").read_text())["sites"]
        return {"principal": sites["youtube.com"]["used"], "lazer": sites["youtube.com/lazer"]["used"]}

    def gain(seconds):
        a = used()
        time.sleep(seconds)
        return {k: v - a[k] for k, v in used().items()}

    def playing(video):
        return any(t == video and on for t, on in presence.browser_media())

    def follow(to, what):
        """Vai à página `to` por uma tecla de verdade (a página troca o location); devolve o instante."""
        old = title()
        at = time.monotonic()
        tap(KEYS[to])
        wait(lambda: title() != old, 4, f"ir para {to} ({what})")
        return at

    def alarm(*_):
        raise AssertionError("prazo total estourado")

    signal.signal(signal.SIGALRM, alarm)
    signal.alarm(150)  # cerca de 45 s; mais com o computador ocupado
    try:
        start(["gnome-shell", "--headless", "--wayland", "--wayland-display=challenger-ask",
               "--virtual-monitor", "1920x1080"], log=tmp / "shell.log")
        wait(lambda: call(*focus, "Get"), 25, "extensão responder")
        wait(lambda: "teste.LookingGlass" in call("org.gnome.Shell", "/teste",
             "org.freedesktop.DBus.Introspectable", "Introspect")[0], 10, "extensão de teste")
        time.sleep(1)
        call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
             GLib.Variant("(su)", ("org.gnome.SettingsDaemon.MediaKeys", 4)))
        disp = tmp / "display"
        call("org.gnome.Shell", "/teste", "teste.LookingGlass", "Eval", GLib.Variant(
            "(s)", (f"GLib.file_set_contents('{disp}', GLib.getenv('DISPLAY') || '')",)))
        display = wait(lambda: disp.read_text(), what="DISPLAY do shell de teste")
        assert display != os.environ["USER_DISPLAY"], "DISPLAY é o da sessão real"
        xauth = next(Path(os.environ["XDG_RUNTIME_DIR"]).glob(".mutter-Xwaylandauth*"))
        session = call(RD, "/org/gnome/Mutter/RemoteDesktop", RD, "CreateSession", reply="(o)")[0]
        rd("Start")
        tap(42)  # Shift: o seat já tem teclado, como numa sessão de verdade
        base = f"http://127.0.0.1:{server.server_address[1]}/"
        start(["google-chrome", f"--user-data-dir={tmp / 'chrome'}", "--ozone-platform=wayland", "--no-first-run",
               "--no-default-browser-check", "--disable-sync", "--password-store=basic", "--mute-audio",
               "--alsa-output-device=null", "--autoplay-policy=no-user-gesture-required", "--disable-gpu",
               "--window-size=1400,900", "--new-window", base], WAYLAND_DISPLAY="challenger-ask")
        wait(lambda: title().startswith("YouTube"), 12, "Chrome em foco na inicial")
        start(["/usr/bin/python3", __file__, "--daemon", os.environ["FILTER_PORT"]], log=tmp / "daemon.log",
              DISPLAY=display, XAUTHORITY=str(xauth))
        wait(used, 8, "state.json")
        time.sleep(1)

        # a) educativo
        t0 = follow("aula", "educativo")
        wait(lambda: playing(VIDEOS["aula"]), what="aula tocando no MPRIS")
        time.sleep(1)
        out["a_soma_em_3s"] = g = gain(3)
        seen = shot("a-educativo")
        checks["a) educativo toca, sem tela"] = playing(VIDEOS["aula"]) and "voltar" not in seen
        checks["a) só a cota principal soma"] = g["principal"] >= 2 and g["lazer"] == 0
        follow("inicio", "voltar à inicial")
        wait(lambda: title().startswith("YouTube"), what="inicial")
        time.sleep(1)

        def ask(video, link, name):
            before = used()
            t0 = follow(link, name)
            paused = covered = None
            while time.monotonic() - t0 < 10 and (paused is None or covered is None):
                if paused is None and (VIDEOS[video], False) in presence.browser_media():
                    paused = round(time.monotonic() - t0, 2)
                if covered is None and covered_now():
                    covered = round(time.monotonic() - t0, 2)
                time.sleep(0.05)
            time.sleep(0.5)
            button = shot(name).get("voltar")
            out[name] = {"s_ate_cobrir": covered, "s_ate_pausar": paused, "foco": list(call(*focus, "Get"))[:2],
                         "somou_antes_da_tela": {k: v - before[k] for k, v in used().items()},
                         "player": presence.browser_media()}
            assert covered is not None and button, f"{name}: a tela não apareceu"
            return button

        # b) lazer
        button = ask("gta1", "gta1", "b-pergunta")
        checks["b) tela aparece"] = True
        checks["b) vídeo pausado"] = out["b-pergunta"]["s_ate_pausar"] is not None and not playing(VIDEOS["gta1"])
        checks["b) foco segue no Chrome"] = "chrome" in out["b-pergunta"]["foco"][0].lower()
        checks["b) nada soma com a tela"] = gain(2) == {"principal": 0, "lazer": 0}

        # c) Sim: botão à esquerda do Voltar
        t0 = click(button[2] - 18 - 80, button[1])
        gone = resumed = None
        while time.monotonic() - t0 < 6 and (gone is None or resumed is None):
            if gone is None and not covered_now():
                gone = round(time.monotonic() - t0, 2)
            if resumed is None and playing(VIDEOS["gta1"]):
                resumed = round(time.monotonic() - t0, 2)
            time.sleep(0.05)
        time.sleep(1)
        g = gain(3)
        after = shot("c-depois-do-sim")
        out["c-sim"] = {"s_ate_sumir": gone, "s_ate_tocar": resumed, "soma_em_3s": g}
        checks["c) tela some"] = gone is not None and "voltar" not in after
        checks["c) vídeo volta a tocar sozinho"] = resumed is not None and playing(VIDEOS["gta1"])
        checks["c) só a cota de lazer soma"] = g["lazer"] >= 2 and g["principal"] == 0
        follow("inicio", "voltar à inicial")
        wait(lambda: title().startswith("YouTube"), what="inicial")
        time.sleep(1)

        # d) Voltar
        button = ask("gta2", "gta2", "d-pergunta")
        keys.clear()
        t0 = click(button[0], button[1])
        back = wait(lambda: title().startswith("YouTube") and time.monotonic() - t0, 6)
        gone = wait(lambda: not covered_now() and time.monotonic() - t0, 6)
        time.sleep(1)
        shot("d-depois-do-voltar")
        tap(45)  # X
        time.sleep(0.6)
        out["d-voltar"] = {"s_ate_inicial": back and round(back, 2), "s_ate_sumir": gone and round(gone, 2),
                           "teclas_na_pagina": keys[-6:], "titulo": title()}
        checks["d) volta para a inicial"] = bool(back)
        checks["d) tela some"] = bool(gone)
        checks["d) nenhuma tecla presa"] = "keydown:KeyX:alt=false" in keys

        # e) inicial
        time.sleep(1)
        out["e_soma_em_3s"] = g = gain(3)
        shot("e-inicial")
        checks["e) na inicial nada soma"] = g == {"principal": 0, "lazer": 0}
    except BaseException:  # noqa: BLE001 - até Ctrl+C sai no JSON
        import traceback

        out["erro"] = traceback.format_exc()[-900:]
        if session:
            shot("erro")
    finally:
        signal.alarm(0)
        ok = bool(checks) and all(checks.values()) and "erro" not in out
        for log in ("daemon.log", "shell.log"):
            if (tmp / log).exists() and not ok:
                out[log] = (tmp / log).read_text().splitlines()[-30:]
        for name in ("state.json", "verdicts.json"):
            if (tmp / "data/challenger" / name).exists():
                out[name] = json.loads((tmp / "data/challenger" / name).read_text())
        out["conferido"], out["prints"] = checks, str(prints)
        (tmp / "resultado.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
        for p in reversed(procs):
            try:
                os.killpg(p.pid, signal.SIGTERM)
                p.wait(5)
            except ProcessLookupError:
                pass
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
        server.shutdown()
    return 0 if ok else 1


def main() -> int:
    if sys.argv[1:2] == ["--daemon"]:
        return daemon(sys.argv[2])
    if sys.argv[1:2] == ["--inside"]:
        return inside()
    tmp = Path(tempfile.mkdtemp(prefix="challenger-ask-"))
    prints = Path(os.environ.get("CHALLENGER_PRINTS") or tempfile.mkdtemp(prefix="challenger-ask-prints-"))
    prints.mkdir(parents=True, exist_ok=True)
    try:
        for d in ("run", "cache", "config/glib-2.0/settings", "config/challenger", "data"):
            (tmp / d).mkdir(parents=True)
        (tmp / "run").chmod(0o700)
        exts = tmp / "data/gnome-shell/extensions"
        shutil.copytree(ROOT / "data/gnome-extension", exts / EXT_ID)
        (exts / HELPER).mkdir()
        (exts / HELPER / "metadata.json").write_text(json.dumps(
            {"uuid": HELPER, "name": "teste", "description": "teste", "shell-version": ["50"]}))
        (exts / HELPER / "extension.js").write_text(HELPER_JS)
        (tmp / "config/glib-2.0/settings/keyfile").write_text(
            f"[org/gnome/shell]\nenabled-extensions=['{EXT_ID}', '{HELPER}']\nwelcome-dialog-last-shown-version='999'\n"
            "[org/gnome/desktop/media-handling]\nautomount=false\nautomount-open=false\n")
        rule = lambda name, domains, minutes: {"name": name, "domains": domains, "session_minutes": minutes,
                                               "rest_minutes": 83}
        (tmp / "config/challenger/config.json").write_text(json.dumps({"rules": {
            "youtube.com": rule("YouTube", ["youtube.com"], 60),
            "youtube.com/lazer": rule("YouTube lazer", [], 30)}, "next": None, "idle_seconds": 30}))
        (tmp / "model.py").write_text(MODEL)
        (tmp / "config/challenger/filter.json").write_text(json.dumps(
            {"command": ["/usr/bin/python3", str(tmp / "model.py")], "criteria": "teste"}))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        drop = ("WAYLAND_DISPLAY", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XAUTHORITY", "PULSE_SERVER")
        env = {k: v for k, v in os.environ.items() if k not in drop}
        env.update(HOME=str(tmp), XDG_RUNTIME_DIR=str(tmp / "run"), XDG_DATA_HOME=str(tmp / "data"),
                   XDG_CONFIG_HOME=str(tmp / "config"), XDG_CACHE_HOME=str(tmp / "cache"),
                   GSETTINGS_BACKEND="keyfile", GIO_USE_VOLUME_MONITOR="unix", XDG_CURRENT_DESKTOP="GNOME",
                   USER_DISPLAY=os.environ.get("DISPLAY", ""), PYTHONDONTWRITEBYTECODE="1",
                   PULSE_SERVER="unix:/nao-existe", PIPEWIRE_REMOTE="nao-existe", NO_AT_BRIDGE="1",
                   CHALLENGER_ROOT=str(ROOT), CHALLENGER_PRINTS=str(prints), FILTER_PORT=str(port))
        # Os serviços do barramento de teste escrevem na saída: o JSON sai por arquivo, limpo.
        code = subprocess.run(["/usr/bin/dbus-run-session", "--", "/usr/bin/python3", __file__, "--inside"],
                              env=env, timeout=180, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        result = tmp / "resultado.json"
        print(result.read_text() if result.exists() else json.dumps({"erro": f"o teste saiu com {code} sem resultado"}))
        return code
    finally:
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
