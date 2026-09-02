"""Camada de áudio: dispositivos, decodificação, reprodução e captura."""

from .loader import Audio, carregar, normalizar, para_mono, reamostrar, salvar_wav
from .loopback import CapturaDeJanela, Janela, listar_janelas
from .player import FonteDispositivo, Ponte, Reprodutor

__all__ = [
    "Audio",
    "CapturaDeJanela",
    "FonteDispositivo",
    "Janela",
    "Ponte",
    "Reprodutor",
    "carregar",
    "listar_janelas",
    "normalizar",
    "para_mono",
    "reamostrar",
    "salvar_wav",
]
