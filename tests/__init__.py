"""Isola os testes do usuário real: config e estado vão para um diretório temporário."""

import os
import tempfile
import time
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="challenger-tests-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_tmp, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_tmp, "data")
# Virada do dia testada num fuso fixo (sem horário de verão desde 2019).
os.environ["TZ"] = "America/Sao_Paulo"
time.tzset()

# Regras de teste: YouTube com uma cota só e três sites de regra simples.
from challenger import engine  # noqa: E402

DEFAULT_RULES = engine.DEFAULT_RULES_FILE
engine.DEFAULT_RULES_FILE = Path(__file__).with_name("rules.json")
