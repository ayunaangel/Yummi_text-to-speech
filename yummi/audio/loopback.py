"""Captura do áudio de um programa específico (WASAPI process loopback).

O Windows sabe capturar o som de um processo — e da árvore de filhos dele,
que é o que faz o Brave funcionar, já que cada aba é um processo separado.
A porta de entrada é ``ActivateAudioInterfaceAsync`` com parâmetros de
process loopback: uma API só de C/COM, sem binding em Python. Aqui as
interfaces são chamadas na unha, pela posição de cada método na vtable.

Exige Windows 10 build 20348 (ou Windows 11). Em qualquer outro sistema o
módulo importa normalmente, mas :func:`listar_janelas` devolve lista vazia e
a captura recusa com uma mensagem clara — assim o resto do Yummi, e os
testes, continuam rodando em Linux.
"""

from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import POINTER, byref, c_int, c_int64, c_long, c_uint16, c_uint32, c_uint64, c_void_p
from dataclasses import dataclass

import numpy as np

WINDOWS = sys.platform == "win32"

# -- constantes do WASAPI ---------------------------------------------
CAMINHO_DISPOSITIVO_LOOPBACK = "VAD\\Process_Loopback"

TIPO_ATIVACAO_PROCESS_LOOPBACK = 1
MODO_INCLUIR_ARVORE_DO_PROCESSO = 0

MODO_COMPARTILHADO = 0
FLAG_LOOPBACK = 0x00020000
FLAG_EVENTO = 0x00040000

WAVE_FORMAT_PCM = 1
VT_BLOB = 65

S_OK = 0
E_NOINTERFACE = -2147467262  # 0x80004002
BUFFER_VAZIO = 0x08890001  # AUDCLNT_S_BUFFER_EMPTY
BUFFER_SILENCIOSO = 0x2  # AUDCLNT_BUFFERFLAGS_SILENT

DURACAO_BUFFER = 2_000_000  # 200 ms, em unidades de 100 ns
TAXA_PADRAO = 48000
CANAIS_PADRAO = 2


