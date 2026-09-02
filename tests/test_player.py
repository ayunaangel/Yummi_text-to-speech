"""Testes do reprodutor sem tocar em placa de som.

`_Voz.iniciar` é substituído por um passo vazio: o que interessa aqui é a
máquina de estados (pausa, retomada, progresso, saídas repetidas), não o
PortAudio.
"""

import numpy as np
import pytest

from yummi.audio.devices import Dispositivo
from yummi.audio.loader import Audio
from yummi.audio.player import Ponte, Reprodutor, _Voz


@pytest.fixture
def audio():
    return Audio(dados=np.zeros(1000, dtype=np.float32), sample_rate=1000)


def saida(indice, nome="Saída", taxa=1000):
    return Dispositivo(indice=indice, nome=nome, hostapi="MME", sample_rate=taxa)


@pytest.fixture
def sem_placa_de_som(monkeypatch):
    def iniciar(self):
        self._preparar(1, self.dispositivo.sample_rate)

    monkeypatch.setattr(_Voz, "iniciar", iniciar)


def test_uma_voz_por_dispositivo(audio):
    reprodutor = Reprodutor(audio, [saida(0), saida(3)])
    assert len(reprodutor.vozes) == 2


def test_dispositivo_repetido_nao_abre_dois_streams(audio):
    # Escolher a mesma saída nas duas caixas de seleção não pode fazer o
    # driver brigar consigo mesmo.
    reprodutor = Reprodutor(audio, [saida(2), saida(2)])
    assert len(reprodutor.vozes) == 1


def test_pausar_e_retomar(audio, sem_placa_de_som):
    reprodutor = Reprodutor(audio, [saida(0), saida(1)])
    reprodutor.iniciar()

    assert reprodutor.pausado is False
    reprodutor.pausar()
    assert reprodutor.pausado is True
    assert reprodutor.retomar() is True
    assert reprodutor.pausado is False


def test_retomar_no_fim_do_audio_devolve_falso(audio, sem_placa_de_som):
    reprodutor = Reprodutor(audio, [saida(0)])
    reprodutor.iniciar()

    voz = reprodutor.vozes[0]
    voz.posicao = len(voz.dados)

    assert reprodutor.retomar() is False


def test_progresso_acompanha_a_posicao(audio, sem_placa_de_som):
    reprodutor = Reprodutor(audio, [saida(0)])
    reprodutor.iniciar()
    reprodutor.vozes[0].posicao = 500

    percentual, atual, total = reprodutor.progresso()

    assert percentual == pytest.approx(50.0)
    assert atual == pytest.approx(0.5)
    assert total == pytest.approx(1.0)


def test_progresso_nunca_passa_da_duracao(audio, sem_placa_de_som):
    reprodutor = Reprodutor(audio, [saida(0)])
    reprodutor.iniciar()
    reprodutor.vozes[0].posicao = 99999

    _, atual, total = reprodutor.progresso()
    assert atual == total


def test_voz_reamostra_para_a_taxa_do_dispositivo(audio, sem_placa_de_som):
    reprodutor = Reprodutor(audio, [saida(0, taxa=2000)])
    reprodutor.iniciar()

    assert len(reprodutor.vozes[0].dados) == 2000


def test_parar_marca_tudo_como_finalizado(audio, sem_placa_de_som):
    reprodutor = Reprodutor(audio, [saida(0), saida(1)])
    reprodutor.iniciar()
    reprodutor.parar()

    assert reprodutor.terminou is True


def test_iniciar_sem_nenhuma_saida_que_funcione(audio, monkeypatch):
    def falhar(self):
        raise RuntimeError("driver recusou")

    monkeypatch.setattr(_Voz, "iniciar", falhar)
    reprodutor = Reprodutor(audio, [saida(0)])

    with pytest.raises(RuntimeError, match="Nenhuma saída"):
        reprodutor.iniciar()


def test_uma_saida_falhando_nao_derruba_a_outra(audio, monkeypatch):
    def iniciar(self):
        if self.dispositivo.indice == 0:
            raise RuntimeError("driver recusou")
        self._preparar(1, self.dispositivo.sample_rate)

    monkeypatch.setattr(_Voz, "iniciar", iniciar)
    reprodutor = Reprodutor(audio, [saida(0, "Cabo"), saida(1, "Fone")])

    erros = reprodutor.iniciar()

    assert len(erros) == 1 and "driver recusou" in erros[0]
    assert [v.dispositivo.nome for v in reprodutor.vozes] == ["Fone"]


