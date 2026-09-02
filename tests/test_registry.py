import pytest

from yummi.config import Config
from yummi.tts.base import ErroSintese, Fala
from yummi.tts.registry import criar_motores, sintetizar


class MotorFalso:
    def __init__(self, nome, resposta=None, erro=None):
        self.nome = nome
        self.voz = f"voz-{nome}"
        self.resposta = resposta
        self.erro = erro
        self.chamadas = 0

    def sintetizar(self, texto):
        self.chamadas += 1
        if self.erro is not None:
            raise self.erro
        return Fala(mp3=self.resposta, motor=self.nome, voz=self.voz)


def test_usa_o_primeiro_motor_que_funciona():
    primeiro = MotorFalso("edge", resposta=b"audio")
    segundo = MotorFalso("google", resposta=b"outro")

    fala = sintetizar("oi", [primeiro, segundo])

    assert fala.motor == "edge"
    assert segundo.chamadas == 0


def test_cai_para_o_proximo_quando_o_primeiro_falha():
    primeiro = MotorFalso("edge", erro=ErroSintese("sem internet"))
    segundo = MotorFalso("google", resposta=b"audio")

    fala = sintetizar("oi", [primeiro, segundo])

    assert fala.motor == "google"
    assert primeiro.chamadas == 1


def test_erro_inesperado_tambem_cai_para_o_proximo():
    primeiro = MotorFalso("edge", erro=TypeError("motor quebrado"))
    segundo = MotorFalso("google", resposta=b"audio")

    assert sintetizar("oi", [primeiro, segundo]).motor == "google"


def test_quando_todos_falham_o_erro_junta_os_motivos():
    motores = [
        MotorFalso("edge", erro=ErroSintese("sem internet")),
        MotorFalso("google", erro=ErroSintese("429 do Google")),
    ]

    with pytest.raises(ErroSintese) as capturado:
        sintetizar("oi", motores)

    mensagem = str(capturado.value)
    assert "sem internet" in mensagem and "429 do Google" in mensagem


def test_sem_motores_e_erro_explicito():
    with pytest.raises(ErroSintese):
        sintetizar("oi", [])


def test_criar_motores_respeita_a_ordem_do_config(tmp_path):
    config = Config.carregar(tmp_path / "config.json")
    config["motores"] = ["google", "edge"]

    assert [m.nome for m in criar_motores(config)] == ["google", "edge"]


def test_criar_motores_ignora_nome_desconhecido(tmp_path):
    config = Config.carregar(tmp_path / "config.json")
    config["motores"] = ["edge", "motor-inventado"]

    assert [m.nome for m in criar_motores(config)] == ["edge"]


def test_criar_motores_com_lista_vazia_volta_ao_padrao(tmp_path):
    config = Config.carregar(tmp_path / "config.json")
    config["motores"] = []

    assert [m.nome for m in criar_motores(config)] == ["edge", "google"]
