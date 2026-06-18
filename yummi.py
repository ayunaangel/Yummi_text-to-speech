import os
import math
import ctypes
import tempfile
import threading
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from gtts import gTTS
import numpy as np
import sounddevice as sd
from scipy.io import wavfile


def listar_dispositivos_saida():
    dispositivos = sd.query_devices()
    hostapis = sd.query_hostapis()
    return [
        (i, d["name"], hostapis[d["hostapi"]]["name"])
        for i, d in enumerate(dispositivos)
        if d["max_output_channels"] > 0
    ]


def listar_dispositivos_entrada():
    dispositivos = sd.query_devices()
    hostapis = sd.query_hostapis()
    return [
        (i, d["name"], hostapis[d["hostapi"]]["name"])
        for i, d in enumerate(dispositivos)
        if d["max_input_channels"] > 0
    ]


def recomendar_dispositivo(saidas):
    preferencia_hostapis = ("Windows WASAPI", "Windows DirectSound", "MME")
    for hostapi_preferida in preferencia_hostapis:
        for idx, _, hostapi in saidas:
            if hostapi == hostapi_preferida:
                return idx
    return saidas[0][0] if saidas else None


def recomendar_dispositivo_entrada(entradas):
    preferencia_hostapis = ("Windows WASAPI", "Windows DirectSound", "MME")
    for hostapi_preferida in preferencia_hostapis:
        for idx, nome, hostapi in entradas:
            if hostapi == hostapi_preferida and "virtual" in nome.lower():
                return idx

    for hostapi_preferida in preferencia_hostapis:
        for idx, _, hostapi in entradas:
            if hostapi == hostapi_preferida:
                return idx
    return entradas[0][0] if entradas else None


def verificar_dispositivo(dispositivo):
    try:
        info = sd.query_devices(dispositivo, "output")
        if info["max_output_channels"] <= 0:
            raise ValueError(f"Dispositivo {dispositivo} não é uma saída de áudio válida.")
    except Exception as e:
        raise RuntimeError(f"Erro ao verificar dispositivo {dispositivo}: {e}")


def obter_sample_rate_saida(dispositivo):
    info = sd.query_devices(dispositivo, "output")
    return int(info["default_samplerate"])


def verificar_configuracao_audio(dispositivo, sample_rate):
    try:
        sd.check_output_settings(
            device=dispositivo,
            channels=1,
            samplerate=sample_rate,
            dtype="float32",
        )
    except Exception as e:
        raise RuntimeError(
            "O dispositivo escolhido não aceitou a configuração de áudio. "
            "Tente uma saída WASAPI, DirectSound ou MME. "
            f"Detalhe: {e}"
        )


def preparar_ffmpeg_empacotado():
    if not getattr(sys, "frozen", False):
        return

    base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    pasta_ffmpeg = os.path.join(base, "ffmpeg")
    if os.path.isdir(pasta_ffmpeg):
        os.environ["PATH"] = pasta_ffmpeg + os.pathsep + os.environ.get("PATH", "")


def gerar_segmento_gtts(texto, idioma="pt"):
    caminho_mp3 = None

    try:
        tts = gTTS(text=texto, lang=idioma)

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as arquivo_tmp:
            tts.write_to_fp(arquivo_tmp)
            caminho_mp3 = arquivo_tmp.name

        import pydub

        preparar_ffmpeg_empacotado()
        return pydub.AudioSegment.from_mp3(caminho_mp3).set_channels(1)
    finally:
        if caminho_mp3 and os.path.exists(caminho_mp3):
            os.remove(caminho_mp3)


def ajustar_velocidade_segmento(audio, velocidade):
    velocidade = max(0.5, min(float(velocidade), 2.0))
    if abs(velocidade - 1.0) < 0.01:
        return audio

    novo_frame_rate = int(audio.frame_rate * velocidade)
    return audio._spawn(audio.raw_data, overrides={"frame_rate": novo_frame_rate}).set_frame_rate(
        audio.frame_rate
    )


def aplicar_volume_segmento(audio, volume):
    volume = max(0, min(int(volume), 200))
    if volume == 100:
        return audio
    if volume == 0:
        return audio - 120

    ganho_db = 20 * math.log10(volume / 100)
    return audio + ganho_db


def preparar_segmento_audio(
    audio,
    sample_rate_destino=None,
    volume=100,
    velocidade=1.0,
):
    audio = ajustar_velocidade_segmento(audio, velocidade)
    audio = aplicar_volume_segmento(audio, volume)
    if sample_rate_destino:
        audio = audio.set_frame_rate(sample_rate_destino)
    return audio.set_channels(1)


def converter_segmento_para_array(audio):
    caminho_wav = None

    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as arquivo_wav_tmp:
            caminho_wav = arquivo_wav_tmp.name

        audio.export(caminho_wav, format="wav")
        sample_rate, data = wavfile.read(caminho_wav)

        if len(data.shape) > 1:
            data = data[:, 0]

        if np.issubdtype(data.dtype, np.integer):
            limite = max(abs(np.iinfo(data.dtype).min), np.iinfo(data.dtype).max)
            data = data.astype(np.float32) / limite
        else:
            data = data.astype(np.float32)

        return data, sample_rate
    finally:
        if caminho_wav and os.path.exists(caminho_wav):
            os.remove(caminho_wav)


def gerar_audio_gtts(texto, idioma="pt", sample_rate_destino=None, velocidade=1.0):
    audio = gerar_segmento_gtts(texto, idioma=idioma)
    audio = preparar_segmento_audio(
        audio,
        sample_rate_destino=sample_rate_destino,
        volume=100,
        velocidade=velocidade,
    )
    return converter_segmento_para_array(audio)