class ErroLoopback(RuntimeError):
    """A captura por processo não foi possível."""


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", c_uint32),
        ("Data2", c_uint16),
        ("Data3", c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __eq__(self, outro):
        return isinstance(outro, GUID) and bytes(self) == bytes(outro)

    def __hash__(self):
        return hash(bytes(self))


def _guid(texto: str) -> GUID:
    """Monta um GUID a partir do texto, sem depender de DLL nenhuma."""
    partes = texto.strip("{}").split("-")
    achado = GUID()
    achado.Data1 = int(partes[0], 16)
    achado.Data2 = int(partes[1], 16)
    achado.Data3 = int(partes[2], 16)
    achado.Data4 = (ctypes.c_ubyte * 8)(*bytes.fromhex(partes[3] + partes[4]))
    return achado


IID_IUNKNOWN = _guid("{00000000-0000-0000-C000-000000000046}")
IID_IAUDIOCLIENT = _guid("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
IID_IAUDIOCAPTURECLIENT = _guid("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
IID_MANIPULADOR = _guid("{41D949AB-9862-444A-80F6-C261334DA5EB}")
IID_IAGILEOBJECT = _guid("{94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90}")


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", c_uint16),
        ("nChannels", c_uint16),
        ("nSamplesPerSec", c_uint32),
        ("nAvgBytesPerSec", c_uint32),
        ("nBlockAlign", c_uint16),
        ("wBitsPerSample", c_uint16),
        ("cbSize", c_uint16),
    ]


class PARAMS_PROCESSO(ctypes.Structure):
    _fields_ = [("TargetProcessId", c_uint32), ("ProcessLoopbackMode", c_int)]


class PARAMS_ATIVACAO(ctypes.Structure):
    _fields_ = [("ActivationType", c_int), ("ProcessLoopbackParams", PARAMS_PROCESSO)]


class PROPVARIANT(ctypes.Structure):
    """Só a variação BLOB, que é a única que a ativação usa."""

    _fields_ = [
        ("vt", c_uint16),
        ("wReserved1", c_uint16),
        ("wReserved2", c_uint16),
        ("wReserved3", c_uint16),
        ("cbSize", c_uint32),
        ("_alinhamento", c_uint32),
        ("pBlobData", c_void_p),
    ]


def _chamar(ponteiro, indice: int, argtypes, *args) -> int:
    """Invoca o método `indice` da interface COM apontada por `ponteiro`.

    Sem typelib e sem comtypes: a vtable é um vetor de ponteiros, e cada
    método está numa posição fixa definida pela ordem no cabeçalho do SDK.
    """
    vtbl = ctypes.cast(ponteiro, POINTER(POINTER(c_void_p)))[0]
    assinatura = ctypes.WINFUNCTYPE(c_long, c_void_p, *argtypes)
    return assinatura(vtbl[indice])(ponteiro, *args)


def _conferir(hr: int, o_que: str) -> int:
    if hr < 0:
        raise ErroLoopback(f"{o_que} falhou (HRESULT 0x{hr & 0xFFFFFFFF:08X})")
    return hr


def _liberar(ponteiro) -> None:
    if ponteiro:
        try:
            _chamar(ponteiro, 2, ())  # IUnknown::Release
        except Exception:
            pass


if WINDOWS:  # pragma: no cover - só existe no Windows
    ole32 = ctypes.WinDLL("ole32")
    kernel32 = ctypes.WinDLL("kernel32")
    user32 = ctypes.WinDLL("user32")
    mmdevapi = ctypes.WinDLL("mmdevapi")

    mmdevapi.ActivateAudioInterfaceAsync.argtypes = [
        ctypes.c_wchar_p,
        POINTER(GUID),
        POINTER(PROPVARIANT),
        c_void_p,
        POINTER(c_void_p),
    ]
    mmdevapi.ActivateAudioInterfaceAsync.restype = c_long

    _TIPO_QI = ctypes.WINFUNCTYPE(c_long, c_void_p, POINTER(GUID), POINTER(c_void_p))
    _TIPO_CONTAGEM = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)
    _TIPO_COMPLETO = ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p)
    _TIPO_JANELA = ctypes.WINFUNCTYPE(c_int, c_void_p, ctypes.c_ssize_t)

    class _VTBL(ctypes.Structure):
        _fields_ = [
            ("QueryInterface", _TIPO_QI),
            ("AddRef", _TIPO_CONTAGEM),
            ("Release", _TIPO_CONTAGEM),
            ("ActivateCompleted", _TIPO_COMPLETO),
        ]

    class _OBJETO(ctypes.Structure):
        _fields_ = [("lpVtbl", POINTER(_VTBL))]

    class _Manipulador:
        """Objeto COM mínimo, só para receber o aviso de "ativação pronta".

        O Windows chama de volta numa thread dele, então o trabalho aqui é
        curto: pega o resultado, guarda e sinaliza. Todas as referências
        ficam presas ao objeto porque o sistema segura o ponteiro depois do
        retorno — se o Python coletasse a vtable, seria falha de acesso.
        """

        def __init__(self):
            self.evento = threading.Event()
            self.hr = S_OK
            self.cliente = c_void_p()

            self._qi = _TIPO_QI(self._query_interface)
            self._addref = _TIPO_CONTAGEM(lambda este: 2)
            self._release = _TIPO_CONTAGEM(lambda este: 1)
            self._completo = _TIPO_COMPLETO(self._ativacao_concluida)

            self._vtbl = _VTBL(self._qi, self._addref, self._release, self._completo)
            self._objeto = _OBJETO(ctypes.pointer(self._vtbl))
            self.ponteiro = ctypes.cast(ctypes.pointer(self._objeto), c_void_p)

        def _query_interface(self, este, riid, ppv):
            try:
                if riid[0] in (IID_IUNKNOWN, IID_MANIPULADOR, IID_IAGILEOBJECT):
                    ppv[0] = este
                    return S_OK
                ppv[0] = None
            except Exception:
                pass
            return E_NOINTERFACE

        def _ativacao_concluida(self, este, operacao):
            try:
                resultado = c_long(0)
                interface = c_void_p()
                hr = _chamar(
                    operacao,
                    3,  # IActivateAudioInterfaceAsyncOperation::GetActivateResult
                    (POINTER(c_long), POINTER(c_void_p)),
                    byref(resultado),
                    byref(interface),
                )
                self.hr = hr if hr < 0 else resultado.value
                self.cliente = interface
            except Exception:
                self.hr = E_NOINTERFACE
            finally:
                self.evento.set()
            return S_OK


# -- janelas abertas ---------------------------------------------------
@dataclass(frozen=True)
class Janela:
    """Uma janela visível, com o processo que a desenhou."""

    pid: int
    titulo: str
    programa: str

    def rotulo(self) -> str:
        titulo = self.titulo if len(self.titulo) <= 52 else self.titulo[:51] + "…"
        return f"{self.programa} — {titulo}"


def _nome_do_processo(pid: int) -> str:
    alca = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not alca:
        return "?"

    try:
        tamanho = c_uint32(260)
        buffer = ctypes.create_unicode_buffer(tamanho.value)
        if kernel32.QueryFullProcessImageNameW(alca, 0, buffer, byref(tamanho)):
            return buffer.value.rsplit("\\", 1)[-1]
    finally:
        kernel32.CloseHandle(alca)
    return "?"


