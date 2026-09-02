"""Yummi — texto em fala, direto no seu microfone.

O pacote é dividido em camadas independentes:

* :mod:`yummi.tts`    — motores de síntese (edge-tts, gTTS) e cache.
* :mod:`yummi.audio`  — dispositivos, decodificação e reprodução em várias saídas.
* :mod:`yummi.library`— a biblioteca de clipes salvos.
* :mod:`yummi.ui`     — a janela Tkinter.

Só a camada de UI conhece o Tkinter, e só a camada de áudio conhece o
PortAudio. Isso mantém o resto do código testável sem placa de som.
"""

__version__ = "3.0.0"
__all__ = ["__version__"]
