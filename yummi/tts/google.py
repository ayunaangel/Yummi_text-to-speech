"""Google Translate TTS, via ``gTTS``.

Fica como reserva: responde quando o edge-tts está fora do ar, e é o motor
que o Yummi usava desde a primeira versão.
"""

from __future__ import annotations

import io

from .base import ErroSintese, Fala

IDIOMA_PADRAO = "pt-br"


class MotorGoogle:
    nome = "google"

    def __init__(self, idioma: str = IDIOMA_PADRAO):
        self.voz = idioma or IDIOMA_PADRAO

    def sintetizar(self, texto: str) -> Fala:
        texto = texto.strip()
        if not texto:
            raise ErroSintese("Texto vazio.")

        try:
            from gtts import gTTS
        except ImportError as erro:  # pragma: no cover - depende do ambiente
            raise ErroSintese(f"gTTS não está instalado: {erro}") from erro

        buffer = io.BytesIO()
        try:
            gTTS(text=texto, lang=self.voz).write_to_fp(buffer)
        except Exception as erro:
            raise ErroSintese(f"gTTS falhou: {erro}") from erro

        mp3 = buffer.getvalue()
        if not mp3:
            raise ErroSintese("gTTS devolveu áudio vazio.")

        return Fala(mp3=mp3, motor=self.nome, voz=self.voz)
