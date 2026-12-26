"""Prova: o filtro no YouTube de verdade, com o seu modelo e o seu critério (`filter.json`).

    dbus-run-session -- env -u WAYLAND_DISPLAY xvfb-run -a ~/radar-vagas/.venv/bin/python tools/filter_check.py ID...

Tela virtual (nada aparece na sua), Chrome de teste e respostas numa pasta temporária. Confere que
o título do player é o da janela e mostra canal, resposta e tempo.
"""

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASK = """
import sys, time
from challenger import engine, presence
from challenger.filter import Filter
from challenger.shorts import normal
f = Filter(); f.warm()
while f._server is None or f._asked: time.sleep(.1)
print("modelo pronto", flush=True)
for line in sys.stdin:
    t, title = time.monotonic(), normal(engine.tab_title(line.strip()))
    while title not in dict(presence.browser_media()) and time.monotonic() - t < 8: time.sleep(.1)
    if title not in dict(presence.browser_media()):
        print("SEM AVALIAR (anúncio?)", title, presence.browser_media(), flush=True); continue
    t = time.monotonic(); f.pending({title})
    while title not in f.verdicts and time.monotonic() - t < 10: time.sleep(.02)
    print({True: "EDUCATIVO", False: "LAZER"}.get(f.verdicts.get(title), "SEM RESPOSTA"), f"{time.monotonic() - t:.1f} s",
          title, "|", presence.media_channels().get(title, "?"), flush=True)
f.close()
"""


async def main() -> int:
    from playwright.async_api import async_playwright

    tmp, ok = tempfile.mkdtemp(prefix="challenger-filtro-"), True
    asker = subprocess.Popen(["/usr/bin/python3", "-c", ASK], cwd=ROOT, text=True, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, env={**os.environ, "XDG_DATA_HOME": tmp})
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(f"{tmp}/chrome", channel="chrome", headless=False,
            args=["--no-first-run", "--mute-audio", "--autoplay-policy=no-user-gesture-required"])
        page = ctx.pages[0]
        print((await asyncio.to_thread(asker.stdout.readline)).strip())
        for vid in sys.argv[1:]:
            await page.goto(f"https://www.youtube.com/watch?v={vid}")
            for _ in range(40):
                if (await page.title()) not in ("", "YouTube", "- YouTube"):
                    break
                await asyncio.sleep(0.2)
            asker.stdin.write(await page.title() + " - Google Chrome\n")
            asker.stdin.flush()
            line = (await asyncio.to_thread(asker.stdout.readline)).strip()
            ok &= line.startswith(("EDUCATIVO", "LAZER"))
            print(line)
        await ctx.close()
    asker.stdin.close()
    asker.wait(15)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
