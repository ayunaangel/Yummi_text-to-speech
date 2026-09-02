"""Camada de atalhos, preparada mas desligada.

Os atalhos globais (disparar um clipe com o Yummi minimizado, dentro de um
jogo) exigem um observador de teclado do sistema — hoje o ``pynput``, que
não entra nas dependências porque antivírus e anticheat costumam implicar
com esse tipo de gancho.

Para ligar quando quiser:

1. ``pip install pynput``
2. no ``config.json``, ``"atalhos_globais": true``

O resto do programa fala só com :func:`criar_gerenciador` e não muda.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol


class GerenciadorAtalhos(Protocol):
    """O que a interface espera de qualquer implementação de atalhos."""

    ativo: bool

    def registrar(self, combinacao: str, acao: Callable[[], None]) -> None: ...

    def iniciar(self) -> None: ...

    def parar(self) -> None: ...


class AtalhosDesligados:
    """Implementação padrão: aceita tudo e não faz nada."""

    ativo = False

    def registrar(self, combinacao: str, acao: Callable[[], None]) -> None:
        return None

    def iniciar(self) -> None:
        return None

    def parar(self) -> None:
        return None


class AtalhosGlobais:
    """Implementação real, usada só quando o ``pynput`` está disponível."""

    def __init__(self) -> None:
        from pynput import keyboard  # import tardio: dependência opcional

        self._keyboard = keyboard
        self._mapa: dict[str, Callable[[], None]] = {}
        self._ouvinte = None
        self.ativo = False

    def registrar(self, combinacao: str, acao: Callable[[], None]) -> None:
        self._mapa[combinacao] = acao

    def iniciar(self) -> None:
        if self._ouvinte is not None or not self._mapa:
            return

        self._ouvinte = self._keyboard.GlobalHotKeys(dict(self._mapa))
        self._ouvinte.start()
        self.ativo = True

    def parar(self) -> None:
        if self._ouvinte is not None:
            self._ouvinte.stop()
            self._ouvinte = None
        self.ativo = False


def criar_gerenciador(config) -> GerenciadorAtalhos:
    """Devolve o gerenciador certo para a configuração atual."""
    if not config["atalhos_globais"]:
        return AtalhosDesligados()

    try:
        return AtalhosGlobais()
    except Exception:
        # Sem pynput instalado (ou sem permissão): segue sem atalho global.
        return AtalhosDesligados()
