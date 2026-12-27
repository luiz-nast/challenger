"""Arquivos do usuário, fora do repositório: config em ~/.config/challenger e estado em
~/.local/share/challenger. JSON gravado de forma atômica (temporário + rename)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .engine import LEISURE, YOUTUBE, default_rules

APP_ID = "io.github.luiz_nast.Challenger"
APP_NAME = "Challenger"
BUS_NAME = "io.github.luiz_nast.Challenger.Daemon"  # um daemon só; a janela vê por ele se o contador roda
OWN_WM_CLASS = "challenger-daemon"  # WM_CLASS da pílula e da tela de descanso
IDLE_DEFAULT = 30  # s sem teclado/mouse (e sem mídia tocando) até parar de contar


def config_file() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "challenger" / "config.json"


def state_file() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "challenger" / "state.json"


def filter_file() -> Path:
    """O filtro de conteúdo do YouTube (filter.py): programa, modelo e o critério do usuário."""
    return config_file().with_name("filter.json")


def verdicts_file() -> Path:
    return state_file().with_name("verdicts.json")


def mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Temporário próprio por processo e linha: daemon e janela não pisam um no outro.
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    os.replace(tmp, path)


def _valid_rules(rules) -> bool:
    return isinstance(rules, dict) and all(
        isinstance(r, dict) and isinstance(r.get("name"), str) and r["name"].strip()
        and isinstance(r.get("domains"), list) and all(isinstance(d, str) for d in r["domains"])
        and all(isinstance(r.get(k), (int, float)) and r[k] > 0 for k in ("session_minutes", "rest_minutes"))
        for r in rules.values())


def _with_youtube(rules: dict, base: dict) -> dict:
    """As duas cotas do YouTube estão sempre na lista (na falta, as de `base`); os outros sites são os que
    o usuário puser."""
    return {**{k: r for k, r in base.items() if k in (YOUTUBE, LEISURE)}, **rules}


def load_config() -> dict:
    """Config do usuário; o que estiver faltando ou estragado volta ao padrão do app."""
    data = _read(config_file())
    rules = _with_youtube(data["rules"], default_rules()) if _valid_rules(data.get("rules")) else default_rules()
    nxt = data.get("next")
    if not (isinstance(nxt, dict) and isinstance(nxt.get("from"), str) and _valid_rules(nxt.get("rules"))):
        nxt = None
    else:
        nxt = {**nxt, "rules": _with_youtube(nxt["rules"], rules)}
    idle = data.get("idle_seconds")
    idle = idle if type(idle) in (int, float) and idle > 0 else IDLE_DEFAULT
    return {"rules": rules, "next": nxt, "idle_seconds": idle}


def save_config(config: dict) -> None:
    _write(config_file(), config)


def load_filter() -> dict:
    """{} se o filtro está desligado (sem arquivo) ou se o arquivo está estragado."""
    data = _read(filter_file())
    command, env = data.get("command"), data.get("env", {})
    ok = (isinstance(command, list) and command and all(isinstance(c, str) for c in command)
          and isinstance(env, dict) and all(isinstance(v, str) for v in env.values())
          and isinstance(data.get("criteria"), str))
    return data if ok else {}


def load_verdicts() -> dict[str, bool]:
    return {t: v for t, v in _read(verdicts_file()).items() if isinstance(v, bool)}


def save_verdicts(verdicts: dict[str, bool]) -> None:
    _write(verdicts_file(), verdicts)


def load_state() -> dict:
    data = _read(state_file())
    sites = data.get("sites") if isinstance(data.get("sites"), dict) else {}
    sites = {k: {"used": int(v.get("used", 0)), "rest_until": float(v.get("rest_until", 0)),
                 **({"at": float(v["at"])} if "at" in v else {})}
             for k, v in sites.items() if isinstance(v, dict)
             and all(type(v.get(f, 0)) in (int, float) for f in ("used", "rest_until", "at"))}
    live = data.get("live") if isinstance(data.get("live"), dict) else {}
    heard = data.get("heard") if isinstance(data.get("heard"), dict) else {}
    heard = {t: k for t, k in heard.items() if isinstance(k, str)}  # título do vídeo seu -> site
    free = data.get("free") if isinstance(data.get("free"), list) else []
    return {"sites": sites, "live": live, "heard": heard, "free": [t for t in free if isinstance(t, str)]}


def save_state(state: dict) -> None:
    _write(state_file(), state)
