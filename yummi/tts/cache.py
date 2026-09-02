"""Cache em disco das falas já sintetizadas.

Repetir a mesma frase é o caso mais comum numa soundboard. Guardando o WAV
já decodificado, a segunda vez é instantânea — e funciona sem internet.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .. import paths
from ..audio.loader import Audio, carregar, salvar_wav

LIMITE_ARQUIVOS = 120


def chave(texto: str, motor: str, voz: str) -> str:
    """Identificador estável para a combinação texto + motor + voz."""
    bruto = f"{motor}\x00{voz}\x00{texto.strip()}".encode()
    return hashlib.sha256(bruto).hexdigest()[:32]


def caminho(identificador: str, pasta: Path | None = None) -> Path:
    return (pasta or paths.pasta_cache()) / f"{identificador}.wav"


def obter(identificador: str, pasta: Path | None = None) -> Audio | None:
    """Recupera uma fala do cache, ou ``None`` se ela não estiver lá."""
    arquivo = caminho(identificador, pasta)
    if not arquivo.exists():
        return None

    try:
        audio = carregar(arquivo)
    except Exception:
        arquivo.unlink(missing_ok=True)
        return None

    arquivo.touch()  # marca como usado recentemente, para a limpeza
    return audio


def guardar(identificador: str, audio: Audio, pasta: Path | None = None) -> Path | None:
    """Salva uma fala no cache. Falhar aqui nunca é fatal."""
    try:
        destino = salvar_wav(caminho(identificador, pasta), audio)
        limpar(pasta)
        return destino
    except Exception:
        return None


def limpar(pasta: Path | None = None, limite: int = LIMITE_ARQUIVOS) -> int:
    """Mantém só os arquivos usados mais recentemente. Devolve quantos saíram."""
    alvo = pasta or paths.pasta_cache()
    try:
        arquivos = sorted(alvo.glob("*.wav"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return 0

    removidos = 0
    for arquivo in arquivos[limite:]:
        try:
            arquivo.unlink()
            removidos += 1
        except OSError:
            pass
    return removidos
