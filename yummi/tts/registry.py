"""Monta a lista de motores e tenta um por um, na ordem configurada."""

from __future__ import annotations

from collections.abc import Sequence

from .base import ErroSintese, Fala, MotorTTS
from .edge import MotorEdge
from .google import MotorGoogle


def criar_motores(config) -> list[MotorTTS]:
    """Instancia os motores pedidos no ``config.json``, na ordem dada."""
    fabricas = {
        "edge": lambda: MotorEdge(config["voz_edge"]),
        "google": lambda: MotorGoogle(config["idioma_gtts"]),
    }

    motores: list[MotorTTS] = []
    for nome in config["motores"] or []:
        fabrica = fabricas.get(str(nome).lower())
        if fabrica is not None:
            motores.append(fabrica())

    return motores or [MotorEdge(config["voz_edge"]), MotorGoogle(config["idioma_gtts"])]


def sintetizar(texto: str, motores: Sequence[MotorTTS]) -> Fala:
    """Devolve a primeira síntese que der certo.

    Se todas falharem, levanta um :class:`ErroSintese` que junta o motivo de
    cada motor — mais útil que ver só o erro do último.
    """
    if not motores:
        raise ErroSintese("Nenhum motor de síntese configurado.")

    falhas = []
    for motor in motores:
        try:
            return motor.sintetizar(texto)
        except ErroSintese as erro:
            falhas.append(f"{motor.nome}: {erro}")
        except Exception as erro:  # motor quebrado não pode travar os outros
            falhas.append(f"{motor.nome}: {erro}")

    raise ErroSintese(" | ".join(falhas))
