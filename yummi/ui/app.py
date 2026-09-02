"""A janela do Yummi.

Uma janela nativa do sistema (com barra de título de verdade, botão de
minimizar que funciona e Alt+Tab normal), preta e branca por dentro.

São três abas sobre a mesma base: FALA transforma texto em voz, ARQUIVOS
toca MP3 e companhia direto de uma pasta, e PONTE reaplica ao vivo o que
entra por um dispositivo de captura. As três dividem as saídas de áudio
escolhidas em cima e os controles de reprodução embaixo.

Tudo que demora — sintetizar, decodificar, importar — roda em thread
separada; só :meth:`JanelaYummi._na_ui` volta para a thread do Tkinter.
"""

from __future__ import annotations

import math
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from .. import files, paths
from ..audio.devices import (
    Dispositivo,
    destinos_seguros,
    encontrar_por_nome,
    escolher_fonte,
    escolher_saida_monitor,
    escolher_saida_voz,
    listar_entradas,
    listar_saidas,
    tem_cabo_virtual,
)
from ..audio.loader import Audio, carregar
from ..audio.loopback import CapturaDeJanela, ErroLoopback, Janela, listar_janelas
from ..audio.player import FonteDispositivo, Ponte, Reprodutor
from ..config import Config
from ..hotkeys import criar_gerenciador
from ..library import Biblioteca, formatar_tempo, resumir
from ..tts import ErroSintese, cache, criar_motores, sintetizar
from . import icon, theme

SEM_SAIDA = "— sem saída —"
LARGURA_BARRA = 30
TEXTO_EXEMPLO = "Escreva aqui e o Yummi fala por você."
DICA_BIBLIOTECA = "  vazia — escreva um texto e use SALVAR NA BIBLIOTECA"
DICA_ARQUIVOS = "  escolha uma pasta com seus áudios"
SEM_ORIGEM = "— sem origem —"
AJUDA_PONTE = (
    "Escolha a janela do programa e ligue a ponte: o Yummi captura o áudio só "
    "dele — e das abas e processos filhos dele — e joga na saída escolhida lá "
    "em cima. Abriu um programa agora? Clique em ATUALIZAR para ele aparecer. "
    "As entradas de áudio, como a Mixagem estéreo, também servem de origem."
)
TIPOS_DE_AUDIO = (
    ("Áudio", "*.wav *.mp3 *.ogg *.flac *.opus *.aiff"),
    ("Todos os arquivos", "*.*"),
)


