"""Prova: Short ou vídeo comum, no YouTube de verdade, pelo histórico de um Chrome de TESTE.

    dbus-run-session -- env -u WAYLAND_DISPLAY xvfb-run -a ~/radar-vagas/.venv/bin/python tools/shorts_check.py

Tela virtual (nada aparece na sua) e perfil temporário. Mede quantos segundos até ter certeza.
"""

import asyncio
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASK = ("import sys,time; from pathlib import Path; from challenger.shorts import Shorts\n"
       "s=Shorts(root=Path(sys.argv[1]), media_urls=dict); t=time.monotonic(); r=None\n"
       "while r is None and time.monotonic()-t<15:\n r=s.title(sys.argv[2]); time.sleep(.25)\n"
       "print(r, round(time.monotonic()-t,1))")


async def main() -> int:
    from playwright.async_api import async_playwright

    root, ok = tempfile.mkdtemp(prefix="challenger-shorts-"), True
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(f"{root}/google-chrome", channel="chrome", headless=False,
                                                          args=["--no-first-run", "--mute-audio"])
        page = ctx.pages[0]

        async def check(what: str, want: bool) -> None:
            nonlocal ok
            for _ in range(40):
                if (await page.title()) not in ("", "YouTube"):
                    break
                await asyncio.sleep(0.2)
            title = await page.title()
            out = await asyncio.to_thread(subprocess.run, ["/usr/bin/python3", "-c", ASK, root, title], cwd=ROOT,
                                          capture_output=True, text=True)
            got, took = (out.stdout.split() or [out.stderr, "?"])[:2]
            ok &= got == str(want) and ("/shorts/" in page.url) == want
            print(f"{what:22} Short={got:5} esperado={want!s:5} certeza em {took} s")

        started = time.monotonic()
        await page.goto("https://www.youtube.com/shorts/")
        await check("Short", True)
        first = page.url
        await page.keyboard.press("ArrowDown")
        await page.wait_for_url(lambda u: "/shorts/" in u and u != first, timeout=8000)
        await asyncio.sleep(1)
        await check("próximo Short", True)
        await page.goto("https://www.youtube.com/watch?v=jNQXAC9IVRw")
        await check("vídeo comum", False)
        await ctx.close()
        print(f"total {time.monotonic() - started:.0f} s")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