# ----------------------------------------------------------------------
# Ponte (captura ao vivo)
# ----------------------------------------------------------------------
class StreamFalso:
    """Fica no lugar do sd.InputStream/OutputStream, sem tocar no PortAudio."""

    aberturas: list[dict] = []
    recusa_mono = False

    def __init__(self, **kwargs):
        if StreamFalso.recusa_mono and kwargs.get("channels") == 1:
            raise RuntimeError("driver recusou mono")
        self.kwargs = kwargs
        self.rodando = False
        StreamFalso.aberturas.append(kwargs)

    def start(self):
        self.rodando = True

    def abort(self):
        self.rodando = False

    def close(self):
        self.rodando = False


@pytest.fixture
def streams_falsos(monkeypatch):
    import sounddevice as sd

    StreamFalso.aberturas = []
    StreamFalso.recusa_mono = False
    monkeypatch.setattr(sd, "InputStream", StreamFalso)
    monkeypatch.setattr(sd, "OutputStream", StreamFalso)
    return StreamFalso


class FonteFalsa:
    """Fonte de mentira: entrega blocos quando o teste mandar."""

    def __init__(self, nome="fonte", sample_rate=1000, erro=None):
        self.nome = nome
        self.sample_rate = sample_rate
        self.erro = erro
        self.iniciada = False
        self.parada = False
        self.ao_receber = None

    def iniciar(self, ao_receber):
        if self.erro is not None:
            raise self.erro
        self.ao_receber = ao_receber
        self.iniciada = True

    def parar(self):
        self.parada = True

    def emitir(self, bloco):
        self.ao_receber(np.asarray(bloco, dtype=np.float32))


def test_ponte_abre_uma_saida_por_destino(streams_falsos):
    fonte = FonteFalsa()
    ponte = Ponte(fonte, [saida(0), saida(1)])
    ponte.iniciar()

    assert ponte.ativa is True
    assert fonte.iniciada is True
    assert len(ponte.saidas) == 2
    assert len(streams_falsos.aberturas) == 2  # a fonte falsa não abre stream


def test_ponte_nao_duplica_o_mesmo_destino(streams_falsos):
    assert len(Ponte(FonteFalsa(), [saida(4), saida(4)]).saidas) == 1


def test_ponte_sem_destino_e_erro(streams_falsos):
    with pytest.raises(RuntimeError, match="ao menos uma saída"):
        Ponte(FonteFalsa(), []).iniciar()


def test_ponte_fecha_as_saidas_se_a_fonte_falhar(streams_falsos):
    fonte = FonteFalsa(erro=RuntimeError("o Windows recusou"))
    ponte = Ponte(fonte, [saida(0)])

    with pytest.raises(RuntimeError, match="o Windows recusou"):
        ponte.iniciar()

    assert ponte.ativa is False
    assert ponte.saidas[0].stream is None


def test_ponte_entrega_o_audio_a_cada_saida(streams_falsos):
    fonte = FonteFalsa()
    ponte = Ponte(fonte, [saida(0), saida(1)])
    ponte.iniciar()

    fonte.emitir([0.5, 0.5, 0.5, 0.5])

    for escoadouro in ponte.saidas:
        assert len(escoadouro.fila) == 1
        assert escoadouro.fila[0].tolist() == pytest.approx([0.5] * 4)


def test_ponte_mede_o_nivel(streams_falsos):
    fonte = FonteFalsa()
    ponte = Ponte(fonte, [saida(0)])
    ponte.iniciar()

    fonte.emitir(np.full(10, 0.5, dtype=np.float32))
    assert ponte.nivel == pytest.approx(0.5, abs=1e-6)

    fonte.emitir(np.zeros(10, dtype=np.float32))
    assert ponte.nivel == pytest.approx(0.0)


def test_ponte_limita_a_latencia_descartando_o_bloco_mais_velho(streams_falsos):
    fonte = FonteFalsa()
    ponte = Ponte(fonte, [saida(0)], blocos=3)
    ponte.iniciar()

    for valor in (0.1, 0.2, 0.3, 0.4):
        fonte.emitir(np.full(2, valor, dtype=np.float32))

    fila = ponte.saidas[0].fila
    assert len(fila) == 3
    assert fila[0].tolist() == pytest.approx([0.2, 0.2])  # o 0.1 caiu fora


