import numpy as np
import pytest

from yummi.audio.loader import Audio
from yummi.tts import cache


def test_chave_e_estavel_para_a_mesma_entrada():
    assert cache.chave("oi", "edge", "pt-BR") == cache.chave("oi", "edge", "pt-BR")


def test_chave_ignora_espacos_nas_pontas():
    assert cache.chave("  oi  ", "edge", "pt-BR") == cache.chave("oi", "edge", "pt-BR")


@pytest.mark.parametrize(
    "outros",
    [("tchau", "edge", "pt-BR"), ("oi", "google", "pt-BR"), ("oi", "edge", "en-US")],
)
def test_chave_muda_quando_algo_muda(outros):
    assert cache.chave("oi", "edge", "pt-BR") != cache.chave(*outros)


def test_obter_devolve_nada_quando_nao_ha_cache(tmp_path):
    assert cache.obter("inexistente", pasta=tmp_path) is None


def test_guardar_e_recuperar(tmp_path):
    pytest.importorskip("soundfile")
    audio = Audio(dados=np.zeros(800, dtype=np.float32), sample_rate=8000)

    assert cache.guardar("chave", audio, pasta=tmp_path) is not None
    recuperado = cache.obter("chave", pasta=tmp_path)

    assert recuperado is not None
    assert recuperado.sample_rate == 8000
    assert len(recuperado) == 800


def test_arquivo_ilegivel_e_descartado(tmp_path):
    ruim = tmp_path / "ruim.wav"
    ruim.write_bytes(b"isso nao e um wav")

    assert cache.obter("ruim", pasta=tmp_path) is None
    assert not ruim.exists()


def test_limpar_mantem_apenas_os_mais_recentes(tmp_path):
    for numero in range(5):
        (tmp_path / f"{numero}.wav").write_bytes(b"x")

    removidos = cache.limpar(pasta=tmp_path, limite=2)

    assert removidos == 3
    assert len(list(tmp_path.glob("*.wav"))) == 2
