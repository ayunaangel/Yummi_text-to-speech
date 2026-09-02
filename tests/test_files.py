from pathlib import Path

import pytest

from yummi.files import encurtar, listar_audios, rotulo


@pytest.fixture
def pasta(tmp_path):
    (tmp_path / "sub").mkdir()
    for nome in ("b.mp3", "a.wav", "C.FLAC", "leiame.txt", "sem-extensao"):
        (tmp_path / nome).write_bytes(b"x")
    (tmp_path / "sub" / "d.ogg").write_bytes(b"x")
    return tmp_path


def test_lista_so_arquivos_de_audio(pasta):
    nomes = [c.name for c in listar_audios(pasta)]
    assert "leiame.txt" not in nomes
    assert "sem-extensao" not in nomes
    assert set(nomes) == {"a.wav", "b.mp3", "C.FLAC", "d.ogg"}


def test_extensao_em_maiuscula_conta(pasta):
    assert any(c.name == "C.FLAC" for c in listar_audios(pasta))


def test_ordem_alfabetica_ignora_caixa(pasta):
    nomes = [c.name for c in listar_audios(pasta, recursivo=False)]
    assert nomes == ["a.wav", "b.mp3", "C.FLAC"]


def test_sem_recursao_ignora_subpastas(pasta):
    assert all(c.parent == pasta for c in listar_audios(pasta, recursivo=False))


def test_com_recursao_encontra_subpastas(pasta):
    assert any(c.name == "d.ogg" for c in listar_audios(pasta, recursivo=True))


def test_limite_corta_a_lista(pasta):
    assert len(listar_audios(pasta, limite=2)) == 2


@pytest.mark.parametrize("entrada", [None, "", "/pasta/que/nao/existe"])
def test_pasta_invalida_devolve_lista_vazia(entrada):
    assert listar_audios(entrada) == []


def test_arquivo_no_lugar_da_pasta(tmp_path):
    arquivo = tmp_path / "a.wav"
    arquivo.write_bytes(b"x")
    assert listar_audios(arquivo) == []


def test_rotulo_usa_caminho_relativo(pasta):
    assert rotulo(pasta / "sub" / "d.ogg", pasta) == str(Path("sub/d.ogg"))


def test_rotulo_fora_da_base_cai_no_nome(tmp_path):
    assert rotulo(Path("/outro/lugar/x.mp3"), tmp_path) == "x.mp3"


def test_encurtar_mantem_caminho_curto():
    assert encurtar("C:/sons", tamanho=40) == "C:/sons"


def test_encurtar_corta_pelo_meio():
    resultado = encurtar("C:/uma/pasta/bem/comprida/mesmo/com/varios/niveis", tamanho=20)
    assert len(resultado) <= 20
    assert "..." in resultado
