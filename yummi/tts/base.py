"""Contrato comum entre os motores de síntese.

Todo motor recebe texto e devolve bytes de MP3. Quem chama não precisa saber
se veio da Microsoft, do Google ou de um arquivo de teste — é isso que deixa
trocar de motor (ou adicionar um novo) sem tocar no resto do programa.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


class ErroSintese(RuntimeError):
    """A síntese falhou (sem internet, texto vazio, serviço fora do ar)."""


@dataclass(frozen=True)
class Fala:
    """O resultado de uma síntese."""

    mp3: bytes
    motor: str
    voz: str


@runtime_checkable
class MotorTTS(Protocol):
    """Interface que todo motor precisa cumprir."""

    nome: str
    voz: str

    def sintetizar(self, texto: str) -> Fala:
        """Converte texto em bytes de MP3 ou levanta :class:`ErroSintese`."""
        ...
