"""Reprodução em várias saídas — de um áudio pronto ou ao vivo.

É o coração do modo soundboard: o mesmo áudio sai ao mesmo tempo no cabo
virtual (que os outros programas enxergam como microfone) e no seu fone,
para você ouvir o que está mandando. Cada saída ganha o próprio stream,
reamostrado para a taxa que aquele driver aceita.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Sequence

import numpy as np

from .devices import Dispositivo
from .loader import Audio, reamostrar


class _Voz:
    """Um stream de saída tocando o áudio num único dispositivo."""

    def __init__(self, audio: Audio, dispositivo: Dispositivo):
        self.dispositivo = dispositivo
        self.audio_original = audio
        self.dados = audio.dados
        self.sample_rate = audio.sample_rate
        self.canais = 1
        self.posicao = 0
        self.pausado = False
        self.stream = None
        self.lock = threading.Lock()
        self.finalizado = threading.Event()
        self.aviso: str | None = None

    # -- ciclo de vida -------------------------------------------------
    def iniciar(self) -> None:
        """Abre o stream, tentando as configurações que o driver aceita."""
        import sounddevice as sd

        taxas = dict.fromkeys(
            (self.dispositivo.sample_rate, self.audio_original.sample_rate)
        )
        tentativas = [(canais, taxa) for taxa in taxas for canais in (1, 2)]

        ultimo_erro: Exception | None = None
        for canais, taxa in tentativas:
            try:
                self._preparar(canais, taxa)
                self.stream = sd.OutputStream(
                    device=self.dispositivo.indice,
                    channels=canais,
                    samplerate=taxa,
                    dtype="float32",
                    callback=self._callback,
                    finished_callback=self.finalizado.set,
                )
                self.stream.start()
                return
            except Exception as erro:  # driver recusou: tenta a próxima combinação
                ultimo_erro = erro
                self._descartar_stream()

        self.finalizado.set()
        raise RuntimeError(f"{self.dispositivo.nome}: {ultimo_erro}")

    def _preparar(self, canais: int, taxa: int) -> None:
        self.canais = canais
        self.sample_rate = taxa
        self.dados = reamostrar(self.audio_original.dados, self.audio_original.sample_rate, taxa)
        self.posicao = 0

    def _descartar_stream(self) -> None:
        if self.stream is not None:
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    # -- callback do PortAudio ----------------------------------------
    def _callback(self, outdata, frames, tempo, status):
        import sounddevice as sd

        if status:
            self.aviso = str(status)

        outdata.fill(0)
        with self.lock:
            if self.pausado:
                # Silêncio sem avançar a posição: o stream continua aberto,
                # então retomar não precisa reabrir o dispositivo.
                return

            fim = min(self.posicao + frames, len(self.dados))
            trecho = self.dados[self.posicao : fim]
            self.posicao = fim

        if trecho.size:
            bloco = np.clip(trecho, -1.0, 1.0)
            for canal in range(self.canais):
                outdata[: bloco.size, canal] = bloco

        if self.posicao >= len(self.dados):
            raise sd.CallbackStop

    # -- consulta e parada --------------------------------------------
    @property
    def segundos_tocados(self) -> float:
        with self.lock:
            return self.posicao / self.sample_rate if self.sample_rate else 0.0

    def pausar(self) -> None:
        with self.lock:
            self.pausado = True

    def retomar(self) -> bool:
        """Volta a tocar. Devolve ``False`` se o áudio já tinha acabado."""
        with self.lock:
            if self.posicao >= len(self.dados):
                return False
            self.pausado = False
            return True

    def parar(self) -> None:
        with self.lock:
            self.posicao = len(self.dados)

        if self.stream is not None:
            try:
                self.stream.abort()
            except Exception:
                pass
        self._descartar_stream()
        self.finalizado.set()


class Reprodutor:
    """Toca um :class:`~yummi.audio.loader.Audio` em uma ou mais saídas."""

    def __init__(self, audio: Audio, dispositivos: Sequence[Dispositivo]):
        self.audio = audio
        # Sem duplicatas: escolher o mesmo dispositivo nas duas caixas de
        # seleção não deve abrir dois streams brigando pelo driver.
        vistos: dict[int, Dispositivo] = {}
        for dispositivo in dispositivos:
            if dispositivo is not None:
                vistos.setdefault(dispositivo.indice, dispositivo)
        self.vozes = [_Voz(audio, dispositivo) for dispositivo in vistos.values()]
        self.erros: list[str] = []

    def iniciar(self) -> list[str]:
        """Começa a tocar. Devolve os erros das saídas que falharam.

        Se uma das saídas falhar e a outra funcionar, a reprodução continua:
        é melhor ouvir só no fone do que não ouvir nada.
        """
        ativas = []
        for voz in self.vozes:
            try:
                voz.iniciar()
                ativas.append(voz)
            except Exception as erro:
                self.erros.append(str(erro))

        if not ativas:
            raise RuntimeError(
                "Nenhuma saída aceitou tocar o áudio. " + " | ".join(self.erros)
            )

        self.vozes = ativas
        return self.erros

    @property
    def avisos(self) -> list[str]:
        return [voz.aviso for voz in self.vozes if voz.aviso]

    @property
    def terminou(self) -> bool:
        return all(voz.finalizado.is_set() for voz in self.vozes)

    @property
    def pausado(self) -> bool:
        return bool(self.vozes) and all(voz.pausado for voz in self.vozes)

    def pausar(self) -> None:
        for voz in self.vozes:
            voz.pausar()

    def retomar(self) -> bool:
        """Retoma todas as saídas. ``False`` se não havia mais o que tocar."""
        return any([voz.retomar() for voz in self.vozes])

    def progresso(self) -> tuple[float, float, float]:
        """(porcentagem, segundos tocados, duração total)."""
        total = self.audio.duracao
        if not self.vozes or total <= 0:
            return 0.0, 0.0, total

        atual = min(max(voz.segundos_tocados for voz in self.vozes), total)
        return (atual / total) * 100, atual, total

    def parar(self) -> None:
        for voz in self.vozes:
            voz.parar()


class _Escoadouro:
    """Uma saída da ponte: fila própria de blocos e stream próprio."""

    def __init__(self, dispositivo: Dispositivo, taxa_origem: int, blocos: int):
        self.dispositivo = dispositivo
        self.taxa_origem = taxa_origem
        self.taxa = taxa_origem
        self.canais = 1
        # A fila limitada é o controle de latência: quando enche, o bloco mais
        # velho cai fora em vez de o atraso crescer sem parar.
        self.fila: deque = deque(maxlen=blocos)
        self.restante = np.zeros(0, dtype=np.float32)
        self.stream = None

    def iniciar(self, blocksize: int) -> None:
        import sounddevice as sd

        ultimo_erro: Exception | None = None
        taxas = dict.fromkeys((self.taxa_origem, self.dispositivo.sample_rate))
        for taxa in taxas:
            for canais in (1, 2):
                try:
                    self.taxa, self.canais = taxa, canais
                    self.stream = sd.OutputStream(
                        device=self.dispositivo.indice,
                        channels=canais,
                        samplerate=taxa,
                        dtype="float32",
                        blocksize=blocksize,
                        callback=self._callback,
                    )
                    self.stream.start()
                    return
                except Exception as erro:
                    ultimo_erro = erro
                    self.fechar()

        raise RuntimeError(f"{self.dispositivo.nome}: {ultimo_erro}")

    def receber(self, bloco: np.ndarray) -> None:
        """Chamado pela captura, uma vez por bloco lido."""
        if self.taxa != self.taxa_origem:
            bloco = reamostrar(bloco, self.taxa_origem, self.taxa)
        self.fila.append(bloco)

    def _callback(self, outdata, frames, tempo, status):
        outdata.fill(0)

        dados = self.restante
        while len(dados) < frames:
            try:
                dados = np.concatenate((dados, self.fila.popleft()))
            except IndexError:
                break  # ainda não chegou áudio: sai silêncio neste bloco

        quantos = min(len(dados), frames)
        if quantos:
            trecho = np.clip(dados[:quantos], -1.0, 1.0)
            for canal in range(self.canais):
                outdata[:quantos, canal] = trecho

        self.restante = dados[quantos:]

    def fechar(self) -> None:
        if self.stream is not None:
            try:
                self.stream.abort()
            except Exception:
                pass
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None


class FonteDispositivo:
    """Fonte da ponte que lê de um dispositivo de captura.

    O microfone, a mixagem estéreo, o retorno de um cabo virtual. Cumpre o
    mesmo contrato de :class:`~yummi.audio.loopback.CapturaDeJanela`, então a
    ponte não precisa saber de onde o áudio está vindo.
    """

    def __init__(self, dispositivo: Dispositivo, blocksize: int = 512):
        self.dispositivo = dispositivo
        self.nome = dispositivo.nome
        self.sample_rate = dispositivo.sample_rate
        self.blocksize = blocksize
        self.canais = 1
        self.stream = None
        self.aviso: str | None = None
        self._ao_receber = None

    def iniciar(self, ao_receber) -> None:
        import sounddevice as sd

        self._ao_receber = ao_receber
        ultimo_erro: Exception | None = None

        for canais in (1, 2):  # a mixagem estéreo costuma recusar mono
            try:
                self.canais = canais
                self.stream = sd.InputStream(
                    device=self.dispositivo.indice,
                    channels=canais,
                    samplerate=self.sample_rate,
                    dtype="float32",
                    blocksize=self.blocksize,
                    callback=self._callback,
                )
                self.stream.start()
                return
            except Exception as erro:
                ultimo_erro = erro
                self.stream = None

        raise RuntimeError(f"Não consegui capturar {self.nome}: {ultimo_erro}")

    def _callback(self, indata, frames, tempo, status):
        if status:
            self.aviso = str(status)

        bloco = indata.mean(axis=1) if self.canais > 1 else indata[:, 0]
        if self._ao_receber is not None:
            self._ao_receber(np.array(bloco, dtype=np.float32, copy=True))

    def parar(self) -> None:
        if self.stream is not None:
            try:
                self.stream.abort()
            except Exception:
                pass
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None


class Ponte:
    """Liga uma fonte de áudio às saídas, ao vivo.

    É o que joga o som do Brave ou do Spotify no microfone: o que a fonte
    captura sai imediatamente pelos dispositivos de saída, sem passar por
    arquivo nenhum. A fonte pode ser um dispositivo de captura ou uma janela
    (via WASAPI process loopback) — para a ponte dá no mesmo.
    """

    def __init__(self, fonte, destinos: Sequence[Dispositivo], blocos: int = 12):
        self.fonte = fonte
        self.nivel = 0.0
        self.erros: list[str] = []
        self.ativa = False

        vistos: dict[int, Dispositivo] = {}
        for destino in destinos:
            if destino is not None:
                vistos.setdefault(destino.indice, destino)
        self.saidas = [
            _Escoadouro(destino, fonte.sample_rate, blocos) for destino in vistos.values()
        ]

    @property
    def nome_da_origem(self) -> str:
        return self.fonte.nome

    @property
    def aviso(self) -> str | None:
        return getattr(self.fonte, "aviso", None)

    def iniciar(self) -> list[str]:
        """Abre as saídas e começa a capturar.

        Devolve os erros das saídas que falharam — se ao menos uma abrir, a
        ponte segue com ela.
        """
        if not self.saidas:
            raise RuntimeError("A ponte precisa de ao menos uma saída.")

        vivas = []
        for saida in self.saidas:
            try:
                saida.iniciar(512)
                vivas.append(saida)
            except Exception as erro:
                self.erros.append(str(erro))

        if not vivas:
            raise RuntimeError("Nenhuma saída aceitou a ponte. " + " | ".join(self.erros))
        self.saidas = vivas

        try:
            self.fonte.iniciar(self.receber)
        except Exception as erro:
            self.parar()
            raise RuntimeError(str(erro)) from erro

        self.ativa = True
        return self.erros

    def receber(self, bloco) -> None:
        """Recebe um bloco mono da fonte e entrega a cada saída."""
        # Nível em RMS, só para o medidor da interface.
        self.nivel = float(np.sqrt(np.mean(np.square(bloco)))) if bloco.size else 0.0

        for saida in self.saidas:
            saida.receber(bloco)

    def parar(self) -> None:
        self.ativa = False
        self.nivel = 0.0

        try:
            self.fonte.parar()
        except Exception:
            pass

        for saida in self.saidas:
            saida.fechar()
