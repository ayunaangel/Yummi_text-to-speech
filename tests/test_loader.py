import numpy as np
import pytest

from yummi.audio.loader import Audio, normalizar, para_mono, reamostrar


def test_duracao_usa_sample_rate():
    audio = Audio(dados=np.zeros(48000, dtype=np.float32), sample_rate=24000)
    assert audio.duracao == pytest.approx(2.0)
    assert len(audio) == 48000


def test_duracao_com_sample_rate_invalido_nao_explode():
    assert Audio(dados=np.zeros(10, dtype=np.float32), sample_rate=0).duracao == 0.0


def test_para_mono_faz_media_dos_canais():
    estereo = np.array([[1.0, 0.0], [0.5, 0.5]], dtype=np.float32)
    assert para_mono(estereo).tolist() == pytest.approx([0.5, 0.5])


def test_para_mono_deixa_mono_intacto():
    mono = np.array([0.1, -0.2], dtype=np.float32)
    assert para_mono(mono).tolist() == pytest.approx([0.1, -0.2])


def test_normalizar_leva_o_pico_ao_alvo():
    dados = np.array([0.1, -0.3, 0.2], dtype=np.float32)
    resultado = normalizar(dados, pico=0.9)
    assert float(np.max(np.abs(resultado))) == pytest.approx(0.9, abs=1e-6)


def test_normalizar_ignora_silencio():
    silencio = np.zeros(16, dtype=np.float32)
    assert np.array_equal(normalizar(silencio), silencio)


def test_normalizar_com_array_vazio():
    assert normalizar(np.zeros(0, dtype=np.float32)).size == 0


def test_reamostrar_muda_o_tamanho_proporcionalmente():
    dados = np.linspace(-1, 1, 1000, dtype=np.float32)
    dobrado = reamostrar(dados, 24000, 48000)
    assert len(dobrado) == 2000
    # As pontas do sinal têm que continuar sendo as mesmas.
    assert dobrado[0] == pytest.approx(dados[0], abs=1e-4)
    assert dobrado[-1] == pytest.approx(dados[-1], abs=1e-4)


def test_reamostrar_sem_mudanca_devolve_o_mesmo_sinal():
    dados = np.array([0.0, 0.5, 1.0], dtype=np.float32)
    assert np.array_equal(reamostrar(dados, 44100, 44100), dados)


def test_reamostrar_aceita_taxa_invalida_sem_quebrar():
    dados = np.array([0.0, 0.5], dtype=np.float32)
    assert np.array_equal(reamostrar(dados, 0, 48000), dados)


def test_reamostrar_sempre_devolve_float32():
    dados = np.linspace(-1, 1, 100, dtype=np.float32)
    assert reamostrar(dados, 48000, 16000).dtype == np.float32
