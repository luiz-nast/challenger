"""Véu da extensão num GNOME Shell à parte (headless), sem sair da sua sessão.

    /usr/bin/python3 tools/veil_check.py            # extensão do repositório desde o início
    /usr/bin/python3 tools/veil_check.py --troca    # começa com a do último commit e troca sem logout

A extensão nova só carrega na sua sessão depois de sair e entrar; aqui ela roda num gnome-shell
headless com barramento D-Bus, XDG_RUNTIME_DIR e HOME próprios. Um Chrome de teste (perfil
temporário) abre uma página magenta com título de YouTube que conta quadros desenhados; uma
janela pequena fica por cima, em foco. Mede por print do próprio shell:

1. `Windows()` lista o Chrome e a janela pequena;
2. com `Veil`, o magenta some e a janela pequena continua à vista (o véu fica abaixo dela);
3. o Chrome continua desenhando quadros por baixo do véu (os agentes seguem trabalhando);
4. sem pedido novo em 5 s o véu sai sozinho; `Veil([])` tira na hora.

Com `--troca`, o shell sobe com a extensão do último commit carregada, o arquivo instalado é
trocado pelo do repositório (como faz o install.sh) e o comando de `tools/troca-sem-logout.txt`
roda pelo mesmo avaliador do Looking Glass (Alt+F2, `lg`): a extensão nova passa a valer sem
sair da sessão.

Imprime um JSON com as medidas (os prints ficam em /tmp/challenger-veu-*/prints); sai com 1 se
algo falhar.
"""

from __future__ import annotations

import http.server
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXT_ID = "challenger@luiz-nast.github.io"
HELPER = "sem-visao-geral@challenger-teste"
HOT_SWAP = (ROOT / "tools" / "troca-sem-logout.txt").read_text().strip()
# Só no teste: fecha a visão geral do início (janelas lado a lado) e roda um comando no avaliador
# do Looking Glass, como se fosse digitado nele.
HELPER_JS = """import Gio from 'gi://Gio';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
const IFACE = '<node><interface name="teste.LookingGlass"><method name="Eval">' +
    '<arg type="s" direction="in"/></method></interface></node>';
export default class T extends Extension {
    enable() {
        Main.layoutManager.connect('startup-complete', () => Main.overview.hide());
        this._dbus = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._dbus.export(Gio.DBus.session, '/teste');
    }
    disable() {}
    Eval(command) { Main.createLookingGlass()._evaluate(command); }
}
"""
TITLE = "Vídeo de teste - YouTube"
PAGE = f"""<!doctype html><meta charset="utf-8"><title>{TITLE}</title>
<body style="background:#ff00ff;margin:0"><script>
let frames = 0;
(function count() {{ frames++; requestAnimationFrame(count); }})();
setInterval(() => fetch('/ping?frames=' + frames), 250);
</script>"""


