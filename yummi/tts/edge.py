"""Vozes neurais da Microsoft, via ``edge-tts``.

É o motor principal: soa muito melhor que o Google TTS e é gratuito. Como a
biblioteca é assíncrona e o resto do Yummi não é, a corrotina roda num loop
próprio dentro da thread de trabalho.
"""

from __future__ import annotations

import asyncio

from .base import ErroSintese, Fala

VOZ_PADRAO = "pt-BR-FranciscaNeural"


class MotorEdge:
    nome = "edge"

    def __init__(self, voz: str = VOZ_PADRAO):
        self.voz = voz or VOZ_PADRAO

    def sintetizar(self, texto: str) -> Fala:
        texto = texto.strip()
        if not texto:
            raise ErroSintese("Texto vazio.")

        try:
            import edge_tts
        except ImportError as erro:  # pragma: no cover - depende do ambiente
            raise ErroSintese(f"edge-tts não está instalado: {erro}") from erro

        async def coletar() -> bytes:
            pedacos = bytearray()
            comunicacao = edge_tts.Communicate(texto, self.voz)
            async for evento in comunicacao.stream():
                if evento["type"] == "audio":
                    pedacos.extend(evento["data"])
            return bytes(pedacos)

        try:
            mp3 = asyncio.run(coletar())
        except Exception as erro:
            raise ErroSintese(f"edge-tts falhou: {erro}") from erro

        if not mp3:
            raise ErroSintese("edge-tts devolveu áudio vazio.")

        return Fala(mp3=mp3, motor=self.nome, voz=self.voz)


def listar_vozes(prefixo: str = "pt") -> list[str]:
    """Nomes das vozes disponíveis, para quem quiser trocar no config.json."""
    try:
        import edge_tts

        vozes = asyncio.run(edge_tts.list_voices())
    except Exception:
        return []

    return sorted(
        v["ShortName"] for v in vozes if str(v.get("ShortName", "")).startswith(prefixo)
    )
