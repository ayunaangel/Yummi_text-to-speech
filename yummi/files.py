"""Varredura de pastas de áudio.

A aba de arquivos toca MP3 e companhia direto do disco, sem copiar nada
para dentro da biblioteca — é a pasta de sons que você já tem.
"""

from __future__ import annotations

from pathlib import Path

from .audio.loader import EXTENSOES_SUPORTADAS

LIMITE_ARQUIVOS = 500


def listar_audios(
    pasta: Path | str | None,
    recursivo: bool = True,
    limite: int = LIMITE_ARQUIVOS,
) -> list[Path]:
    """Arquivos de áudio de uma pasta, em ordem alfabética.

    Pasta inexistente ou sem permissão devolve lista vazia: a interface
    mostra "nenhum arquivo" em vez de estourar um erro na cara de quem só
    trocou de pasta.
    """
    if not pasta:
        return []

    raiz = Path(pasta)
    if not raiz.is_dir():
        return []

    try:
        candidatos = raiz.rglob("*") if recursivo else raiz.glob("*")
        achados = [
            caminho
            for caminho in candidatos
            if caminho.is_file() and caminho.suffix.lower() in EXTENSOES_SUPORTADAS
        ]
    except OSError:
        return []

    achados.sort(key=lambda c: str(c).lower())
    return achados[:limite]


def rotulo(caminho: Path, base: Path | str | None = None) -> str:
    """Como o arquivo aparece na lista: caminho relativo à pasta escolhida."""
    if base:
        try:
            return str(Path(caminho).relative_to(base))
        except ValueError:
            pass
    return Path(caminho).name


def encurtar(caminho: Path | str, tamanho: int = 46) -> str:
    """Caminho encurtado pelo meio, para caber na largura da janela."""
    texto = str(caminho)
    if len(texto) <= tamanho:
        return texto

    metade = (tamanho - 3) // 2
    return f"{texto[:metade]}...{texto[-metade:]}"
