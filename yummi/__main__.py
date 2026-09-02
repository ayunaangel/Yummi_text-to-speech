"""Ponto de entrada: ``python -m yummi`` ou o comando ``yummi``."""

from __future__ import annotations

import sys


def main() -> int:
    try:
        import tkinter as tk
    except ImportError:
        print(
            "Tkinter não está disponível nesta instalação do Python.\n"
            "No Windows, reinstale o Python marcando 'tcl/tk and IDLE'.\n"
            "No Linux, instale o pacote python3-tk.",
            file=sys.stderr,
        )
        return 1

    from .ui.app import JanelaYummi

    raiz = tk.Tk()
    JanelaYummi(raiz)
    raiz.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