def exportar_audio_gtts(texto, caminho, idioma="pt", volume=100, velocidade=1.0):
    extensao = os.path.splitext(caminho)[1].lower()
    formato = "mp3" if extensao == ".mp3" else "wav"

    audio = gerar_segmento_gtts(texto, idioma=idioma)
    audio = preparar_segmento_audio(audio, volume=volume, velocidade=velocidade)
    audio.export(caminho, format=formato)


class ReproductorAudio:
    def __init__(self, audio_data, sample_rate, dispositivo, volume=100):
        self.audio_data = audio_data
        self.sample_rate = sample_rate
        self.dispositivo = dispositivo
        self.volume = max(0.0, min(float(volume) / 100, 2.0))
        self.posicao = 0
        self.pausado = False
        self.parou = False
        self.stream = None
        self.lock = threading.Lock()
        self.finalizado = threading.Event()
        self.status_callback = None

    def iniciar_reproducao(self):
        self.finalizado.clear()
        self.parou = False
        self.stream = sd.OutputStream(
            device=self.dispositivo,
            channels=1,
            samplerate=self.sample_rate,
            dtype="float32",
            callback=self._callback,
            finished_callback=self.finalizado.set,
        )
        self.stream.start()

    def _callback(self, outdata, frames, tempo, status):
        if status:
            self.status_callback = str(status)

        outdata.fill(0)

        with self.lock:
            if self.parou:
                raise sd.CallbackStop

            if self.pausado:
                return

            fim_chunk = min(self.posicao + frames, len(self.audio_data))
            chunk = np.clip(
                self.audio_data[self.posicao:fim_chunk] * self.volume,
                -1.0,
                1.0,
            )
            outdata[: len(chunk), 0] = chunk
            self.posicao = fim_chunk

            if self.posicao >= len(self.audio_data):
                raise sd.CallbackStop

    def definir_volume(self, volume):
        with self.lock:
            self.volume = max(0.0, min(float(volume) / 100, 2.0))

    def pausar(self):
        with self.lock:
            self.pausado = True

    def retomar(self):
        with self.lock:
            pode_retomar = self.posicao < len(self.audio_data)
            if pode_retomar:
                self.pausado = False
            return pode_retomar

    def reiniciar(self):
        with self.lock:
            self.posicao = 0
            self.pausado = False

    def parar(self):
        with self.lock:
            self.parou = True

        if self.stream:
            try:
                self.stream.stop()
            finally:
                self.fechar_stream()
        self.finalizado.set()

    def fechar_stream(self):
        if self.stream:
            self.stream.close()
            self.stream = None

    def obter_progresso(self):
        with self.lock:
            if len(self.audio_data) == 0:
                return 0.0, 0.0, 0.0

            segundos_atual = self.posicao / self.sample_rate
            segundos_total = len(self.audio_data) / self.sample_rate
            percentual = min(self.posicao / len(self.audio_data), 1.0) * 100
            return percentual, segundos_atual, segundos_total