def listar_janelas(limite: int = 40) -> list[Janela]:
    """Janelas visíveis com título, uma por processo.

    Fora do Windows devolve lista vazia — não existe process loopback lá.
    """
    if not WINDOWS:
        return []

    encontradas: dict[int, Janela] = {}
    meu_pid = kernel32.GetCurrentProcessId()

    @_TIPO_JANELA
    def visitar(hwnd, _parametro):
        try:
            if not user32.IsWindowVisible(hwnd):
                return 1

            comprimento = user32.GetWindowTextLengthW(hwnd)
            if comprimento <= 0:
                return 1

            buffer = ctypes.create_unicode_buffer(comprimento + 1)
            user32.GetWindowTextW(hwnd, buffer, comprimento + 1)
            titulo = buffer.value.strip()
            if not titulo:
                return 1

            pid = c_uint32()
            user32.GetWindowThreadProcessId(hwnd, byref(pid))
            if pid.value and pid.value != meu_pid and pid.value not in encontradas:
                encontradas[pid.value] = Janela(
                    pid=pid.value, titulo=titulo, programa=_nome_do_processo(pid.value)
                )
        except Exception:
            pass
        return 1

    user32.EnumWindows(visitar, 0)
    janelas = sorted(encontradas.values(), key=lambda j: (j.programa.lower(), j.titulo.lower()))
    return janelas[:limite]


