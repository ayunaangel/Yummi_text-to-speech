"""Testes da captura por processo — a parte que roda sem Windows nem áudio."""

import ctypes

import numpy as np
import pytest

from yummi.audio import loopback
from yummi.audio.loopback import CapturaDeJanela, ErroLoopback, Janela, listar_janelas


def janela(programa="brave.exe", titulo="YouTube"):
    return Janela(pid=1234, titulo=titulo, programa=programa)


def test_guid_e_montado_sem_depender_de_dll():
    achado = loopback._guid("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")

    assert achado.Data1 == 0x1CB9AD4C
    assert achado.Data2 == 0xDBFA
    assert achado.Data3 == 0x4C32
    assert bytes(achado.Data4) == bytes.fromhex("B178C2F568A703B2")


def test_guids_diferentes_nao_se_confundem():
    assert loopback.IID_IAUDIOCLIENT != loopback.IID_IAUDIOCAPTURECLIENT
    assert loopback.IID_IUNKNOWN == loopback._guid("{00000000-0000-0000-C000-000000000046}")


def test_rotulo_da_janela():
    assert janela().rotulo() == "brave.exe — YouTube"


def test_rotulo_encurta_titulo_comprido():
    rotulo = janela(titulo="t" * 90).rotulo()
    assert rotulo.endswith("…")
    assert len(rotulo) <= 64


def test_listar_janelas_devolve_lista():
    # No Windows vem o que estiver aberto; em Linux, lista vazia.
    janelas = listar_janelas()
    assert isinstance(janelas, list)
    assert all(isinstance(j, Janela) and j.pid > 0 for j in janelas)


def test_listar_janelas_respeita_o_limite():
    assert len(listar_janelas(limite=2)) <= 2


def test_captura_fora_do_windows_recusa_com_recado(monkeypatch):
    monkeypatch.setattr(loopback, "WINDOWS", False)

    with pytest.raises(ErroLoopback, match="só existe no Windows"):
        CapturaDeJanela(janela()).iniciar(lambda bloco: None)


def buffer_de(amostras: np.ndarray):
    """Simula o ponteiro cru que o WASAPI entrega."""
    brutos = amostras.astype(np.int16).tobytes()
    return (ctypes.c_ubyte * len(brutos)).from_buffer_copy(brutos)


def test_converter_mistura_os_dois_canais_e_normaliza():
    captura = CapturaDeJanela(janela(), canais=2)
    amostras = np.array([[16384, 0], [-32768, -32768]], dtype=np.int16)

    bloco = captura.converter(buffer_de(amostras), 2, 4, 0)

    assert bloco.dtype == np.float32
    assert bloco.tolist() == pytest.approx([0.25, -1.0])


def test_converter_mono_nao_mistura_nada():
    captura = CapturaDeJanela(janela(), canais=1)
    bloco = captura.converter(buffer_de(np.array([8192, -8192], dtype=np.int16)), 2, 2, 0)

    assert bloco.tolist() == pytest.approx([0.25, -0.25])


def test_bloco_marcado_como_silencio_vira_zeros():
    captura = CapturaDeJanela(janela(), canais=2)
    ruidoso = np.full((4, 2), 20000, dtype=np.int16)

    bloco = captura.converter(buffer_de(ruidoso), 4, 4, loopback.BUFFER_SILENCIOSO)

    assert bloco.tolist() == [0.0, 0.0, 0.0, 0.0]


def test_captura_comeca_desativada():
    captura = CapturaDeJanela(janela())

    assert captura.ativa is False
    assert captura.nome == "brave.exe — YouTube"
    assert captura.sample_rate == loopback.TAXA_PADRAO


def test_parar_sem_ter_iniciado_nao_explode():
    CapturaDeJanela(janela()).parar()
