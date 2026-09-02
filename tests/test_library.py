import json
import wave

import numpy as np
import pytest

from yummi.audio.loader import Audio
from yummi.library import Biblioteca, apelido, formatar_tempo, resumir


def escrever_wav(caminho, segundos=0.2, sample_rate=8000):
    """Cria um WAV de verdade usando só a biblioteca padrão."""
    quadros = int(segundos * sample_rate)
    with wave.open(str(caminho), "wb") as arquivo:
        arquivo.setnchannels(1)
        arquivo.setsampwidth(2)
        arquivo.setframerate(sample_rate)
        arquivo.writeframes(b"\x00\x00" * quadros)
    return caminho


@pytest.fixture
def biblioteca(tmp_path):
    return Biblioteca(tmp_path / "clipes")


def test_biblioteca_nova_esta_vazia(biblioteca):
    assert len(biblioteca) == 0
    assert list(biblioteca) == []


def test_importar_copia_o_arquivo_para_dentro(biblioteca, tmp_path):
    origem = escrever_wav(tmp_path / "risada.wav")

    clipe = biblioteca.importar(origem)

    assert clipe.nome == "risada"
    assert biblioteca.caminho(clipe).exists()
    assert origem.exists()  # o original continua onde estava
    assert len(biblioteca) == 1


def test_importar_nao_sobrescreve_arquivo_de_mesmo_nome(biblioteca, tmp_path):
    primeiro = biblioteca.importar(escrever_wav(tmp_path / "som.wav"))
    (tmp_path / "outra").mkdir()
    segundo = biblioteca.importar(escrever_wav(tmp_path / "outra" / "som.wav"))

    assert primeiro.arquivo != segundo.arquivo
    assert biblioteca.caminho(primeiro).exists()
    assert biblioteca.caminho(segundo).exists()


def test_importar_recusa_formato_desconhecido(biblioteca, tmp_path):
    documento = tmp_path / "notas.txt"
    documento.write_text("isso não é áudio", encoding="utf-8")

    with pytest.raises(ValueError):
        biblioteca.importar(documento)


def test_importar_arquivo_inexistente(biblioteca, tmp_path):
    with pytest.raises(FileNotFoundError):
        biblioteca.importar(tmp_path / "fantasma.wav")


def test_renomear_muda_so_o_rotulo(biblioteca, tmp_path):
    clipe = biblioteca.importar(escrever_wav(tmp_path / "som.wav"))
    arquivo = biblioteca.caminho(clipe)

    biblioteca.renomear(clipe.id, "Bom dia")

    assert biblioteca.obter(clipe.id).nome == "Bom dia"
    assert arquivo.exists()


def test_renomear_recusa_nome_vazio(biblioteca, tmp_path):
    clipe = biblioteca.importar(escrever_wav(tmp_path / "som.wav"))
    assert biblioteca.renomear(clipe.id, "   ") is None
    assert biblioteca.obter(clipe.id).nome == "som"


def test_remover_apaga_o_arquivo(biblioteca, tmp_path):
    clipe = biblioteca.importar(escrever_wav(tmp_path / "som.wav"))
    arquivo = biblioteca.caminho(clipe)

    assert biblioteca.remover(clipe.id) is True
    assert not arquivo.exists()
    assert len(biblioteca) == 0


def test_remover_id_inexistente(biblioteca):
    assert biblioteca.remover("nao-existe") is False


def test_persistencia_entre_execucoes(biblioteca, tmp_path):
    biblioteca.importar(escrever_wav(tmp_path / "um.wav"))
    biblioteca.importar(escrever_wav(tmp_path / "dois.wav"))

    recarregada = Biblioteca(biblioteca.pasta)

    assert [c.nome for c in recarregada] == ["um", "dois"]


def test_clipe_com_arquivo_apagado_por_fora_some_da_lista(biblioteca, tmp_path):
    clipe = biblioteca.importar(escrever_wav(tmp_path / "som.wav"))
    biblioteca.caminho(clipe).unlink()

    assert len(Biblioteca(biblioteca.pasta)) == 0


def test_indice_corrompido_nao_derruba(biblioteca):
    biblioteca.indice.write_text("[[[", encoding="utf-8")
    assert len(Biblioteca(biblioteca.pasta)) == 0


def test_entrada_invalida_no_indice_e_ignorada(biblioteca):
    biblioteca.indice.write_text(json.dumps([{"nome": "sem arquivo"}]), encoding="utf-8")
    assert len(Biblioteca(biblioteca.pasta)) == 0


def test_mover_reordena(biblioteca, tmp_path):
    primeiro = biblioteca.importar(escrever_wav(tmp_path / "um.wav"))
    biblioteca.importar(escrever_wav(tmp_path / "dois.wav"))

    assert biblioteca.mover(primeiro.id, 1) is True
    assert [c.nome for c in biblioteca] == ["dois", "um"]


def test_mover_no_limite_nao_faz_nada(biblioteca, tmp_path):
    clipe = biblioteca.importar(escrever_wav(tmp_path / "um.wav"))
    assert biblioteca.mover(clipe.id, -1) is False


def test_adicionar_audio_grava_wav(biblioteca):
    pytest.importorskip("soundfile")
    audio = Audio(dados=np.zeros(4000, dtype=np.float32), sample_rate=8000)

    clipe = biblioteca.adicionar_audio(audio, "Olá mundo", texto="Olá mundo")

    assert biblioteca.caminho(clipe).suffix == ".wav"
    assert biblioteca.caminho(clipe).exists()
    assert clipe.duracao == pytest.approx(0.5)
    assert clipe.texto == "Olá mundo"


@pytest.mark.parametrize(
    "entrada,esperado",
    [
        ("Olá, mundo!", "ola-mundo"),
        ("   ", "clipe"),
        ("ação/reação", "acao-reacao"),
    ],
)
def test_apelido_gera_nome_de_arquivo_seguro(entrada, esperado):
    assert apelido(entrada) == esperado


def test_resumir_encurta_texto_longo():
    resumo = resumir("palavra " * 40)
    assert len(resumo) <= 42
    assert resumo.endswith("…")


def test_resumir_texto_vazio():
    assert resumir("   ") == "Sem título"


@pytest.mark.parametrize("segundos,esperado", [(0, "00:00"), (61, "01:01"), (None, "00:00")])
def test_formatar_tempo(segundos, esperado):
    assert formatar_tempo(segundos) == esperado


def test_rotulo_mostra_posicao_e_duracao(biblioteca, tmp_path):
    clipe = biblioteca.importar(escrever_wav(tmp_path / "som.wav", segundos=2))
    rotulo = clipe.rotulo(1)
    assert rotulo.startswith(" 1. som")