class JanelaYummi:
    def __init__(self, raiz: tk.Tk):
        self.raiz = raiz
        self.config = Config.carregar()
        self.biblioteca = Biblioteca(paths.pasta_clipes())
        self.motores = criar_motores(self.config)
        self.atalhos = criar_gerenciador(self.config)

        self.saidas: list[Dispositivo] = []
        self.entradas: list[Dispositivo] = []
        self.janelas: list[Janela] = []
        self.arquivos: list[Path] = []
        self.ponte: Ponte | None = None
        self.fila: queue.Queue = queue.Queue()
        self.bombeamento: str | None = None
        self.reprodutor: Reprodutor | None = None
        self.trabalhando = False
        self.audio_atual: Audio | None = None
        self.texto_do_audio = ""

        raiz.title("Yummi")
        raiz.geometry(self.config["geometria"] or "700x700")
        raiz.minsize(600, 560)
        raiz.protocol("WM_DELETE_WINDOW", self.fechar)

        theme.aplicar(raiz)
        self.icone = icon.criar(raiz)

        self._montar()
        theme.barra_de_titulo_escura(raiz)
        self._ligar_teclas()
        self.atualizar_dispositivos()
        self.atualizar_lista()
        self.atualizar_arquivos()
        self._atualizar_botoes()
        self._bombear_fila()

    # ------------------------------------------------------------------
    # Montagem da interface
    # ------------------------------------------------------------------
    def _montar(self) -> None:
        corpo = tk.Frame(self.raiz, bg=theme.PRETO, padx=18, pady=14)
        corpo.pack(fill=tk.BOTH, expand=True)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(3, weight=1)  # as abas

        self._montar_cabecalho(corpo).grid(row=0, column=0, sticky="ew")
        theme.linha(corpo).grid(row=1, column=0, sticky="ew", pady=(10, 12))
        self._montar_saidas(corpo).grid(row=2, column=0, sticky="ew")

        abas = ttk.Notebook(corpo, style="Yummi.TNotebook")
        abas.grid(row=3, column=0, sticky="nsew", pady=(14, 0))
        abas.add(self._montar_aba_fala(abas), text="FALA")
        abas.add(self._montar_aba_arquivos(abas), text="ARQUIVOS")
        abas.add(self._montar_aba_ponte(abas), text="PONTE")

        self._montar_rodape(corpo).grid(row=4, column=0, sticky="ew", pady=(12, 0))

    def _montar_cabecalho(self, parent: tk.Widget) -> tk.Widget:
        cabecalho = tk.Frame(parent, bg=theme.PRETO)
        cabecalho.columnconfigure(1, weight=1)

        tk.Label(
            cabecalho,
            text="YUMMI",
            bg=theme.PRETO,
            fg=theme.BRANCO,
            font=theme.fonte(20, negrito=True),
        ).grid(row=0, column=0, sticky="w")

        tk.Label(
            cabecalho,
            text="TEXTO  >>  FALA  >>  MICROFONE",
            bg=theme.PRETO,
            fg=theme.CINZA,
            font=theme.fonte(9),
        ).grid(row=0, column=1, sticky="e", padx=(12, 0))

        # Faixa de blocos: puro enfeite, no espírito das telas monocromáticas.
        faixa = tk.Canvas(cabecalho, height=6, bg=theme.PRETO, highlightthickness=0)
        faixa.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        faixa.bind("<Configure>", lambda e: self._desenhar_faixa(faixa))
        return cabecalho

    def _desenhar_faixa(self, canvas: tk.Canvas) -> None:
        """Blocos que vão rareando da esquerda para a direita."""
        canvas.delete("all")
        largura = max(canvas.winfo_width(), 1)
        for x in range(0, largura, 6):
            # Quanto mais à direita, maior a chance do bloco ser pulado.
            passo = 1 + (x * 6) // largura
            if (x // 6) % passo == 0:
                canvas.create_rectangle(x, 1, x + 3, 5, fill=theme.BRANCO, width=0)

    def _montar_saidas(self, parent: tk.Widget) -> tk.Widget:
        painel = tk.Frame(
            parent,
            bg=theme.PAINEL,
            highlightbackground=theme.APAGADO,
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        painel.columnconfigure(0, weight=1)
        painel.columnconfigure(1, weight=1)

        theme.rotulo(painel, "SAÍDA (VIRA SEU MICROFONE)", fundo=theme.PAINEL).grid(
            row=0, column=0, sticky="w"
        )
        self.combo_voz = ttk.Combobox(painel, state="readonly", style="Yummi.TCombobox")
        self.combo_voz.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(5, 0))
        self.combo_voz.bind("<<ComboboxSelected>>", lambda e: self._salvar_saidas())

        theme.rotulo(painel, "MONITOR (VOCÊ OUVE)", fundo=theme.PAINEL).grid(
            row=0, column=1, sticky="w"
        )
        self.combo_monitor = ttk.Combobox(painel, state="readonly", style="Yummi.TCombobox")
        self.combo_monitor.grid(row=1, column=1, sticky="ew", padx=(0, 8), pady=(5, 0))
        self.combo_monitor.bind("<<ComboboxSelected>>", lambda e: self._salvar_saidas())

        theme.Botao(painel, "ATUALIZAR", self.atualizar_dispositivos).grid(
            row=1, column=2, sticky="e", pady=(5, 0)
        )

        self.aviso_cabo = theme.rotulo(painel, "", tamanho=8, fundo=theme.PAINEL)
        self.aviso_cabo.configure(wraplength=560, justify=tk.LEFT)
        self.aviso_cabo.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        return painel

    # -- aba FALA ------------------------------------------------------
    def _montar_aba_fala(self, parent: ttk.Notebook) -> tk.Widget:
        aba = tk.Frame(parent, bg=theme.PRETO, padx=2, pady=12)
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(1, weight=2)  # texto
        aba.rowconfigure(4, weight=3)  # biblioteca

        theme.rotulo(aba, "TEXTO").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self._montar_editor(aba).grid(row=1, column=0, sticky="nsew")
        self._montar_acoes(aba).grid(row=2, column=0, sticky="ew", pady=(10, 0))

        theme.rotulo(aba, "BIBLIOTECA").grid(row=3, column=0, sticky="w", pady=(16, 4))
        self._montar_biblioteca(aba).grid(row=4, column=0, sticky="nsew")
        return aba

    def _montar_editor(self, parent: tk.Widget) -> tk.Widget:
        moldura = tk.Frame(
            parent,
            bg=theme.PRETO,
            highlightbackground=theme.BRANCO,
            highlightthickness=1,
        )
        moldura.columnconfigure(0, weight=1)
        moldura.rowconfigure(0, weight=1)

        self.caixa_texto = tk.Text(
            moldura,
            wrap=tk.WORD,
            height=4,
            bd=0,
            padx=12,
            pady=10,
            bg=theme.PRETO,
            fg=theme.BRANCO,
            insertbackground=theme.BRANCO,
            selectbackground=theme.BRANCO,
            selectforeground=theme.PRETO,
            font=theme.fonte(11),
            relief=tk.FLAT,
        )
        self.caixa_texto.grid(row=0, column=0, sticky="nsew")
        self.caixa_texto.insert("1.0", TEXTO_EXEMPLO)

        rolagem = ttk.Scrollbar(
            moldura,
            orient=tk.VERTICAL,
            command=self.caixa_texto.yview,
            style="Yummi.Vertical.TScrollbar",
        )
        rolagem.grid(row=0, column=1, sticky="ns")
        self.caixa_texto.configure(yscrollcommand=rolagem.set)
        return moldura

    def _montar_acoes(self, parent: tk.Widget) -> tk.Widget:
        acoes = tk.Frame(parent, bg=theme.PRETO)
        acoes.columnconfigure(0, weight=1)

        theme.rotulo(acoes, "CTRL+ENTER FALA   ·   CTRL+S SALVA   ·   ESC PARA", tamanho=8).grid(
            row=0, column=0, sticky="w"
        )

        self.botao_falar = theme.Botao(acoes, "FALAR", self.falar, destaque=True)
        self.botao_salvar = theme.Botao(acoes, "SALVAR NA BIBLIOTECA", self.salvar_na_biblioteca)

        self.botao_falar.grid(row=0, column=1, padx=(8, 0))
        self.botao_salvar.grid(row=0, column=2, padx=(8, 0))
        return acoes

    def _montar_biblioteca(self, parent: tk.Widget) -> tk.Widget:
        area = tk.Frame(parent, bg=theme.PRETO)
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)

        self.lista = self._montar_lista(area, self.tocar_selecionado, self.remover_selecionado)
        self.lista.bind("<<ListboxSelect>>", lambda e: self._atualizar_botoes())

        # Os botões ficam numa faixa horizontal embaixo da lista: em tela de
        # notebook, uma coluna de cinco botões não cabia na altura da janela.
        botoes = tk.Frame(area, bg=theme.PRETO)
        botoes.grid(row=1, column=0, sticky="ew", pady=(8, 0))

        self.botao_tocar = theme.Botao(botoes, "TOCAR", self.tocar_selecionado, destaque=True)
        self.botao_importar = theme.Botao(botoes, "IMPORTAR", self.importar_clipe)
        self.botao_renomear = theme.Botao(botoes, "RENOMEAR", self.renomear_selecionado)
        self.botao_remover = theme.Botao(botoes, "REMOVER", self.remover_selecionado)
        self.botao_pasta = theme.Botao(
            botoes, "ABRIR PASTA", lambda: self._abrir_no_sistema(self.biblioteca.pasta)
        )

        self._distribuir(
            botoes,
            (
                self.botao_tocar,
                self.botao_importar,
                self.botao_renomear,
                self.botao_remover,
                self.botao_pasta,
            ),
        )
        return area

    # -- aba ARQUIVOS --------------------------------------------------
    def _montar_aba_arquivos(self, parent: ttk.Notebook) -> tk.Widget:
        aba = tk.Frame(parent, bg=theme.PRETO, padx=2, pady=12)
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(2, weight=1)

        topo = tk.Frame(aba, bg=theme.PRETO)
        topo.grid(row=0, column=0, sticky="ew")
        topo.columnconfigure(0, weight=1)

        theme.rotulo(topo, "PASTA DE ÁUDIOS").grid(row=0, column=0, sticky="w")
        theme.Botao(topo, "ESCOLHER PASTA", self.escolher_pasta).grid(row=0, column=1, padx=(8, 0))
        theme.Botao(topo, "RECARREGAR", self.atualizar_arquivos).grid(row=0, column=2, padx=(8, 0))

        self.rotulo_pasta = theme.rotulo(aba, "", tamanho=8, cor=theme.BRANCO)
        self.rotulo_pasta.grid(row=1, column=0, sticky="ew", pady=(6, 6))

        area = tk.Frame(aba, bg=theme.PRETO)
        area.grid(row=2, column=0, sticky="nsew")
        area.columnconfigure(0, weight=1)
        area.rowconfigure(0, weight=1)

        self.lista_arquivos = self._montar_lista(area, self.tocar_arquivo)
        self.lista_arquivos.bind("<<ListboxSelect>>", lambda e: self._atualizar_botoes())

        botoes = tk.Frame(area, bg=theme.PRETO)
        botoes.grid(row=1, column=0, sticky="ew", pady=(8, 0))

        self.botao_tocar_arquivo = theme.Botao(
            botoes, "TOCAR", self.tocar_arquivo, destaque=True
        )
        self.botao_abrir_arquivo = theme.Botao(botoes, "ABRIR ARQUIVO", self.abrir_arquivo)
        self.botao_guardar_arquivo = theme.Botao(
            botoes, "SALVAR NA BIBLIOTECA", self.guardar_arquivo
        )
        self.botao_abrir_pasta_audios = theme.Botao(
            botoes, "ABRIR PASTA", lambda: self._abrir_no_sistema(self.config["pasta_audio"])
        )

        self._distribuir(
            botoes,
            (
                self.botao_tocar_arquivo,
                self.botao_abrir_arquivo,
                self.botao_guardar_arquivo,
                self.botao_abrir_pasta_audios,
            ),
        )
        return aba

    # -- aba PONTE -----------------------------------------------------
    def _montar_aba_ponte(self, parent: ttk.Notebook) -> tk.Widget:
        aba = tk.Frame(parent, bg=theme.PRETO, padx=2, pady=12)
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(2, weight=1)

        topo = tk.Frame(aba, bg=theme.PRETO)
        topo.grid(row=0, column=0, sticky="ew")
        topo.columnconfigure(0, weight=1)

        theme.rotulo(topo, "ORIGEM — A JANELA OU A ENTRADA A CAPTURAR").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        self.combo_fonte = ttk.Combobox(topo, state="readonly", style="Yummi.TCombobox")
        self.combo_fonte.grid(row=1, column=0, sticky="ew", padx=(0, 8), pady=(5, 0))
        self.combo_fonte.bind("<<ComboboxSelected>>", lambda e: self._fonte_escolhida())
        theme.Botao(topo, "ATUALIZAR", self.atualizar_dispositivos).grid(
            row=1, column=1, sticky="e", pady=(5, 0)
        )

        ajuda = tk.Frame(
            aba,
            bg=theme.PAINEL,
            highlightbackground=theme.APAGADO,
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        ajuda.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        ajuda.columnconfigure(0, weight=1)
        rotulo_ajuda = theme.rotulo(ajuda, AJUDA_PONTE, tamanho=8, fundo=theme.PAINEL)
        rotulo_ajuda.configure(wraplength=600, justify=tk.LEFT)
        rotulo_ajuda.grid(row=0, column=0, sticky="ew")

        painel = tk.Frame(aba, bg=theme.PRETO)
        painel.grid(row=2, column=0, sticky="new", pady=(14, 0))
        painel.columnconfigure(0, weight=1)

        theme.rotulo(painel, "NÍVEL").grid(row=0, column=0, sticky="w")
        self.medidor = tk.Label(
            painel,
            text=self._texto_nivel(0.0),
            bg=theme.PRETO,
            fg=theme.BRANCO,
            font=theme.fonte(10),
            anchor="w",
        )
        self.medidor.grid(row=1, column=0, sticky="ew", pady=(4, 10))

        self.rotulo_ponte = theme.rotulo(painel, "", tamanho=8)
        self.rotulo_ponte.configure(wraplength=600, justify=tk.LEFT)
        self.rotulo_ponte.grid(row=2, column=0, sticky="ew")

        self.botao_ponte = theme.Botao(painel, "LIGAR A PONTE", self.alternar_ponte, destaque=True)
        self.botao_ponte.grid(row=3, column=0, sticky="w", pady=(12, 0))
        return aba

    def _texto_nivel(self, nivel: float) -> str:
        """Medidor em blocos, em escala de decibéis (-60 dB a 0 dB)."""
        if nivel <= 1e-5:
            proporcao = 0.0
        else:
            decibeis = 20 * math.log10(min(nivel, 1.0))
            proporcao = max(0.0, min(1.0, (decibeis + 60) / 60))

        cheios = int(round(LARGURA_BARRA * proporcao))
        return "█" * cheios + "░" * (LARGURA_BARRA - cheios)

    # -- pedaços reaproveitados ----------------------------------------
    def _montar_lista(self, parent: tk.Widget, ao_tocar, ao_remover=None) -> tk.Listbox:
        """Uma lista preta com moldura branca, igual nas duas abas."""
        moldura = tk.Frame(
            parent,
            bg=theme.PRETO,
            highlightbackground=theme.BRANCO,
            highlightthickness=1,
        )
        moldura.grid(row=0, column=0, sticky="nsew")
        moldura.columnconfigure(0, weight=1)
        moldura.rowconfigure(0, weight=1)

        lista = tk.Listbox(
            moldura,
            bd=0,
            highlightthickness=0,
            activestyle="none",
            bg=theme.PRETO,
            fg=theme.BRANCO,
            selectbackground=theme.BRANCO,
            selectforeground=theme.PRETO,
            font=theme.fonte(10),
            exportselection=False,
        )
        lista.grid(row=0, column=0, sticky="nsew")
        lista.bind("<Double-Button-1>", lambda e: ao_tocar())
        lista.bind("<Return>", lambda e: ao_tocar())
        if ao_remover is not None:
            lista.bind("<Delete>", lambda e: ao_remover())

        # Teclas 1-9 disparam os primeiros itens com a lista em foco. O atalho
        # global (com a janela minimizada) fica em yummi/hotkeys.py.
        for numero in range(1, 10):
            lista.bind(
                str(numero),
                lambda e, alvo=lista, tocar=ao_tocar: self._selecionar_numero(e, alvo, tocar),
            )

        rolagem = ttk.Scrollbar(
            moldura,
            orient=tk.VERTICAL,
            command=lista.yview,
            style="Yummi.Vertical.TScrollbar",
        )
        rolagem.grid(row=0, column=1, sticky="ns")
        lista.configure(yscrollcommand=rolagem.set)
        return lista

    @staticmethod
    def _distribuir(parent: tk.Widget, botoes) -> None:
        for coluna, botao in enumerate(botoes):
            parent.columnconfigure(coluna, weight=1)
            botao.grid(row=0, column=coluna, sticky="ew", padx=(0, 6))

    def _montar_rodape(self, parent: tk.Widget) -> tk.Widget:
        rodape = tk.Frame(parent, bg=theme.PRETO)
        rodape.columnconfigure(0, weight=1)

        self.barra = tk.Label(
            rodape,
            text=self._texto_barra(0, 0, 0),
            bg=theme.PRETO,
            fg=theme.CINZA,
            font=theme.fonte(10),
            anchor="w",
        )
        self.barra.grid(row=0, column=0, sticky="ew")

        # Pausar e parar valem para as duas abas, então moram aqui embaixo.
        self.botao_pausar = theme.Botao(rodape, "PAUSAR", self.alternar_pausa)
        self.botao_pausar.grid(row=0, column=1, padx=(8, 0))
        self.botao_parar = theme.Botao(rodape, "PARAR", self.parar)
        self.botao_parar.grid(row=0, column=2, padx=(8, 0))

        theme.linha(rodape, cor=theme.APAGADO).grid(
            row=1, column=0, columnspan=3, sticky="ew", pady=8
        )

        self.status = tk.StringVar(value="Pronto.")
        tk.Label(
            rodape,
            textvariable=self.status,
            bg=theme.PRETO,
            fg=theme.CINZA,
            font=theme.fonte(9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=620,
        ).grid(row=2, column=0, columnspan=3, sticky="ew")
        return rodape

    def _ligar_teclas(self) -> None:
        self.raiz.bind("<Control-Return>", lambda e: self.falar())
        self.raiz.bind("<Escape>", lambda e: self.parar())
        self.raiz.bind("<Control-s>", lambda e: self.salvar_na_biblioteca())
        self.raiz.bind("<Control-o>", lambda e: self.abrir_arquivo())
        self.raiz.bind("<F5>", lambda e: self.atualizar_dispositivos())

    # ------------------------------------------------------------------
    # Dispositivos
    # ------------------------------------------------------------------
    def atualizar_dispositivos(self) -> None:
        try:
            self.saidas = listar_saidas()
        except Exception as erro:
            self.saidas = []
            self.status.set(f"Não foi possível listar as saídas de áudio: {erro}")

        rotulos = [SEM_SAIDA] + [d.rotulo() for d in self.saidas]
        self.combo_voz["values"] = rotulos
        self.combo_monitor["values"] = rotulos

        voz = encontrar_por_nome(self.saidas, self.config["saida_voz"])
        if voz is None:
            voz = escolher_saida_voz(self.saidas)

        monitor = encontrar_por_nome(self.saidas, self.config["saida_monitor"])
        if monitor is None:
            monitor = escolher_saida_monitor(self.saidas, evitar=voz)

        self.combo_voz.current(self._posicao(voz))
        self.combo_monitor.current(self._posicao(monitor))

        if not self.saidas:
            self.aviso_cabo.configure(text="Nenhuma saída de áudio encontrada.")
        elif not tem_cabo_virtual(self.saidas):
            self.aviso_cabo.configure(
                text="Sem cabo virtual: dá para ouvir, mas ainda não para falar no microfone. "
                "Instale o VB-CABLE e clique em ATUALIZAR."
            )
        else:
            self.aviso_cabo.configure(text="")

        self.atualizar_origens()
        self._salvar_saidas()

    def _posicao(self, dispositivo: Dispositivo | None) -> int:
        if dispositivo is None:
            return 0
        for indice, saida in enumerate(self.saidas, start=1):
            if saida.indice == dispositivo.indice:
                return indice
        return 0

    def _saida_do_combo(self, combo: ttk.Combobox) -> Dispositivo | None:
        indice = combo.current()
        if indice <= 0 or indice > len(self.saidas):
            return None
        return self.saidas[indice - 1]

    def _saidas_escolhidas(self) -> list[Dispositivo]:
        escolhidas = [
            self._saida_do_combo(self.combo_voz),
            self._saida_do_combo(self.combo_monitor),
        ]
        return [d for d in escolhidas if d is not None]

    def _salvar_saidas(self) -> None:
        voz = self._saida_do_combo(self.combo_voz)
        monitor = self._saida_do_combo(self.combo_monitor)
        self.config["saida_voz"] = voz.nome if voz else None
        self.config["saida_monitor"] = monitor.nome if monitor else None
        self.config.salvar()

        # Trocar de saída com a ponte ligada religa a ponte no destino novo.
        if self.ponte is not None:
            self._desligar_ponte()
            self._ligar_ponte()
        else:
            self._descrever_ponte()

    # ------------------------------------------------------------------
    # Ponte (captura ao vivo)
    # ------------------------------------------------------------------
    def atualizar_origens(self) -> None:
        """Recarrega as janelas abertas e os dispositivos de captura."""
        try:
            self.janelas = listar_janelas()
        except Exception:
            self.janelas = []

        try:
            self.entradas = listar_entradas()
        except Exception:
            self.entradas = []

        self.combo_fonte["values"] = (
            [SEM_ORIGEM]
            + [f"JANELA · {j.rotulo()}" for j in self.janelas]
            + [f"ENTRADA · {d.rotulo()}" for d in self.entradas]
        )
        self.combo_fonte.current(self._posicao_da_origem_salva())
        self._descrever_ponte()

    def _posicao_da_origem_salva(self) -> int:
        """Reencontra a origem da última vez — a janela pelo programa.

        O PID muda toda vez que o programa abre, então o que fica salvo é o
        nome do executável: reabriu o Brave, a ponte reencontra o Brave.
        """
        salvo = self.config["fonte_ponte"] or ""
        tipo, _, alvo = salvo.partition(":")

        if tipo == "janela":
            for indice, janela in enumerate(self.janelas, start=1):
                if janela.programa == alvo:
                    return indice
            return 0

        entrada = encontrar_por_nome(self.entradas, alvo) if tipo == "entrada" else None
        if entrada is None:
            # Sem nada salvo, só o retorno de um cabo virtual se auto-escolhe:
            # é a única entrada que quase sempre tem para onde mandar. Sugerir
            # a mixagem estéreo aqui só daria uma origem que seria recusada.
            sugerida = escolher_fonte(self.entradas)
            entrada = sugerida if sugerida is not None and sugerida.cabo_virtual else None

        if entrada is not None:
            for indice, candidata in enumerate(self.entradas, start=1):
                if candidata.indice == entrada.indice:
                    return len(self.janelas) + indice
        return 0

    def _origem_escolhida(self) -> Janela | Dispositivo | None:
        """A janela ou o dispositivo selecionado na caixa de origem."""
        indice = self.combo_fonte.current()
        if indice <= 0:
            return None

        indice -= 1
        if indice < len(self.janelas):
            return self.janelas[indice]

        indice -= len(self.janelas)
        if indice < len(self.entradas):
            return self.entradas[indice]
        return None

    def _dispositivo_de_origem(self) -> Dispositivo | None:
        """Só devolve dispositivo: janela não realimenta, então não filtra."""
        origem = self._origem_escolhida()
        return origem if isinstance(origem, Dispositivo) else None

    def _fonte_escolhida(self) -> None:
        origem = self._origem_escolhida()
        if isinstance(origem, Janela):
            self.config["fonte_ponte"] = f"janela:{origem.programa}"
        elif origem is not None:
            self.config["fonte_ponte"] = f"entrada:{origem.nome}"
        else:
            self.config["fonte_ponte"] = None
        self.config.salvar()

        if self.ponte is not None:
            self._desligar_ponte()
            self._ligar_ponte()
        else:
            self._descrever_ponte()

    def _descrever_ponte(self) -> None:
        """Mostra para onde a ponte vai — e o que ficou de fora, e por quê."""
        origem = self._origem_escolhida()
        if origem is None:
            self.rotulo_ponte.configure(text="Escolha uma origem para capturar.")
            return

        destinos, motivos = destinos_seguros(
            self._dispositivo_de_origem(), self._saidas_escolhidas()
        )
        partes = []
        if destinos:
            partes.append("→ " + ", ".join(d.nome for d in destinos))
        else:
            partes.append("Nenhuma saída utilizável com essa origem.")
        if motivos:
            partes.append("fora para evitar microfonia: " + "; ".join(motivos))
        if self.ponte is not None and self.ponte.erros:
            partes.append("erros: " + " | ".join(self.ponte.erros))

        self.rotulo_ponte.configure(text="   ·   ".join(partes))

    def alternar_ponte(self) -> None:
        if self.ponte is None:
            self._ligar_ponte()
        else:
            self._desligar_ponte()
            self.status.set("Ponte desligada.")

    def _ligar_ponte(self) -> None:
        origem = self._origem_escolhida()
        if origem is None:
            self.status.set("Escolha o que capturar antes de ligar a ponte.")
            return

        destinos, _ = destinos_seguros(
            self._dispositivo_de_origem(), self._saidas_escolhidas()
        )
        if not destinos:
            self.status.set("Nenhuma saída segura para essa origem — veja a aba PONTE.")
            self._descrever_ponte()
            return

        fonte = CapturaDeJanela(origem) if isinstance(origem, Janela) else FonteDispositivo(origem)
        ponte = Ponte(fonte, destinos)
        try:
            ponte.iniciar()
        except ErroLoopback as erro:
            self._falhar("Não consegui capturar esse programa.", str(erro))
            return
        except Exception as erro:
            self._falhar("Não consegui ligar a ponte.", str(erro))
            return

        self.ponte = ponte
        self.status.set(f"Ponte ligada: {fonte.nome} → " + ", ".join(d.nome for d in destinos))
        self._descrever_ponte()
        self._atualizar_botoes()
        self._acompanhar_ponte()

    def _desligar_ponte(self) -> None:
        if self.ponte is not None:
            self.ponte.parar()
            self.ponte = None
        self.medidor.configure(text=self._texto_nivel(0.0))
        self._descrever_ponte()
        self._atualizar_botoes()

    def _acompanhar_ponte(self) -> None:
        if self.ponte is None:
            return

        self.medidor.configure(text=self._texto_nivel(self.ponte.nivel))
        self.raiz.after(80, self._acompanhar_ponte)

    # ------------------------------------------------------------------
    # Falar
    # ------------------------------------------------------------------
    def texto(self) -> str:
        return self.caixa_texto.get("1.0", tk.END).strip()

    def falar(self) -> None:
        texto = self.texto()
        if not texto:
            self.status.set("Escreva alguma coisa antes de falar.")
            return
        if self.trabalhando:
            return

        self.parar()
        self._trabalhar("Sintetizando a fala...", self._sintetizar_e_tocar, texto)

    def _sintetizar_e_tocar(self, texto: str) -> None:
        try:
            audio = self._obter_audio(texto)
        except ErroSintese as erro:
            self._na_ui(self._falhar, "Não consegui gerar a fala.", str(erro))
            return
        except Exception as erro:
            self._na_ui(self._falhar, "Erro ao preparar o áudio.", str(erro))
            return

        self._na_ui(self._tocar_audio, audio, texto)

    def _obter_audio(self, texto: str) -> Audio:
        """Busca no cache antes de pedir a síntese pela rede."""
        for motor in self.motores:
            guardado = cache.obter(cache.chave(texto, motor.nome, motor.voz))
            if guardado is not None:
                return guardado

        fala = sintetizar(texto, self.motores)
        audio = carregar(fala.mp3)
        cache.guardar(cache.chave(texto, fala.motor, fala.voz), audio)
        return audio

    # ------------------------------------------------------------------
    # Reprodução (vale para as duas abas)
    # ------------------------------------------------------------------
    def _tocar_audio(self, audio: Audio, texto: str = "") -> None:
        self.audio_atual = audio
        self.texto_do_audio = texto
        self.trabalhando = False

        saidas = self._saidas_escolhidas()
        if not saidas:
            self.status.set("Escolha ao menos uma saída de áudio.")
            self._atualizar_botoes()
            return

        try:
            reprodutor = Reprodutor(audio, saidas)
            erros = reprodutor.iniciar()
        except Exception as erro:
            self._falhar("Erro ao tocar o áudio.", str(erro))
            return

        self.reprodutor = reprodutor
        if erros:
            self.status.set("Tocando — uma saída falhou: " + " | ".join(erros))
        else:
            self.status.set("Tocando em: " + ", ".join(d.nome for d in saidas))

        self._atualizar_botoes()
        self._acompanhar()

    def alternar_pausa(self) -> None:
        if self.reprodutor is None:
            return

        if self.reprodutor.pausado:
            if self.reprodutor.retomar():
                self.status.set("Tocando.")
            else:
                self.status.set("O áudio já terminou.")
        else:
            self.reprodutor.pausar()
            self.status.set("Pausado.")

        self._atualizar_botoes()

    def parar(self) -> None:
        if self.reprodutor is not None:
            self.reprodutor.parar()
            self.reprodutor = None
            self.status.set("Parado.")
        self.barra.configure(text=self._texto_barra(0, 0, 0))
        self._atualizar_botoes()

    def _acompanhar(self) -> None:
        if self.reprodutor is None:
            return

        percentual, atual, total = self.reprodutor.progresso()
        self.barra.configure(text=self._texto_barra(percentual, atual, total))

        if self.reprodutor.terminou:
            self.reprodutor = None
            self.barra.configure(text=self._texto_barra(100, total, total))
            self.status.set("Pronto.")
            self._atualizar_botoes()
            return

        self.raiz.after(100, self._acompanhar)

    def _texto_barra(self, percentual: float, atual: float, total: float) -> str:
        cheios = int(round(LARGURA_BARRA * max(0.0, min(percentual, 100.0)) / 100))
        blocos = "█" * cheios + "░" * (LARGURA_BARRA - cheios)
        return f"{blocos}  {formatar_tempo(atual)} / {formatar_tempo(total)}"

    def _carregar_e_tocar(self, caminho: Path) -> None:
        try:
            audio = carregar(caminho)
        except Exception as erro:
            self._na_ui(self._falhar, f"Não consegui ler {Path(caminho).name}.", str(erro))
            return

        self._na_ui(self._tocar_audio, audio, "")

    # ------------------------------------------------------------------
    # Biblioteca
    # ------------------------------------------------------------------
    def atualizar_lista(self, selecionar: str | None = None) -> None:
        self.lista.delete(0, tk.END)

        if not len(self.biblioteca):
            # A linha de dica não é selecionável: `_clipe_selecionado` confere
            # a posição contra a lista de clipes, que está vazia.
            self.lista.insert(tk.END, DICA_BIBLIOTECA)
            self.lista.itemconfigure(0, foreground=theme.APAGADO)
            self._atualizar_botoes()
            return

        for posicao, clipe in enumerate(self.biblioteca, start=1):
            self.lista.insert(tk.END, clipe.rotulo(posicao))

        if selecionar:
            for posicao, clipe in enumerate(self.biblioteca):
                if clipe.id == selecionar:
                    self.lista.selection_clear(0, tk.END)
                    self.lista.selection_set(posicao)
                    self.lista.see(posicao)
                    break

        self._atualizar_botoes()

    def _clipe_selecionado(self):
        selecao = self.lista.curselection()
        if not selecao or selecao[0] >= len(self.biblioteca.clipes):
            return None
        return self.biblioteca.clipes[selecao[0]]

    def salvar_na_biblioteca(self) -> None:
        texto = self.texto()
        if not texto:
            self.status.set("Escreva alguma coisa antes de salvar.")
            return
        if self.trabalhando:
            return

        nome = simpledialog.askstring(
            "Salvar clipe",
            "Nome do clipe:",
            initialvalue=resumir(texto),
            parent=self.raiz,
        )
        if nome is None:
            return

        # Se a fala já está na mão (você acabou de tocar esse texto), salva
        # direto, sem pedir tudo de novo para o serviço de síntese.
        if self.audio_atual is not None and self.texto_do_audio == texto:
            self._guardar_clipe(self.audio_atual, nome, texto)
            return

        self._trabalhar("Sintetizando para salvar...", self._sintetizar_e_salvar, texto, nome)

    def _sintetizar_e_salvar(self, texto: str, nome: str) -> None:
        try:
            audio = self._obter_audio(texto)
        except Exception as erro:
            self._na_ui(self._falhar, "Não consegui gerar a fala.", str(erro))
            return

        self._na_ui(self._concluir_salvamento, audio, nome, texto)

    def _concluir_salvamento(self, audio: Audio, nome: str, texto: str) -> None:
        self.trabalhando = False
        self.audio_atual = audio
        self.texto_do_audio = texto
        self._guardar_clipe(audio, nome, texto)

    def _guardar_clipe(self, audio: Audio, nome: str, texto: str) -> None:
        try:
            clipe = self.biblioteca.adicionar_audio(audio, nome or resumir(texto), texto)
        except Exception as erro:
            self._falhar("Não consegui salvar o clipe.", str(erro))
            return

        self.atualizar_lista(selecionar=clipe.id)
        self.status.set(f"Clipe salvo: {clipe.nome}")

    def tocar_selecionado(self) -> None:
        clipe = self._clipe_selecionado()
        if clipe is None or self.trabalhando:
            return

        self.parar()
        self._trabalhar(
            f"Carregando {clipe.nome}...",
            self._carregar_e_tocar,
            self.biblioteca.caminho(clipe),
        )

    def importar_clipe(self) -> None:
        caminho = filedialog.askopenfilename(
            parent=self.raiz,
            title="Importar áudio para a biblioteca",
            filetypes=TIPOS_DE_AUDIO,
        )
        if caminho:
            self._importar_para_biblioteca(caminho)

    def _importar_para_biblioteca(self, caminho: Path | str) -> None:
        try:
            clipe = self.biblioteca.importar(caminho)
        except Exception as erro:
            self._falhar("Não consegui importar esse arquivo.", str(erro))
            return

        self.atualizar_lista(selecionar=clipe.id)
        self.status.set(f"Clipe importado: {clipe.nome}")

    def renomear_selecionado(self) -> None:
        clipe = self._clipe_selecionado()
        if clipe is None:
            return

        nome = simpledialog.askstring(
            "Renomear clipe",
            "Novo nome:",
            initialvalue=clipe.nome,
            parent=self.raiz,
        )
        if not nome:
            return

        self.biblioteca.renomear(clipe.id, nome)
        self.atualizar_lista(selecionar=clipe.id)
        self.status.set("Clipe renomeado.")

    def remover_selecionado(self) -> None:
        clipe = self._clipe_selecionado()
        if clipe is None:
            return

        confirmado = messagebox.askyesno(
            "Remover clipe",
            f"Remover “{clipe.nome}” da biblioteca?\nO arquivo de áudio será apagado.",
            parent=self.raiz,
        )
        if not confirmado:
            return

        self.biblioteca.remover(clipe.id)
        self.atualizar_lista()
        self.status.set("Clipe removido.")

    # ------------------------------------------------------------------
    # Aba de arquivos
    # ------------------------------------------------------------------
    def escolher_pasta(self) -> None:
        pasta = filedialog.askdirectory(
            parent=self.raiz,
            title="Escolher pasta de áudios",
            initialdir=self.config["pasta_audio"] or str(Path.home()),
        )
        if not pasta:
            return

        self.config["pasta_audio"] = pasta
        self.config.salvar()
        self.atualizar_arquivos()

    def atualizar_arquivos(self) -> None:
        pasta = self.config["pasta_audio"]
        self.arquivos = files.listar_audios(pasta)

        self.rotulo_pasta.configure(
            text=files.encurtar(pasta, 70) if pasta else "nenhuma pasta escolhida ainda",
            fg=theme.BRANCO if pasta else theme.CINZA,
        )

        self.lista_arquivos.delete(0, tk.END)
        if not self.arquivos:
            dica = DICA_ARQUIVOS if not pasta else "  nenhum áudio nesta pasta"
            self.lista_arquivos.insert(tk.END, dica)
            self.lista_arquivos.itemconfigure(0, foreground=theme.APAGADO)
            self._atualizar_botoes()
            return

        for posicao, caminho in enumerate(self.arquivos, start=1):
            numero = f"{posicao:>3}. " if posicao <= 9 else "     "
            self.lista_arquivos.insert(tk.END, numero + files.rotulo(caminho, pasta))

        self.status.set(f"{len(self.arquivos)} áudio(s) na pasta.")
        self._atualizar_botoes()

    def _arquivo_selecionado(self) -> Path | None:
        selecao = self.lista_arquivos.curselection()
        if not selecao or selecao[0] >= len(self.arquivos):
            return None
        return self.arquivos[selecao[0]]

    def tocar_arquivo(self) -> None:
        caminho = self._arquivo_selecionado()
        if caminho is None or self.trabalhando:
            return

        self.parar()
        self._trabalhar(f"Carregando {caminho.name}...", self._carregar_e_tocar, caminho)

    def abrir_arquivo(self) -> None:
        """Toca um arquivo qualquer, sem precisar mudar a pasta escolhida."""
        caminho = filedialog.askopenfilename(
            parent=self.raiz,
            title="Abrir áudio",
            filetypes=TIPOS_DE_AUDIO,
            initialdir=self.config["pasta_audio"] or str(Path.home()),
        )
        if not caminho or self.trabalhando:
            return

        # Primeira vez sem pasta definida: adota a do arquivo aberto.
        if not self.config["pasta_audio"]:
            self.config["pasta_audio"] = str(Path(caminho).parent)
            self.config.salvar()
            self.atualizar_arquivos()

        alvo = Path(caminho)
        self.parar()
        self._trabalhar(f"Carregando {alvo.name}...", self._carregar_e_tocar, alvo)

    def guardar_arquivo(self) -> None:
        """Copia o arquivo selecionado para a biblioteca de clipes."""
        caminho = self._arquivo_selecionado()
        if caminho is not None:
            self._importar_para_biblioteca(caminho)

    def _selecionar_numero(self, evento, lista: tk.Listbox, tocar) -> None:
        numero = int(evento.char) - 1
        if 0 <= numero < lista.size():
            lista.selection_clear(0, tk.END)
            lista.selection_set(numero)
            tocar()

    # ------------------------------------------------------------------
    # Infraestrutura
    # ------------------------------------------------------------------
    def _abrir_no_sistema(self, pasta: Path | str | None) -> None:
        """Abre uma pasta no gerenciador de arquivos do sistema."""
        if not pasta:
            self.status.set("Nenhuma pasta escolhida ainda.")
            return

        alvo = str(pasta)
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", alvo])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", alvo])
            else:
                subprocess.Popen(["xdg-open", alvo])
            self.status.set(f"Abrindo {alvo}")
        except Exception as erro:
            self._falhar("Não consegui abrir a pasta.", str(erro))

    def _trabalhar(self, mensagem: str, alvo, *args) -> None:
        """Roda `alvo` numa thread, travando os botões enquanto isso."""
        self.trabalhando = True
        self.status.set(mensagem)
        self._atualizar_botoes()
        threading.Thread(target=alvo, args=args, daemon=True).start()

    def _na_ui(self, funcao, *args) -> None:
        """Agenda uma chamada para rodar na thread do Tkinter.

        Vai por fila, e não por ``after``: o Tk só aceita chamadas da thread
        que criou os widgets. Chamado de uma thread de trabalho, o ``after``
        levanta ``RuntimeError`` e o retorno da síntese se perde no caminho.
        """
        self.fila.put((funcao, args))

    def _bombear_fila(self) -> None:
        """Executa o que as threads deixaram na fila. Roda a cada 40 ms."""
        try:
            if not self.raiz.winfo_exists():
                return
        except tk.TclError:  # a janela já foi embora
            return

        while True:
            try:
                funcao, args = self.fila.get_nowait()
            except queue.Empty:
                break

            try:
                funcao(*args)
            except Exception as erro:  # um retorno com defeito não mata a fila
                self.status.set(f"Erro inesperado: {erro}")

        try:
            self.bombeamento = self.raiz.after(40, self._bombear_fila)
        except tk.TclError:  # janela fechada
            self.bombeamento = None

    def _falhar(self, resumo: str, detalhe: str) -> None:
        self.trabalhando = False
        self.status.set(f"{resumo} {detalhe}")
        self._atualizar_botoes()
        messagebox.showerror("Yummi", f"{resumo}\n\n{detalhe}", parent=self.raiz)

    def _atualizar_botoes(self) -> None:
        livre = not self.trabalhando
        tocando = self.reprodutor is not None
        # Pergunta pelo item, não pela seleção: as linhas de dica ("biblioteca
        # vazia") também ficam selecionadas quando clicadas.
        tem_clipe = self._clipe_selecionado() is not None
        tem_arquivo = self._arquivo_selecionado() is not None

        self.botao_falar.definir_estado(livre)
        self.botao_salvar.definir_estado(livre)
        self.botao_tocar.definir_estado(livre and tem_clipe)
        self.botao_importar.definir_estado(livre)
        self.botao_renomear.definir_estado(tem_clipe)
        self.botao_remover.definir_estado(tem_clipe)

        self.botao_tocar_arquivo.definir_estado(livre and tem_arquivo)
        self.botao_abrir_arquivo.definir_estado(livre)
        self.botao_guardar_arquivo.definir_estado(livre and tem_arquivo)

        self.botao_ponte.definir_texto("DESLIGAR A PONTE" if self.ponte else "LIGAR A PONTE")
        self.botao_ponte.definir_estado(True)

        self.botao_pausar.definir_estado(tocando)
        self.botao_pausar.definir_texto(
            "RETOMAR" if tocando and self.reprodutor.pausado else "PAUSAR"
        )
        self.botao_parar.definir_estado(tocando)

    def fechar(self) -> None:
        self.parar()
        if self.ponte is not None:
            self.ponte.parar()
            self.ponte = None
        self.atalhos.parar()
        self.config["geometria"] = self.raiz.winfo_geometry()
        self.config.salvar()

        # Sem cancelar, o bombeamento ainda dispara uma vez na janela morta.
        if self.bombeamento is not None:
            try:
                self.raiz.after_cancel(self.bombeamento)
            except tk.TclError:
                pass
            self.bombeamento = None

        self.raiz.destroy()
