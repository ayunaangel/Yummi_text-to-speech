"""Onde o Yummi guarda configuração, clipes e cache.

Tudo fica fora do repositório, na pasta de dados do usuário, e pode ser
redirecionado com a variável de ambiente ``YUMMI_HOME`` (usada nos testes).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

NOME_APP = "Yummi"


def raiz() -> Path:
    """Pasta base de dados do Yummi."""
    definida = os.environ.get("YUMMI_HOME")
    if definida:
        return Path(definida)

    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"

    return Path(base) / NOME_APP


def _garantir(caminho: Path) -> Path:
    caminho.mkdir(parents=True, exist_ok=True)
    return caminho


def pasta_clipes() -> Path:
    """Onde ficam os áudios da biblioteca."""
    return _garantir(raiz() / "clipes")


def pasta_cache() -> Path:
    """Onde ficam as falas já sintetizadas, para não gerar duas vezes."""
    return _garantir(raiz() / "cache")


def arquivo_config() -> Path:
    """Caminho do ``config.json``."""
    _garantir(raiz())
    return raiz() / "config.json"