def inside() -> int:
    """Roda dentro do dbus-run-session: shell, janelas, medidas."""
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, Gio, GLib

    tmp = Path(os.environ["HOME"])
    frames = [0]

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/ping"):
                frames[0] = int(self.path.split("=")[1])
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE.encode())

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    procs = []

    def start(cmd, **env):
        procs.append(subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      start_new_session=True, env={**os.environ, **env}))

    def call(method, reply, args=None, path="/io/github/luiz_nast/Challenger/Focus",
             iface="io.github.luiz_nast.Challenger.Focus"):
        return bus.call_sync("org.gnome.Shell", path, iface, method, args,
                             GLib.VariantType(reply) if reply else None, Gio.DBusCallFlags.NONE, 3000, None)

    def wait(cond, timeout=30.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if (r := cond()):
                    return r
            except GLib.Error:
                pass
            time.sleep(0.25)
        return None

    def shot(name):
        """Print do shell. O Screenshot só atende nomes da lista do GNOME: este barramento é nosso."""
        path = str(tmp / "prints" / f"{name}.png")
        call("Screenshot", "(bs)", GLib.Variant("(bbs)", (False, False, path)),
             path="/org/gnome/Shell/Screenshot", iface="org.gnome.Shell.Screenshot")
        pix = GdkPixbuf.Pixbuf.new_from_file(path)
        data, n, stride = pix.get_pixels(), pix.get_n_channels(), pix.get_rowstride()
        magenta = light = 0
        for y in range(0, pix.get_height(), 4):
            for x in range(0, pix.get_width(), 4):
                r, g, b = data[y * stride + x * n: y * stride + x * n + 3]
                magenta += r > 200 and g < 60 and b > 200
                light += r > 200 and g > 200 and b > 200
        return {"magenta": magenta, "claro": light, "arquivo": path}

    out, ok = {}, True
    try:
        start(["gnome-shell", "--headless", "--wayland", "--no-x11", "--wayland-display=challenger-veu",
               "--virtual-monitor", "1280x720"])
        if not wait(lambda: call("Get", "(ssu)")):
            out["erro"] = "a extensão não respondeu no shell headless"
            return 1
        if os.environ.get("CHALLENGER_TROCA"):
            try:
                call("Windows", "(a(tss))")
                out["erro"] = "a extensão antiga já tinha Windows()"
                return 1
            except GLib.Error:
                pass
            installed = Path(os.environ["XDG_DATA_HOME"]) / "gnome-shell" / "extensions" / EXT_ID / "extension.js"
            shutil.copy(ROOT / "data" / "gnome-extension" / "extension.js", installed)  # o install.sh
            # A extensão de teste liga depois da do Challenger: espera ela responder antes de mandar.
            wait(lambda: "teste.LookingGlass" in call("Introspect", "(s)", path="/teste",
                                                      iface="org.freedesktop.DBus.Introspectable")[0])
            call("Eval", None, GLib.Variant("(s)", (HOT_SWAP,)), path="/teste", iface="teste.LookingGlass")
            out["troca_sem_logout"] = bool(wait(lambda: call("Windows", "(a(tss))"), timeout=10))
            if not out["troca_sem_logout"]:
                return 1
        bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                      GLib.Variant("(su)", ("org.gnome.SettingsDaemon.MediaKeys", 4)), None, Gio.DBusCallFlags.NONE, 1000, None)
        url = f"http://127.0.0.1:{server.server_address[1]}/"
        start(["google-chrome", f"--user-data-dir={tmp / 'chrome'}", "--ozone-platform=wayland", "--no-first-run",
               "--no-default-browser-check", "--disable-sync", "--password-store=basic", "--window-size=1100,620",
               "--new-window", url], WAYLAND_DISPLAY="challenger-veu")
        chrome = wait(lambda: next((w for w in call("Windows", "(a(tss))").unpack()[0] if TITLE in w[2]), None))
        wait(lambda: frames[0] > 30)
        start(["zenity", "--info", "--text=Janela pequena por cima"], WAYLAND_DISPLAY="challenger-veu",
              GDK_BACKEND="wayland")
        small = wait(lambda: next((w for w in call("Windows", "(a(tss))").unpack()[0] if "zenity" in w[1].lower()
                                   or w[2] in ("Informação", "Information")), None))
        out["janelas"] = [list(w) for w in call("Windows", "(a(tss))").unpack()[0]]
        out["chrome"], out["pequena"] = chrome, small
        if not chrome or not small:
            out["erro"] = "Windows() não listou o Chrome e a janela pequena"
            return 1
        time.sleep(2)
        out["antes"] = before = shot("1-antes")

        def veil(items):
            call("Veil", None, GLib.Variant("(a(ts))", (items,)))

        text = "YouTube em descanso\nLibera às 12:00"
        f0 = frames[0]
        for _ in range(4):
            veil([(chrome[0], text)])
            time.sleep(1)
        out["com_veu"] = veiled = shot("2-com-veu")
        time.sleep(1)
        out["quadros_sob_o_veu"] = frames[0] - f0
        time.sleep(6)  # sem renovar: a extensão tira o véu
        out["sem_renovar"] = expired = shot("3-sem-renovar")
        veil([(chrome[0], text)])
        time.sleep(1)
        veil([])
        time.sleep(1)
        out["veil_vazio"] = cleared = shot("4-veil-vazio")
        checks = {
            "magenta à vista antes": before["magenta"] > 1000,
            "véu cobre o magenta": veiled["magenta"] < before["magenta"] * 0.02,
            "janela pequena por cima do véu": veiled["claro"] > before["claro"] * 0.5 and veiled["claro"] > 200,
            "Chrome desenha sob o véu": out["quadros_sob_o_veu"] > 60,
            "véu sai sem renovar": expired["magenta"] > before["magenta"] * 0.9,
            "Veil([]) tira na hora": cleared["magenta"] > before["magenta"] * 0.9,
        }
        out["conferido"] = checks
        ok = all(checks.values())
        return 0 if ok else 1
    finally:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        for p in reversed(procs):
            try:
                os.killpg(p.pid, signal.SIGTERM)
                p.wait(10)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                os.killpg(p.pid, signal.SIGKILL)
        server.shutdown()


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--inside":
        return inside()
    tmp = Path(tempfile.mkdtemp(prefix="challenger-veu-"))
    keep = tmp / "prints"
    try:
        for d in ("run", "cache", "config/glib-2.0/settings"):
            (tmp / d).mkdir(parents=True)
        (tmp / "run").chmod(0o700)
        exts = tmp / "data" / "gnome-shell" / "extensions"
        shutil.copytree(ROOT / "data" / "gnome-extension", exts / EXT_ID)
        troca = "--troca" in sys.argv
        if troca:  # a extensão do último commit, como a que está carregada na sua sessão
            (exts / EXT_ID / "extension.js").write_text(subprocess.run(
                ["git", "show", "HEAD:data/gnome-extension/extension.js"], cwd=ROOT, capture_output=True, text=True,
                check=True).stdout)
        (exts / HELPER).mkdir()
        (exts / HELPER / "metadata.json").write_text(json.dumps(
            {"uuid": HELPER, "name": "teste", "description": "teste", "shell-version": ["50"]}))
        (exts / HELPER / "extension.js").write_text(HELPER_JS)
        # Extensões ligadas; sem montar celular ou pendrive (o shell de teste vê os mesmos aparelhos).
        (tmp / "config/glib-2.0/settings/keyfile").write_text(
            f"[org/gnome/shell]\nenabled-extensions=['{EXT_ID}', '{HELPER}']\nwelcome-dialog-last-shown-version='999'\n"
            "[org/gnome/desktop/media-handling]\nautomount=false\nautomount-open=false\n")
        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(HOME=str(tmp), XDG_RUNTIME_DIR=str(tmp / "run"), XDG_DATA_HOME=str(tmp / "data"),
                   XDG_CONFIG_HOME=str(tmp / "config"), XDG_CACHE_HOME=str(tmp / "cache"),
                   GSETTINGS_BACKEND="keyfile", GIO_USE_VOLUME_MONITOR="unix", XDG_CURRENT_DESKTOP="GNOME",
                   CHALLENGER_TROCA="1" if troca else "")
        keep.mkdir()
        return subprocess.run(["/usr/bin/dbus-run-session", "--", "/usr/bin/python3", __file__, "--inside"], env=env,
                              timeout=180).returncode
    finally:
        for p in tmp.iterdir():
            if p != keep:
                shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
