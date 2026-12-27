"""Prova: com o YouTube em descanso e a tela por cima, um agente (CDP) continua usando o site.

    ~/radar-vagas/.venv/bin/python tools/agent_rest_check.py     (precisa de playwright e tela desbloqueada)

Chrome de TESTE (perfil temporário, som mudo) no YouTube de verdade e um daemon de TESTE (estado
temporário, já em descanso, com o vídeo marcado como já visto por você). Não mexa no teclado/mouse
durante os ~20 s: vídeo que começa logo depois de um toque seu é tratado como seu.
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"  # "Me at the zoo", o primeiro vídeo do YouTube
TITLE = "Me at the zoo"


def covered() -> bool:
    tree = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True).stdout
    return any("Challenger-daemon" in line and int(line.split("  ")[-2].split("x")[0]) > 800
               for line in tree.splitlines() if "x" in line.split("  ")[-2:][0])


async def main() -> int:
    from playwright.async_api import async_playwright

    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", "challenger.service"]).returncode == 0:
        sys.exit("pare o challenger.service antes (um daemon só)")
    tmp = tempfile.mkdtemp(prefix="challenger-agente-")
    state = Path(tmp, "data", "challenger", "state.json")
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"sites": {"youtube.com": {"used": 900, "rest_until": time.time() + 3600, "at": time.time()}},
                                 "heard": {TITLE: "youtube.com"}}))
    env = {**os.environ, "XDG_CONFIG_HOME": f"{tmp}/config", "XDG_DATA_HOME": f"{tmp}/data", "PYTHONPATH": str(ROOT)}
    env.pop("VIRTUAL_ENV", None)
    result, daemon = {}, None
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(f"{tmp}/chrome", channel="chrome", headless=False,
                                                          args=["--no-first-run", "--mute-audio"])
        try:
            page = ctx.pages[0]
            await page.goto("https://www.youtube.com/")
            with open(f"{tmp}/log", "w") as log:
                daemon = subprocess.Popen(["/usr/bin/python3", "-m", "challenger", "daemon"], env=env, stdout=log, stderr=log)
            for _ in range(20):
                await asyncio.sleep(0.25)
                if covered():
                    break
            result["tela por cima"] = covered()
            box = page.locator("input[name=search_query]").first
            await box.click(timeout=8000)
            await box.press_sequentially("me at the zoo", delay=20)
            await box.press("Enter")
            await page.wait_for_url("**/results**", timeout=8000)
            result["clicou, digitou e buscou"] = True
            await asyncio.sleep(6)  # longe de qualquer toque no teclado de verdade
            await page.goto(VIDEO)
            clock = "document.querySelector('video')?.currentTime ?? 0"
            for _ in range(40):  # wait_for_function esbarra no Trusted Types do YouTube
                if await page.evaluate(clock) > 0.5:
                    break
                await asyncio.sleep(0.25)
            before = await page.evaluate(clock)
            await asyncio.sleep(6)
            result["vídeo andou (s em 6 s)"] = round(await page.evaluate(clock) - before, 1)
            began = time.monotonic()
            shot = await page.screenshot()
            result["print da aba (s)"] = round(time.monotonic() - began, 2)
            result["print da aba (KB)"] = len(shot) // 1024
            result["tela ainda por cima"] = covered()
        finally:
            if daemon:
                daemon.terminate()
                daemon.wait(10)
            await ctx.close()
    result["daemon pausou"] = "Pausado" in Path(tmp, "log").read_text()
    print(json.dumps(result, ensure_ascii=False, indent=1))
    ok = (result["tela por cima"] and result["tela ainda por cima"] and result["vídeo andou (s em 6 s)"] > 4
          and not result["daemon pausou"])
    if not ok:
        print(Path(tmp, "log").read_text())
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