class InterfaceYummi:
    def __init__(self, root):
        self.root = root
        self.root.title("Yummi")
        self.root.geometry("860x720")
        self.root.minsize(760, 640)
        self.root.overrideredirect(True)
        self.root.protocol("WM_DELETE_WINDOW", self.fechar)

        self.dispositivos_entrada = []
        self.dispositivos_saida = []
        self.reprodutor = None
        self.audio_atual = None
        self.sample_rate_atual = None
        self.dispositivo_atual = None
        self.gerando_audio = False
        self.exportando_audio = False
        self.volume_var = tk.IntVar(value=100)
        self.velocidade_var = tk.DoubleVar(value=1.0)

        self.cor_fundo = "#050505"
        self.cor_painel = "#111111"
        self.cor_painel_claro = "#181818"
        self.cor_texto = "#f7f6ec"
        self.cor_suave = "#9a9a9a"
        self.cor_borda = "#f7f6ec"
        self.cor_borda_janela = "#555552"
        self.cor_borda_janela_ativa = "#8a8a84"
        self.cor_destaque = "#f7f6ec"
        self.cor_desativado = "#515151"
        self.largura_minima = 760
        self.altura_minima = 640
        self.janela_maximizada = False
        self.geometria_normal = None
        self.arraste_inicio = None
        self.redimensionamento_inicio = None

        self.definir_icone_janela()
        self.criar_estilos()
        self.criar_interface()
        self.carregar_dispositivos()
        self.atualizar_botoes()
        self.root.bind("<Map>", self.reaplicar_moldura_customizada)

    def definir_icone_janela(self):
        self.icone_janela = tk.PhotoImage(width=32, height=32)

        def pintar(x1, y1, x2, y2, cor):
            self.icone_janela.put(cor, to=(x1, y1, x2, y2))

        pintar(0, 0, 32, 32, "#050505")
        pintar(4, 4, 28, 28, "#2d2d2d")
        pintar(6, 6, 26, 26, "#050505")
        pintar(6, 6, 26, 10, "#f7f6ec")
        pintar(8, 8, 10, 10, "#050505")
        pintar(12, 8, 14, 10, "#050505")
        pintar(16, 8, 18, 10, "#050505")

        # Letra Y em pixel art, para substituir o ícone padrão do Tkinter.
        for x, y in (
            (10, 13),
            (12, 13),
            (20, 13),
            (22, 13),
            (12, 15),
            (14, 15),
            (18, 15),
            (20, 15),
            (14, 17),
            (16, 17),
            (18, 17),
            (16, 19),
            (16, 21),
            (16, 23),
        ):
            pintar(x, y, x + 2, y + 2, "#f7f6ec")

        self.root.iconphoto(True, self.icone_janela)

    def criar_estilos(self):
        self.root.configure(bg=self.cor_fundo)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=self.cor_fundo)
        style.configure("Panel.TFrame", background=self.cor_painel)
        style.configure(
            "TLabel",
            background=self.cor_fundo,
            foreground=self.cor_texto,
            font=("Consolas", 10),
        )
        style.configure(
            "Title.TLabel",
            background=self.cor_fundo,
            foreground=self.cor_texto,
            font=("Consolas", 22, "bold"),
        )
        style.configure(
            "Hint.TLabel",
            background=self.cor_fundo,
            foreground=self.cor_suave,
            font=("Consolas", 9),
        )
        style.configure(
            "Status.TLabel",
            background=self.cor_fundo,
            foreground=self.cor_suave,
            font=("Consolas", 9),
        )
        style.configure(
            "TButton",
            font=("Consolas", 10),
            padding=(14, 8),
            borderwidth=0,
        )
        style.configure(
            "Accent.TButton",
            background=self.cor_destaque,
            foreground=self.cor_fundo,
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#deded4"), ("disabled", self.cor_desativado)],
            foreground=[("disabled", "#222222")],
        )
        style.configure(
            "Yummi.TCombobox",
            fieldbackground=self.cor_painel,
            background=self.cor_painel_claro,
            foreground=self.cor_texto,
            arrowcolor=self.cor_texto,
            bordercolor=self.cor_borda,
            darkcolor=self.cor_painel,
            lightcolor=self.cor_borda,
            selectbackground="#2f2f2f",
            selectforeground=self.cor_texto,
            padding=(10, 7),
        )
        style.map(
            "Yummi.TCombobox",
            fieldbackground=[("readonly", self.cor_painel), ("disabled", "#0b0b0b")],
            foreground=[("readonly", self.cor_texto), ("disabled", self.cor_desativado)],
            selectbackground=[("readonly", "#2f2f2f")],
            selectforeground=[("readonly", self.cor_texto)],
        )
        style.configure(
            "Horizontal.TProgressbar",
            background=self.cor_destaque,
            troughcolor="#2a2a2a",
            bordercolor="#2a2a2a",
            lightcolor=self.cor_destaque,
            darkcolor=self.cor_destaque,
        )

    def criar_interface(self):
        self.moldura_janela = tk.Frame(
            self.root,
            bg=self.cor_borda_janela,
            padx=2,
            pady=2,
        )
        self.moldura_janela.pack(fill=tk.BOTH, expand=True)

        self.corpo_janela = tk.Frame(self.moldura_janela, bg=self.cor_fundo)
        self.corpo_janela.pack(fill=tk.BOTH, expand=True)
        self.criar_barra_janela(self.corpo_janela)

        container = tk.Frame(self.corpo_janela, bg=self.cor_fundo, padx=26, pady=20)
        container.pack(fill=tk.BOTH, expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(2, weight=1)

        self.canvas_cabecalho = tk.Canvas(
            container,
            height=150,
            bg=self.cor_fundo,
            highlightthickness=0,
        )
        self.canvas_cabecalho.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        self.canvas_cabecalho.bind("<Configure>", self.desenhar_cabecalho)

        selecao = tk.Frame(
            container,
            bg=self.cor_painel,
            highlightbackground="#3d3d3d",
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        selecao.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        selecao.columnconfigure(0, weight=1)
        selecao.columnconfigure(1, weight=1)

        self.criar_rotulo(selecao, "ENTRADA DE AUDIO").grid(
            row=0,
            column=0,
            sticky="w",
        )
        self.combo_entradas = ttk.Combobox(
            selecao,
            state="readonly",
            style="Yummi.TCombobox",
        )
        self.combo_entradas.grid(row=1, column=0, sticky="ew", pady=(7, 0), padx=(0, 10))

        self.criar_rotulo(selecao, "SAIDA PARA OUVIR").grid(
            row=0,
            column=1,
            sticky="w",
        )
        self.combo_saidas = ttk.Combobox(
            selecao,
            state="readonly",
            style="Yummi.TCombobox",
        )
        self.combo_saidas.grid(row=1, column=1, sticky="ew", pady=(7, 0), padx=(0, 10))

        self.botao_atualizar = self.criar_botao(
            selecao,
            "ATUALIZAR",
            self.carregar_dispositivos,
            destaque=False,
        )
        self.botao_atualizar.grid(row=1, column=2, sticky="e", pady=(7, 0))

        editor = tk.Frame(container, bg=self.cor_fundo)
        editor.grid(row=2, column=0, sticky="nsew")
        editor.columnconfigure(0, weight=1)
        editor.rowconfigure(1, weight=1)

        linha_editor = tk.Frame(editor, bg=self.cor_fundo)
        linha_editor.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        linha_editor.columnconfigure(0, weight=1)
        self.criar_rotulo(linha_editor, "TEXTO").grid(row=0, column=0, sticky="w")
        tk.Label(
            linha_editor,
            text="YUMMI .EXE",
            bg=self.cor_fundo,
            fg=self.cor_suave,
            font=("Consolas", 9),
        ).grid(row=0, column=1, sticky="e")

        caixa_moldura = tk.Frame(
            editor,
            bg=self.cor_fundo,
            highlightbackground=self.cor_borda,
            highlightthickness=2,
            padx=2,
            pady=2,
        )
        caixa_moldura.grid(row=1, column=0, sticky="nsew")
        caixa_moldura.columnconfigure(0, weight=1)
        caixa_moldura.rowconfigure(0, weight=1)

        self.caixa_texto = scrolledtext.ScrolledText(
            caixa_moldura,
            wrap=tk.WORD,
            height=10,
            font=("Consolas", 11),
            bd=0,
            padx=16,
            pady=14,
            background="#060606",
            foreground=self.cor_texto,
            insertbackground=self.cor_texto,
            selectbackground="#f7f6ec",
            selectforeground="#060606",
            relief=tk.FLAT,
        )
        self.caixa_texto.grid(row=0, column=0, sticky="nsew")
        self.caixa_texto.vbar.configure(
            bg=self.cor_painel,
            troughcolor=self.cor_fundo,
            activebackground=self.cor_texto,
            relief=tk.FLAT,
            borderwidth=0,
        )
        self.caixa_texto.insert(
            "1.0",
            "Olá! Escreva aqui o texto que você quer transformar em fala.",
        )

        self.criar_painel_ajustes(container).grid(row=3, column=0, sticky="ew", pady=(14, 0))

        painel_controle = tk.Frame(container, bg=self.cor_fundo)
        painel_controle.grid(row=4, column=0, sticky="ew", pady=(16, 0))
        painel_controle.columnconfigure(0, weight=1)

        self.progresso = ttk.Progressbar(
            painel_controle,
            mode="determinate",
            maximum=100,
            style="Horizontal.TProgressbar",
        )
        self.progresso.grid(row=0, column=0, sticky="ew", pady=(0, 12))

        rodape = tk.Frame(painel_controle, bg=self.cor_fundo)
        rodape.grid(row=1, column=0, sticky="ew")
        rodape.columnconfigure(0, weight=1)

        self.status = tk.StringVar(value="Pronto.")
        self.rotulo_status = tk.Label(
            rodape,
            textvariable=self.status,
            bg=self.cor_fundo,
            fg=self.cor_suave,
            font=("Consolas", 9),
        )
        self.rotulo_status.grid(row=0, column=0, sticky="w")
        self.rotulo_status.configure(wraplength=280, justify=tk.LEFT)

        botoes = tk.Frame(rodape, bg=self.cor_fundo)
        botoes.grid(row=0, column=1, sticky="e")

        self.botao_reproduzir = self.criar_botao(
            botoes,
            "REPRODUZIR",
            self.reproduzir,
            destaque=True,
        )
        self.botao_pausar = self.criar_botao(botoes, "PAUSAR", self.pausar)
        self.botao_retomar = self.criar_botao(botoes, "RETOMAR", self.retomar)
        self.botao_reiniciar = self.criar_botao(
            botoes,
            "REINICIAR",
            self.reiniciar,
        )
        self.botao_parar = self.criar_botao(botoes, "PARAR", self.parar)

        self.botao_reproduzir.grid(row=0, column=0, padx=(0, 8))
        self.botao_pausar.grid(row=0, column=1, padx=(0, 8))
        self.botao_retomar.grid(row=0, column=2, padx=(0, 8))
        self.botao_reiniciar.grid(row=0, column=3, padx=(0, 8))
        self.botao_parar.grid(row=0, column=4)

        self.alca_redimensionar = tk.Label(
            self.corpo_janela,
            text="//",
            bg=self.cor_fundo,
            fg=self.cor_borda_janela_ativa,
            font=("Consolas", 12, "bold"),
            cursor="sizing",
        )
        self.alca_redimensionar.place(relx=1.0, rely=1.0, anchor="se", x=-4, y=-2)
        self.alca_redimensionar.bind("<ButtonPress-1>", self.iniciar_redimensionamento)
        self.alca_redimensionar.bind("<B1-Motion>", self.redimensionar_janela)
        self.alca_redimensionar.bind("<ButtonRelease-1>", self.finalizar_interacao_janela)

    def criar_painel_ajustes(self, parent):
        painel = tk.Frame(
            parent,
            bg=self.cor_painel,
            highlightbackground="#3d3d3d",
            highlightthickness=1,
            padx=16,
            pady=12,
        )
        painel.columnconfigure(0, weight=1)
        painel.columnconfigure(1, weight=1)

        volume_linha = tk.Frame(painel, bg=self.cor_painel)
        volume_linha.grid(row=0, column=0, sticky="ew", padx=(0, 18))
        volume_linha.columnconfigure(0, weight=1)
        self.criar_rotulo(volume_linha, "VOLUME").grid(row=0, column=0, sticky="w")
        self.rotulo_volume = tk.Label(
            volume_linha,
            text="100%",
            bg=self.cor_painel,
            fg=self.cor_suave,
            font=("Consolas", 9),
        )
        self.rotulo_volume.grid(row=0, column=1, sticky="e")
        self.slider_volume = self.criar_slider(
            painel,
            from_=0,
            to=150,
            variable=self.volume_var,
            command=self.atualizar_volume,
            resolution=1,
        )
        self.slider_volume.grid(row=1, column=0, sticky="ew", padx=(0, 18), pady=(7, 0))

        velocidade_linha = tk.Frame(painel, bg=self.cor_painel)
        velocidade_linha.grid(row=0, column=1, sticky="ew", padx=(0, 18))
        velocidade_linha.columnconfigure(0, weight=1)
        self.criar_rotulo(velocidade_linha, "VELOCIDADE").grid(row=0, column=0, sticky="w")
        self.rotulo_velocidade = tk.Label(
            velocidade_linha,
            text="1.00x",
            bg=self.cor_painel,
            fg=self.cor_suave,
            font=("Consolas", 9),
        )
        self.rotulo_velocidade.grid(row=0, column=1, sticky="e")
        self.slider_velocidade = self.criar_slider(
            painel,
            from_=0.6,
            to=1.6,
            variable=self.velocidade_var,
            command=self.atualizar_velocidade,
            resolution=0.05,
        )
        self.slider_velocidade.grid(row=1, column=1, sticky="ew", padx=(0, 18), pady=(7, 0))

        self.botao_exportar = self.criar_botao(
            painel,
            "EXPORTAR",
            self.exportar_audio,
            destaque=False,
        )
        self.botao_exportar.grid(row=0, column=2, rowspan=2, sticky="ns", pady=(1, 0))
        return painel

    def criar_slider(self, parent, from_, to, variable, command, resolution):
        return tk.Scale(
            parent,
            from_=from_,
            to=to,
            orient=tk.HORIZONTAL,
            variable=variable,
            command=command,
            resolution=resolution,
            showvalue=False,
            bg=self.cor_painel,
            fg=self.cor_texto,
            activebackground=self.cor_texto,
            troughcolor="#2d2d2d",
            highlightthickness=0,
            bd=0,
            sliderrelief=tk.FLAT,
            length=220,
        )

    def atualizar_volume(self, valor=None):
        volume = int(float(valor if valor is not None else self.volume_var.get()))
        self.rotulo_volume.configure(text=f"{volume}%")
        if self.reprodutor:
            self.reprodutor.definir_volume(volume)

    def atualizar_velocidade(self, valor=None):
        velocidade = float(valor if valor is not None else self.velocidade_var.get())
        self.rotulo_velocidade.configure(text=f"{velocidade:.2f}x")

    def criar_barra_janela(self, parent):
        self.barra_janela = tk.Frame(
            parent,
            bg="#090909",
            height=34,
            highlightbackground="#2b2b2b",
            highlightthickness=1,
        )
        self.barra_janela.pack(fill=tk.X)
        self.barra_janela.pack_propagate(False)
        self.barra_janela.columnconfigure(1, weight=1)

        icone = tk.Canvas(
            self.barra_janela,
            width=22,
            height=22,
            bg="#090909",
            highlightthickness=0,
        )
        icone.grid(row=0, column=0, padx=(10, 8), pady=5)
        icone.create_rectangle(2, 2, 20, 20, outline=self.cor_borda_janela_ativa)
        icone.create_rectangle(4, 4, 18, 7, fill=self.cor_texto, outline="")
        icone.create_text(
            11,
            14,
            text="Y",
            fill=self.cor_texto,
            font=("Consolas", 9, "bold"),
        )

        titulo = tk.Label(
            self.barra_janela,
            text="YUMMI .EXE",
            bg="#090909",
            fg=self.cor_texto,
            font=("Consolas", 9, "bold"),
        )
        titulo.grid(row=0, column=1, sticky="w")

        botoes = tk.Frame(self.barra_janela, bg="#090909")
        botoes.grid(row=0, column=2, sticky="e", padx=(0, 6))

        self.botao_minimizar_janela = self.criar_botao_janela(
            botoes,
            "_",
            self.minimizar_janela,
        )
        self.botao_maximizar_janela = self.criar_botao_janela(
            botoes,
            "[]",
            self.alternar_maximizar,
        )
        self.botao_fechar_janela = self.criar_botao_janela(
            botoes,
            "X",
            self.fechar,
            fechar=True,
        )

        self.botao_minimizar_janela.grid(row=0, column=0, padx=(0, 4))
        self.botao_maximizar_janela.grid(row=0, column=1, padx=(0, 4))
        self.botao_fechar_janela.grid(row=0, column=2)

        for widget in (self.barra_janela, icone, titulo):
            widget.bind("<ButtonPress-1>", self.iniciar_arraste)
            widget.bind("<B1-Motion>", self.arrastar_janela)
            widget.bind("<ButtonRelease-1>", self.finalizar_interacao_janela)
            widget.bind("<Double-Button-1>", self.alternar_maximizar)

    def criar_botao_janela(self, parent, texto, comando, fechar=False):
        botao = tk.Button(
            parent,
            text=texto,
            command=comando,
            width=4,
            height=1,
            bg="#111111",
            fg=self.cor_texto,
            activebackground="#f7f6ec" if not fechar else "#f7f6ec",
            activeforeground="#050505",
            font=("Consolas", 8, "bold"),
            bd=0,
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=self.cor_borda_janela,
            highlightcolor=self.cor_borda_janela_ativa,
            cursor="hand2",
        )
        botao.bind("<Enter>", lambda event: self.destacar_botao_janela(botao, fechar))
        botao.bind("<Leave>", lambda event: self.normalizar_botao_janela(botao))
        return botao

    def destacar_botao_janela(self, botao, fechar=False):
        botao.configure(
            bg="#f7f6ec" if not fechar else "#d8d7ce",
            fg="#050505",
            highlightbackground="#f7f6ec",
        )

    def normalizar_botao_janela(self, botao):
        botao.configure(
            bg="#111111",
            fg=self.cor_texto,
            highlightbackground=self.cor_borda_janela,
        )

    def iniciar_arraste(self, event):
        if self.janela_maximizada:
            return
        self.arraste_inicio = (
            event.x_root,
            event.y_root,
            self.root.winfo_x(),
            self.root.winfo_y(),
        )
        self.moldura_janela.configure(bg=self.cor_borda_janela_ativa)

    def arrastar_janela(self, event):
        if not self.arraste_inicio:
            return
        x_mouse, y_mouse, x_janela, y_janela = self.arraste_inicio
        novo_x = x_janela + event.x_root - x_mouse
        novo_y = y_janela + event.y_root - y_mouse
        self.root.geometry(f"+{novo_x}+{novo_y}")

    def iniciar_redimensionamento(self, event):
        if self.janela_maximizada:
            return
        self.redimensionamento_inicio = (
            event.x_root,
            event.y_root,
            self.root.winfo_width(),
            self.root.winfo_height(),
        )
        self.moldura_janela.configure(bg=self.cor_borda_janela_ativa)

    def redimensionar_janela(self, event):
        if not self.redimensionamento_inicio:
            return
        x_mouse, y_mouse, largura, altura = self.redimensionamento_inicio
        nova_largura = max(self.largura_minima, largura + event.x_root - x_mouse)
        nova_altura = max(self.altura_minima, altura + event.y_root - y_mouse)
        self.root.geometry(f"{nova_largura}x{nova_altura}")

    def finalizar_interacao_janela(self, event=None):
        self.arraste_inicio = None
        self.redimensionamento_inicio = None
        if not self.janela_maximizada:
            self.moldura_janela.configure(bg=self.cor_borda_janela)

    def minimizar_janela(self):
        self.root.overrideredirect(False)
        self.root.iconify()

    def reaplicar_moldura_customizada(self, event=None):
        if self.root.state() == "normal":
            self.root.after(10, lambda: self.root.overrideredirect(True))

    def alternar_maximizar(self, event=None):
        if self.janela_maximizada:
            if self.geometria_normal:
                self.root.geometry(self.geometria_normal)
            self.janela_maximizada = False
            self.botao_maximizar_janela.configure(text="[]")
            self.moldura_janela.configure(bg=self.cor_borda_janela)
            self.alca_redimensionar.place(relx=1.0, rely=1.0, anchor="se", x=-4, y=-2)
            return

        self.geometria_normal = self.root.geometry()
        x, y, largura, altura = self.obter_area_trabalho()
        self.root.geometry(f"{largura}x{altura}+{x}+{y}")
        self.janela_maximizada = True
        self.botao_maximizar_janela.configure(text="<>")
        self.moldura_janela.configure(bg=self.cor_borda_janela_ativa)
        self.alca_redimensionar.place_forget()

    def obter_area_trabalho(self):
        try:
            class RECT(ctypes.Structure):
                _fields_ = [
                    ("left", ctypes.c_long),
                    ("top", ctypes.c_long),
                    ("right", ctypes.c_long),
                    ("bottom", ctypes.c_long),
                ]

            rect = RECT()
            ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
        except Exception:
            return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def criar_rotulo(self, parent, texto):
        return tk.Label(
            parent,
            text=texto,
            bg=parent["bg"],
            fg=self.cor_texto,
            font=("Consolas", 9, "bold"),
        )

    def criar_botao(self, parent, texto, comando, destaque=False):
        fundo = self.cor_texto if destaque else self.cor_painel
        texto_cor = self.cor_fundo if destaque else self.cor_texto
        borda = self.cor_texto if destaque else "#555555"
        return tk.Button(
            parent,
            text=texto,
            command=comando,
            bg=fundo,
            fg=texto_cor,
            activebackground="#d9d8cf" if destaque else "#242424",
            activeforeground=self.cor_fundo if destaque else self.cor_texto,
            disabledforeground=self.cor_desativado,
            font=("Consolas", 9, "bold"),
            bd=0,
            padx=14,
            pady=9,
            relief=tk.FLAT,
            highlightbackground=borda,
            highlightcolor=borda,
            highlightthickness=1,
            cursor="hand2",
        )

    def desenhar_cabecalho(self, event=None):
        canvas = self.canvas_cabecalho
        canvas.delete("all")
        largura = canvas.winfo_width()
        altura = canvas.winfo_height()

        self.desenhar_barras_cinza(canvas, largura, altura)
        self.desenhar_janela_retro(canvas, largura, altura)
        self.desenhar_pontos(canvas, largura, altura)

        canvas.create_text(
            0,
            18,
            text="YUMMI",
            fill=self.cor_texto,
            anchor="nw",
            font=("Consolas", 30, "bold"),
        )
        canvas.create_text(
            3,
            60,
            text="TEXT TO SPEECH / AUDIO ROUTER",
            fill=self.cor_suave,
            anchor="nw",
            font=("Consolas", 10),
        )
        canvas.create_line(0, altura - 1, largura, altura - 1, fill="#333333")

    def desenhar_barras_cinza(self, canvas, largura, altura):
        inicio_x = max(240, largura - 430)
        tons = (
            "#f7f6ec",
            "#d6d6d1",
            "#b9b9b7",
            "#9d9d9a",
            "#838381",
            "#696967",
            "#4d4d4d",
            "#303030",
        )
        for i, tom in enumerate(tons):
            x1 = inicio_x + i * 38
            x2 = x1 + 86
            y1 = 28
            y2 = altura - 18
            self.retangulo_arredondado(canvas, x1, y1, x2, y2, 32, fill=tom, outline="")

    def desenhar_janela_retro(self, canvas, largura, altura):
        x1 = min(largura - 330, max(260, largura * 0.43))
        y1 = 24
        x2 = x1 + 260
        y2 = y1 + 94
        canvas.create_rectangle(x1, y1, x2, y2, outline=self.cor_texto, width=2)
        canvas.create_rectangle(x1, y1, x2, y1 + 18, outline=self.cor_texto, width=2)
        canvas.create_text(
            x1 + 10,
            y1 + 9,
            text="PROJECT .EXE",
            fill=self.cor_texto,
            anchor="w",
            font=("Consolas", 8, "bold"),
        )
        for i, simbolo in enumerate(("_", "□", "X")):
            cx = x2 - 45 + i * 16
            canvas.create_rectangle(cx, y1 + 3, cx + 12, y1 + 15, outline=self.cor_texto)
            canvas.create_text(
                cx + 6,
                y1 + 9,
                text=simbolo,
                fill=self.cor_texto,
                font=("Consolas", 7, "bold"),
            )

    def desenhar_pontos(self, canvas, largura, altura):
        for i in range(0, largura, 8):
            onda = math.sin(i / 38) * 16
            base_y = altura - 50 + onda
            densidade = 2 + int((math.sin(i / 25) + 1) * 3)
            for j in range(densidade):
                y = base_y + j * 5 + math.sin((i + j * 11) / 17) * 8
                if 0 <= y <= altura:
                    canvas.create_rectangle(i, y, i + 2, y + 2, fill=self.cor_texto, outline="")

    def retangulo_arredondado(self, canvas, x1, y1, x2, y2, raio, **kwargs):
        pontos = (
            x1 + raio,
            y1,
            x2 - raio,
            y1,
            x2,
            y1,
            x2,
            y1 + raio,
            x2,
            y2 - raio,
            x2,
            y2,
            x2 - raio,
            y2,
            x1 + raio,
            y2,
            x1,
            y2,
            x1,
            y2 - raio,
            x1,
            y1 + raio,
            x1,
            y1,
        )
        return canvas.create_polygon(pontos, smooth=True, splinesteps=18, **kwargs)

    def carregar_dispositivos(self):
        try:
            self.dispositivos_entrada = listar_dispositivos_entrada()
            self.dispositivos_saida = listar_dispositivos_saida()

            self.preencher_entradas()
            self.preencher_saidas()
            self.status.set("Dispositivos carregados.")
        except Exception as e:
            self.combo_entradas["values"] = []
            self.combo_saidas["values"] = ["Não ouvir"]
            self.combo_saidas.current(0)
            self.status.set("Não foi possível carregar os dispositivos.")
            messagebox.showerror("Erro ao carregar dispositivos", str(e))

    def preencher_entradas(self):
        if not self.dispositivos_entrada:
            self.combo_entradas["values"] = ["Nenhuma entrada encontrada"]
            self.combo_entradas.current(0)
            self.combo_entradas.configure(state=tk.DISABLED)
            return

        recomendado = recomendar_dispositivo_entrada(self.dispositivos_entrada)
        valores = []
        indice_recomendado = 0

        for posicao, (idx, nome, hostapi) in enumerate(self.dispositivos_entrada):
            detalhe = " recomendado" if idx == recomendado else ""
            valores.append(f"{idx} - {nome} ({hostapi}){detalhe}")
            if idx == recomendado:
                indice_recomendado = posicao

        self.combo_entradas.configure(state="readonly")
        self.combo_entradas["values"] = valores
        self.combo_entradas.current(indice_recomendado)

    def preencher_saidas(self):
        valores = ["Não ouvir"]
        recomendado = recomendar_dispositivo(self.dispositivos_saida)
        indice_recomendado = 0

        for posicao, (idx, nome, hostapi) in enumerate(self.dispositivos_saida, start=1):
            detalhe = " recomendado" if idx == recomendado else ""
            aviso = " evite se falhar" if hostapi == "Windows WDM-KS" else ""
            valores.append(f"{idx} - {nome} ({hostapi}){detalhe}{aviso}")
            if idx == recomendado:
                indice_recomendado = posicao

        self.combo_saidas["values"] = valores
        self.combo_saidas.current(indice_recomendado)

    def obter_texto(self):
        return self.caixa_texto.get("1.0", tk.END).strip()

    def obter_dispositivo_saida_selecionado(self):
        indice = self.combo_saidas.current()
        if indice <= 0:
            return None

        indice_dispositivo = indice - 1
        if indice_dispositivo >= len(self.dispositivos_saida):
            return None
        return self.dispositivos_saida[indice_dispositivo][0]

    def reproduzir(self):
        texto = self.obter_texto()
        dispositivo = self.obter_dispositivo_saida_selecionado()
        volume = self.volume_var.get()
        velocidade = self.velocidade_var.get()

        if not texto:
            messagebox.showinfo("Texto vazio", "Digite um texto antes de reproduzir.")
            return

        if dispositivo is None:
            self.parar()
            self.status.set("Saída desativada. Nada será reproduzido.")
            return

        if self.gerando_audio:
            return

        self.parar()
        self.gerando_audio = True
        self.progresso["value"] = 0
        self.status.set("Gerando áudio...")
        self.atualizar_botoes()

        thread = threading.Thread(
            target=self.preparar_e_reproduzir,
            args=(texto, dispositivo, volume, velocidade),
            daemon=True,
        )
        thread.start()

    def preparar_e_reproduzir(self, texto, dispositivo, volume, velocidade):
        try:
            verificar_dispositivo(dispositivo)
            sample_rate_saida = obter_sample_rate_saida(dispositivo)
            audio_data, sample_rate = gerar_audio_gtts(
                texto,
                sample_rate_destino=sample_rate_saida,
                velocidade=velocidade,
            )
            verificar_configuracao_audio(dispositivo, sample_rate)

            reprodutor = ReproductorAudio(
                audio_data,
                sample_rate,
                dispositivo,
                volume=volume,
            )
            reprodutor.iniciar_reproducao()
        except Exception as e:
            self.executar_na_interface(self.falha_reproducao, e)
            return

        self.executar_na_interface(
            self.reproducao_iniciada,
            reprodutor,
            audio_data,
            sample_rate,
            dispositivo,
        )

    def reproducao_iniciada(self, reprodutor, audio_data, sample_rate, dispositivo):
        self.reprodutor = reprodutor
        self.audio_atual = audio_data
        self.sample_rate_atual = sample_rate
        self.dispositivo_atual = dispositivo
        self.gerando_audio = False
        self.status.set("Reproduzindo.")
        self.atualizar_botoes()
        self.monitorar_reproducao()

    def falha_reproducao(self, erro):
        self.gerando_audio = False
        self.status.set("Erro ao gerar ou reproduzir o áudio.")
        self.atualizar_botoes()
        messagebox.showerror("Erro", str(erro))

    def pausar(self):
        if not self.reprodutor:
            return

        self.reprodutor.pausar()
        self.status.set("Pausado.")
        self.atualizar_botoes()

    def retomar(self):
        if not self.reprodutor:
            return

        if self.reprodutor.retomar():
            self.status.set("Reproduzindo.")
        else:
            self.status.set("Áudio já finalizado.")
        self.atualizar_botoes()

    def reiniciar(self):
        if self.reprodutor and not self.reprodutor.finalizado.is_set():
            self.reprodutor.reiniciar()
            self.status.set("Reprodução reiniciada.")
            self.atualizar_botoes()
            return

        if self.audio_atual is None:
            return

        try:
            self.reprodutor = ReproductorAudio(
                self.audio_atual,
                self.sample_rate_atual,
                self.dispositivo_atual,
                volume=self.volume_var.get(),
            )
            self.reprodutor.iniciar_reproducao()
            self.status.set("Reprodução reiniciada.")
            self.atualizar_botoes()
            self.monitorar_reproducao()
        except Exception as e:
            self.falha_reproducao(e)

    def exportar_audio(self):
        texto = self.obter_texto()
        if not texto:
            messagebox.showinfo("Texto vazio", "Digite um texto antes de exportar.")
            return

        if self.exportando_audio:
            return

        caminho = filedialog.asksaveasfilename(
            parent=self.root,
            title="Exportar áudio",
            defaultextension=".wav",
            initialfile="yummi.wav",
            filetypes=(
                ("Arquivo WAV", "*.wav"),
                ("Arquivo MP3", "*.mp3"),
            ),
        )
        if not caminho:
            return

        if os.path.splitext(caminho)[1].lower() not in (".wav", ".mp3"):
            caminho += ".wav"

        self.exportando_audio = True
        self.status.set("Exportando áudio...")
        self.atualizar_botoes()

        thread = threading.Thread(
            target=self.preparar_e_exportar,
            args=(texto, caminho, self.volume_var.get(), self.velocidade_var.get()),
            daemon=True,
        )
        thread.start()

    def preparar_e_exportar(self, texto, caminho, volume, velocidade):
        try:
            exportar_audio_gtts(
                texto,
                caminho,
                volume=volume,
                velocidade=velocidade,
            )
        except Exception as e:
            self.executar_na_interface(self.falha_exportacao, e)
            return

        self.executar_na_interface(self.exportacao_finalizada, caminho)

    def exportacao_finalizada(self, caminho):
        self.exportando_audio = False
        self.status.set(f"Áudio exportado: {os.path.basename(caminho)}")
        self.atualizar_botoes()
        messagebox.showinfo("Exportação concluída", f"Arquivo salvo em:\n{caminho}")

    def falha_exportacao(self, erro):
        self.exportando_audio = False
        self.status.set("Erro ao exportar o áudio.")
        self.atualizar_botoes()
        messagebox.showerror("Erro ao exportar", str(erro))

    def parar(self):
        if self.reprodutor:
            self.reprodutor.parar()
            self.reprodutor = None
        self.progresso["value"] = 0
        if not self.gerando_audio:
            self.status.set("Parado.")
        self.atualizar_botoes()

    def monitorar_reproducao(self):
        if not self.reprodutor:
            return

        percentual, segundos_atual, segundos_total = self.reprodutor.obter_progresso()
        self.progresso["value"] = percentual

        if self.reprodutor.status_callback:
            self.status.set(f"Reproduzindo com aviso: {self.reprodutor.status_callback}")
        elif not self.reprodutor.pausado:
            self.status.set(
                f"Reproduzindo. {self.formatar_tempo(segundos_atual)} / "
                f"{self.formatar_tempo(segundos_total)}"
            )

        if self.reprodutor.finalizado.is_set():
            self.reprodutor.fechar_stream()
            self.reprodutor = None
            self.progresso["value"] = 100
            self.status.set("Reprodução finalizada.")
            self.atualizar_botoes()
            return

        self.root.after(150, self.monitorar_reproducao)

    def atualizar_botoes(self):
        tem_reprodutor = self.reprodutor is not None
        pausado = bool(tem_reprodutor and self.reprodutor.pausado)
        tem_audio = self.audio_atual is not None
        processando_audio = self.gerando_audio or self.exportando_audio

        self.botao_reproduzir.configure(
            state=tk.DISABLED if processando_audio else tk.NORMAL
        )
        self.botao_atualizar.configure(
            state=tk.DISABLED if processando_audio else tk.NORMAL
        )
        self.botao_exportar.configure(
            state=tk.DISABLED if processando_audio else tk.NORMAL
        )
        self.botao_pausar.configure(
            state=tk.NORMAL if tem_reprodutor and not pausado else tk.DISABLED
        )
        self.botao_retomar.configure(
            state=tk.NORMAL if tem_reprodutor and pausado else tk.DISABLED
        )
        self.botao_reiniciar.configure(
            state=(
                tk.NORMAL
                if (tem_reprodutor or tem_audio) and not processando_audio
                else tk.DISABLED
            )
        )
        self.botao_parar.configure(state=tk.NORMAL if tem_reprodutor else tk.DISABLED)

    def executar_na_interface(self, funcao, *args):
        try:
            self.root.after(0, lambda: funcao(*args))
        except RuntimeError:
            pass

    def fechar(self):
        if self.reprodutor:
            self.reprodutor.parar()
        self.root.destroy()

    @staticmethod
    def formatar_tempo(segundos):
        segundos = int(segundos)
        minutos, segundos = divmod(segundos, 60)
        return f"{minutos:02d}:{segundos:02d}"


def main():
    root = tk.Tk()
    InterfaceYummi(root)
    root.mainloop()


if __name__ == "__main__":
    main()
