"""Motores de síntese de fala."""

from .base import ErroSintese, Fala, MotorTTS
from .registry import criar_motores, sintetizar

__all__ = ["ErroSintese", "Fala", "MotorTTS", "criar_motores", "sintetizar"]
