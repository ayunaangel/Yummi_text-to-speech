"""Tema preto e branco, estilo terminal antigo.

Duas cores, uma fonte monoespaçada e bordas de um pixel. Sem gradiente,
sem cor de destaque: o realce é a inversão — fundo branco, texto preto.
"""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

PRETO = "#000000"
PAINEL = "#0b0b0b"
BRANCO = "#ffffff"
CINZA = "#8a8a8a"
APAGADO = "#4a4a4a"

FAMILIAS = ("Consolas", "Courier New", "DejaVu Sans Mono", "Liberation Mono", "Monaco")

_familia_escolhida: str | None = None


def familia() -> str:
    """Primeira fonte monoespaçada disponível no sistema."""
    global _familia_escolhida
    if _familia_escolhida is None:
        disponiveis = set(tkfont.families())
        _familia_escolhida = next((f for f in FAMILIAS if f in disponiveis), "TkFixedFont")
    return _familia_escolhida


def fonte(tamanho: int = 10, negrito: bool = False) -> tuple:
    return (familia(), tamanho, "bold") if negrito else (familia(), tamanho)


def aplicar(raiz: tk.Misc) -> None:
    """Configura os widgets ttk (só o Combobox e a barra de rolagem)."""
    raiz.configure(bg=PRETO)

    estilo = ttk.Style()
    estilo.theme_use("clam")
    estilo.configure(
        "Yummi.TCombobox",
        fieldbackground=PAINEL,
        background=PAINEL,
        foreground=BRANCO,
        arrowcolor=BRANCO,
        bordercolor=BRANCO,
        lightcolor=PAINEL,
        darkcolor=PAINEL,
        insertcolor=BRANCO,
        selectbackground=PAINEL,
        selectforeground=BRANCO,
        padding=(8, 6),
    )
    estilo.map(
        "Yummi.TCombobox",
        fieldbackground=[("readonly", PAINEL), ("disabled", PRETO)],
        foreground=[("readonly", BRANCO), ("disabled", APAGADO)],
        bordercolor=[("focus", BRANCO)],
        # Sem isto, o quadradinho da seta fica claro no tema clam.
        background=[("readonly", PAINEL), ("active", PAINEL), ("pressed", PAINEL)],
        arrowcolor=[("readonly", BRANCO), ("disabled", APAGADO)],
    )
    # As abas: a selecionada inverte, como todo o resto da interface.
    estilo.configure("Yummi.TNotebook", background=PRETO, borderwidth=0, tabmargins=(0, 0, 0, 0))
    estilo.configure(
        "Yummi.TNotebook.Tab",
        background=PRETO,
        foreground=CINZA,
        bordercolor=BRANCO,
        lightcolor=PRETO,
        darkcolor=PRETO,
        padding=(18, 7),
        font=fonte(9),
    )
    estilo.map(
        "Yummi.TNotebook.Tab",
        background=[("selected", BRANCO)],
        foreground=[("selected", PRETO), ("active", BRANCO)],
    )
    estilo.configure(
        "Yummi.Vertical.TScrollbar",
        background=PAINEL,
        troughcolor=PRETO,
        bordercolor=PRETO,
        arrowcolor=BRANCO,
        darkcolor=PAINEL,
        lightcolor=PAINEL,
    )
    estilo.map("Yummi.Vertical.TScrollbar", background=[("active", CINZA)])

    # A lista suspensa do Combobox é um widget Tk clássico por baixo do ttk,
    # então só o option database alcança as cores dela.
    raiz.option_add("*TCombobox*Listbox.background", PAINEL)
    raiz.option_add("*TCombobox*Listbox.foreground", BRANCO)
    raiz.option_add("*TCombobox*Listbox.selectBackground", BRANCO)
    raiz.option_add("*TCombobox*Listbox.selectForeground", PRETO)
    raiz.option_add("*TCombobox*Listbox.font", fonte(9))


class Botao(tk.Frame):
    """Botão retangular de borda branca, que inverte as cores no hover.

    É uma moldura com um rótulo dentro, e não um ``tk.Button``, porque no
    Windows o botão nativo ignora ``highlightthickness`` — a borda de um
    pixel simplesmente não aparecia.
    """

    def __init__(self, parent, texto: str, comando, destaque: bool = False, **kwargs):
        super().__init__(parent, bg=BRANCO, padx=1, pady=1, **kwargs)
        self.comando = comando
        self.destaque = destaque
        self.ligado = True

        self.rotulo = tk.Label(
            self,
            text=texto,
            font=fonte(9, negrito=destaque),
            padx=12,
            pady=5,
            cursor="hand2",
        )
        self.rotulo.pack(fill=tk.BOTH, expand=True)
        self._normalizar()

        self.rotulo.bind("<Enter>", self._realcar)
        self.rotulo.bind("<Leave>", self._normalizar)
        self.rotulo.bind("<Button-1>", self._clicar)

    def _cores_normais(self) -> tuple[str, str]:
        return (BRANCO, PRETO) if self.destaque else (PRETO, BRANCO)

    def _normalizar(self, *_) -> None:
        if not self.ligado:
            self.configure(bg=APAGADO)
            self.rotulo.configure(bg=PRETO, fg=APAGADO, cursor="arrow")
            return

        fundo, frente = self._cores_normais()
        self.configure(bg=BRANCO)
        self.rotulo.configure(bg=fundo, fg=frente, cursor="hand2")

    def _realcar(self, *_) -> None:
        if not self.ligado:
            return
        fundo, frente = self._cores_normais()
        self.rotulo.configure(bg=frente, fg=fundo)

    def _clicar(self, *_) -> None:
        if self.ligado and self.comando is not None:
            self.comando()

    def definir_estado(self, ligado: bool) -> None:
        self.ligado = bool(ligado)
        self._normalizar()

    def definir_texto(self, texto: str) -> None:
        self.rotulo.configure(text=texto)


def rotulo(parent, texto: str, tamanho: int = 9, cor: str = CINZA, fundo: str = PRETO) -> tk.Label:
    """Rótulo curto em caixa alta, do jeito que a interface usa em tudo."""
    return tk.Label(
        parent,
        text=texto,
        bg=fundo,
        fg=cor,
        font=fonte(tamanho),
        anchor="w",
    )


def linha(parent, espessura: int = 1, cor: str = BRANCO) -> tk.Frame:
    """Um filete horizontal, usado como separador."""
    return tk.Frame(parent, bg=cor, height=espessura)


def barra_de_titulo_escura(janela: tk.Misc) -> None:
    """Pinta a barra de título nativa de preto, no Windows 10/11.

    A janela continua sendo a do sistema (com Alt+Tab, snap e minimizar
    funcionando de verdade) — só o desenho dela acompanha o tema.
    """
    if sys.platform != "win32":
        return

    try:
        import ctypes

        janela.update_idletasks()
        alca = ctypes.windll.user32.GetParent(janela.winfo_id())
        ligado = ctypes.c_int(1)
        # 20 é o atributo nas versões atuais; 19 nas builds antigas do Windows 10.
        for atributo in (20, 19):
            resultado = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                alca, atributo, ctypes.byref(ligado), ctypes.sizeof(ligado)
            )
            if resultado == 0:
                break
    except Exception:
        # Sem barra escura em Windows antigo: o resto da janela continua igual.
        pass