# -- captura -----------------------------------------------------------
class CapturaDeJanela:
    """Fonte de áudio que lê o som de um processo, e só dele.

    Cumpre o mesmo contrato de :class:`~yummi.audio.player.FonteDispositivo`
    (``nome``, ``sample_rate``, ``iniciar``, ``parar``), então a ponte não
    precisa saber de onde o áudio vem.
    """

    def __init__(
        self,
        janela: Janela,
        sample_rate: int = TAXA_PADRAO,
        canais: int = CANAIS_PADRAO,
    ):
        self.janela = janela
        self.nome = janela.rotulo()
        self.sample_rate = sample_rate
        self.canais = canais
        self.erro: str | None = None

        self._parada = threading.Event()
        self._pronta = threading.Event()
        self._thread: threading.Thread | None = None
        self._manipulador = None

    # -- ciclo de vida -------------------------------------------------
    def iniciar(self, ao_receber) -> None:
        """Começa a capturar, chamando ``ao_receber(bloco_mono_float32)``."""
        if not WINDOWS:
            raise ErroLoopback("Capturar o áudio de um programa só existe no Windows.")

        self._parada.clear()
        self._pronta.clear()
        self.erro = None

        self._thread = threading.Thread(
            target=self._rodar, args=(ao_receber,), daemon=True, name="yummi-loopback"
        )
        self._thread.start()

        # Espera a ativação para relatar o erro na hora, e não em silêncio
        # dentro de uma thread que ninguém está olhando.
        if not self._pronta.wait(6):
            self.parar()
            raise ErroLoopback("A captura do programa não respondeu a tempo.")

        if self.erro:
            self.parar()
            raise ErroLoopback(self.erro)

    def parar(self) -> None:
        self._parada.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)

    @property
    def ativa(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # -- a thread de captura -------------------------------------------
    def _rodar(self, ao_receber) -> None:  # pragma: no cover - exige Windows e áudio
        ole32.CoInitializeEx(None, 0)  # apartamento multi-thread
        cliente = evento = capturador = None

        try:
            cliente = self._ativar()
            evento = self._preparar(cliente)
            capturador = self._pegar_capturador(cliente)
            _conferir(_chamar(cliente, 10, ()), "IAudioClient::Start")
            self._pronta.set()
            self._laco(evento, capturador, ao_receber)
        except Exception as erro:
            self.erro = str(erro)
            self._pronta.set()
        finally:
            if cliente:
                try:
                    _chamar(cliente, 11, ())  # IAudioClient::Stop
                except Exception:
                    pass
            _liberar(capturador)
            _liberar(cliente)
            if evento:
                kernel32.CloseHandle(evento)
            ole32.CoUninitialize()

    def _ativar(self):  # pragma: no cover - exige Windows
        """Pede ao Windows um IAudioClient preso ao processo escolhido."""
        parametros = PARAMS_ATIVACAO(
            ActivationType=TIPO_ATIVACAO_PROCESS_LOOPBACK,
            ProcessLoopbackParams=PARAMS_PROCESSO(
                TargetProcessId=self.janela.pid,
                ProcessLoopbackMode=MODO_INCLUIR_ARVORE_DO_PROCESSO,
            ),
        )
        propriedade = PROPVARIANT()
        propriedade.vt = VT_BLOB
        propriedade.cbSize = ctypes.sizeof(parametros)
        propriedade.pBlobData = ctypes.cast(byref(parametros), c_void_p)

        self._manipulador = _Manipulador()
        operacao = c_void_p()

        _conferir(
            mmdevapi.ActivateAudioInterfaceAsync(
                CAMINHO_DISPOSITIVO_LOOPBACK,
                byref(IID_IAUDIOCLIENT),
                byref(propriedade),
                self._manipulador.ponteiro,
                byref(operacao),
            ),
            "ActivateAudioInterfaceAsync",
        )

        pronto = self._manipulador.evento.wait(5)
        _liberar(operacao)
        if not pronto:
            raise ErroLoopback("O Windows não respondeu ao pedido de captura.")

        _conferir(self._manipulador.hr, "ativação da captura por processo")
        if not self._manipulador.cliente:
            raise ErroLoopback("O Windows não devolveu um cliente de áudio.")
        return self._manipulador.cliente

    def _preparar(self, cliente):  # pragma: no cover - exige Windows
        """Initialize, mais o evento que avisa quando há áudio para ler."""
        bits = 16
        formato = WAVEFORMATEX(
            wFormatTag=WAVE_FORMAT_PCM,
            nChannels=self.canais,
            nSamplesPerSec=self.sample_rate,
            wBitsPerSample=bits,
            nBlockAlign=self.canais * bits // 8,
            nAvgBytesPerSec=self.sample_rate * self.canais * bits // 8,
            cbSize=0,
        )

        _conferir(
            _chamar(
                cliente,
                3,  # IAudioClient::Initialize
                (c_uint32, c_uint32, c_int64, c_int64, POINTER(WAVEFORMATEX), POINTER(GUID)),
                MODO_COMPARTILHADO,
                FLAG_LOOPBACK | FLAG_EVENTO,
                DURACAO_BUFFER,
                0,
                byref(formato),
                None,
            ),
            "IAudioClient::Initialize",
        )

        evento = kernel32.CreateEventW(None, False, False, None)
        if not evento:
            raise ErroLoopback("Não consegui criar o evento de captura.")

        _conferir(_chamar(cliente, 13, (c_void_p,), evento), "IAudioClient::SetEventHandle")
        return evento

    def _pegar_capturador(self, cliente):  # pragma: no cover - exige Windows
        capturador = c_void_p()
        _conferir(
            _chamar(
                cliente,
                14,  # IAudioClient::GetService
                (POINTER(GUID), POINTER(c_void_p)),
                byref(IID_IAUDIOCAPTURECLIENT),
                byref(capturador),
            ),
            "IAudioClient::GetService",
        )
        return capturador

    def _laco(self, evento, capturador, ao_receber) -> None:  # pragma: no cover
        tamanho_quadro = self.canais * 2  # 16 bits por amostra

        while not self._parada.is_set():
            if kernel32.WaitForSingleObject(evento, 200) != 0:
                continue  # nada chegou nesta janela de tempo

            while not self._parada.is_set():
                dados = POINTER(ctypes.c_ubyte)()
                quadros = c_uint32()
                marcas = c_uint32()
                posicao = c_uint64()
                relogio = c_uint64()

                hr = _chamar(
                    capturador,
                    3,  # IAudioCaptureClient::GetBuffer
                    (
                        POINTER(POINTER(ctypes.c_ubyte)),
                        POINTER(c_uint32),
                        POINTER(c_uint32),
                        POINTER(c_uint64),
                        POINTER(c_uint64),
                    ),
                    byref(dados),
                    byref(quadros),
                    byref(marcas),
                    byref(posicao),
                    byref(relogio),
                )
                if hr == BUFFER_VAZIO:
                    break
                _conferir(hr, "IAudioCaptureClient::GetBuffer")

                if quadros.value:
                    bloco = self.converter(dados, quadros.value, tamanho_quadro, marcas.value)
                    try:
                        ao_receber(bloco)
                    except Exception:
                        pass  # quem recebe não pode derrubar a captura

                _chamar(capturador, 4, (c_uint32,), quadros.value)  # ReleaseBuffer

    def converter(self, dados, quadros: int, tamanho_quadro: int, marcas: int) -> np.ndarray:
        """Bytes crus do WASAPI viram float32 mono, entre -1 e 1."""
        if marcas & BUFFER_SILENCIOSO:
            return np.zeros(quadros, dtype=np.float32)

        brutos = ctypes.string_at(dados, quadros * tamanho_quadro)
        amostras = np.frombuffer(brutos, dtype=np.int16).astype(np.float32) / 32768.0
        if self.canais > 1:
            amostras = amostras.reshape(-1, self.canais).mean(axis=1)
        return np.ascontiguousarray(amostras, dtype=np.float32)
