"""Ícone da janela desenhado em código.

Um ``PhotoImage`` pintado à mão evita carregar um .ico do disco e dispensa
o Pillow — o programa continua sendo só Python e Tkinter.
"""

from __future__ import annotations

import tkinter as tk

# Letra Y em pixel art, 8x9, dentro de uma moldura.
_TRACOS_Y = (
    (10, 13), (12, 13), (20, 13), (22, 13),
    (12, 15), (14, 15), (18, 15), (20, 15),
    (14, 17), (16, 17), (18, 17),
    (16, 19), (16, 21), (16, 23),
)


def criar(raiz: tk.Misc) -> tk.PhotoImage:
    """Desenha o ícone e o aplica à janela."""
    icone = tk.PhotoImage(master=raiz, width=32, height=32)

    def pintar(x1, y1, x2, y2, cor):
        icone.put(cor, to=(x1, y1, x2, y2))

    pintar(0, 0, 32, 32, "#000000")
    pintar(4, 4, 28, 28, "#ffffff")
    pintar(6, 6, 26, 26, "#000000")
    pintar(6, 6, 26, 10, "#ffffff")   # a "barra de título" do ícone
    for x in (8, 12, 16):
        pintar(x, 8, x + 2, 10, "#000000")

    for x, y in _TRACOS_Y:
        pintar(x, y, x + 2, y + 2, "#ffffff")

    try:
        raiz.iconphoto(True, icone)
    except tk.TclError:  # pragma: no cover - depende do gerenciador de janelas
        pass
    return icone