def test_parar_fecha_a_fonte_e_as_saidas(streams_falsos):
    fonte = FonteFalsa()
    ponte = Ponte(fonte, [saida(0), saida(1)])
    ponte.iniciar()
    ponte.parar()

    assert ponte.ativa is False
    assert fonte.parada is True
    assert all(s.stream is None for s in ponte.saidas)


# -- o escoadouro (o lado da saída) ------------------------------------
def escoadouro_pronto(streams_falsos, taxa=1000):
    ponte = Ponte(FonteFalsa(sample_rate=taxa), [saida(0, taxa=taxa)])
    ponte.iniciar()
    return ponte.saidas[0]


def test_escoadouro_entrega_o_audio_ao_callback(streams_falsos):
    escoadouro = escoadouro_pronto(streams_falsos)
    escoadouro.receber(np.full(4, 0.5, dtype=np.float32))

    buffer = np.zeros((4, 1), dtype=np.float32)
    escoadouro._callback(buffer, 4, None, None)

    assert buffer[:, 0].tolist() == pytest.approx([0.5] * 4)


def test_escoadouro_sem_audio_devolve_silencio(streams_falsos):
    escoadouro = escoadouro_pronto(streams_falsos)

    buffer = np.full((4, 1), 9.0, dtype=np.float32)
    escoadouro._callback(buffer, 4, None, None)

    assert buffer.sum() == 0.0


def test_escoadouro_guarda_o_que_sobrou_do_bloco(streams_falsos):
    escoadouro = escoadouro_pronto(streams_falsos)
    escoadouro.receber(np.array([0.1, 0.2, 0.3, 0.4], dtype=np.float32))

    buffer = np.zeros((2, 1), dtype=np.float32)
    escoadouro._callback(buffer, 2, None, None)

    assert buffer[:, 0].tolist() == pytest.approx([0.1, 0.2])
    assert escoadouro.restante.tolist() == pytest.approx([0.3, 0.4])


def test_escoadouro_reamostra_quando_a_saida_pede_outra_taxa(streams_falsos):
    escoadouro = escoadouro_pronto(streams_falsos, taxa=1000)
    escoadouro.taxa = 2000  # o driver só aceitou o dobro

    escoadouro.receber(np.zeros(100, dtype=np.float32))

    assert len(escoadouro.fila[0]) == 200


# -- a fonte que lê de um dispositivo ----------------------------------
def test_fonte_de_dispositivo_entrega_mono(streams_falsos):
    from yummi.audio.player import FonteDispositivo

    recebidos = []
    fonte = FonteDispositivo(saida(3, "Mixagem estéreo"))
    fonte.iniciar(recebidos.append)

    fonte._callback(np.array([[0.25], [0.75]], dtype=np.float32), 2, None, None)

    assert fonte.canais == 1
    assert recebidos[0].tolist() == pytest.approx([0.25, 0.75])


def test_fonte_de_dispositivo_mistura_estereo(streams_falsos):
    from yummi.audio.player import FonteDispositivo

    # A mixagem estéreo costuma recusar mono; a fonte tenta dois canais.
    streams_falsos.recusa_mono = True
    recebidos = []
    fonte = FonteDispositivo(saida(3, "Mixagem estéreo"))
    fonte.iniciar(recebidos.append)

    assert fonte.canais == 2
    fonte._callback(np.array([[1.0, 0.0], [0.5, 0.5]], dtype=np.float32), 2, None, None)
    assert recebidos[0].tolist() == pytest.approx([0.5, 0.5])


def test_fonte_de_dispositivo_sem_nenhum_canal_aceito(monkeypatch):
    import sounddevice as sd

    from yummi.audio.player import FonteDispositivo

    def recusar(**kwargs):
        raise RuntimeError("dispositivo ocupado")

    monkeypatch.setattr(sd, "InputStream", recusar)

    with pytest.raises(RuntimeError, match="Não consegui capturar"):
        FonteDispositivo(saida(3, "Mixagem estéreo")).iniciar(lambda bloco: None)
