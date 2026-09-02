"""Testes da janela — pulados onde não existe servidor gráfico (CI Linux)."""

import threading
import time
import tkinter as tk

import pytest


@pytest.fixture(scope="session")
def raiz_tk():
    """Uma única raiz Tk para a sessão inteira.

    Criar um segundo ``tk.Tk()`` no mesmo processo depois de destruir o
    primeiro falha de vez em quando com "Can't find a usable init.tcl" —
    o Tcl já se finalizou. Uma raiz só, e cada teste ganha um ``Toplevel``.
    """
    try:
        raiz = tk.Tk()
    except tk.TclError as erro:
        pytest.skip(f"Tk indisponível: {erro}")

    raiz.withdraw()
    yield raiz
    try:
        raiz.destroy()
    except tk.TclError:
        pass


@pytest.fixture
def janela(raiz_tk, tmp_path, monkeypatch):
    monkeypatch.setenv("YUMMI_HOME", str(tmp_path / "casa"))

    from yummi.ui.app import JanelaYummi

    topo = tk.Toplevel(raiz_tk)
    # Escondida: rodar a suíte não deve ficar piscando janela na tela.
    topo.withdraw()

    app = JanelaYummi(topo)
    topo.update()
    yield app
    try:
        app.fechar()
    except tk.TclError:
        pass


def bombear(app, condicao, segundos=2.0):
    """Roda o laço de eventos até a condição valer (ou o tempo acabar)."""
    limite = time.time() + segundos
    while time.time() < limite:
        app.raiz.update()
        if condicao():
            return True
        time.sleep(0.02)
    return False


def test_retorno_de_thread_chega_na_interface(janela):
    # Regressão: `raiz.after` chamado de uma thread de trabalho levanta
    # RuntimeError e o retorno da síntese sumia sem deixar rastro.
    recebido = []
    threading.Thread(target=lambda: janela._na_ui(recebido.append, "oi"), daemon=True).start()

    assert bombear(janela, lambda: recebido) is True
    assert recebido == ["oi"]


def test_retorno_com_defeito_nao_mata_a_fila(janela):
    def explodir():
        raise ValueError("boom")

    seguintes = []
    janela._na_ui(explodir)
    janela._na_ui(seguintes.append, "ainda funciono")

    assert bombear(janela, lambda: seguintes) is True
    assert "boom" in janela.status.get()


def test_abre_com_as_duas_listas_vazias(janela):
    assert "vazia" in janela.lista.get(0)
    assert "pasta" in janela.lista_arquivos.get(0)


def test_botoes_de_item_comecam_desligados(janela):
    assert janela.botao_tocar.ligado is False
    assert janela.botao_remover.ligado is False
    assert janela.botao_tocar_arquivo.ligado is False
    assert janela.botao_parar.ligado is False


def test_linha_de_dica_nao_conta_como_selecao(janela):
    janela.lista.selection_set(0)
    janela._atualizar_botoes()

    assert janela._clipe_selecionado() is None
    assert janela.botao_remover.ligado is False


def test_falar_sem_texto_avisa_e_nao_trava(janela):
    janela.caixa_texto.delete("1.0", tk.END)
    janela.falar()

    assert "Escreva" in janela.status.get()
    assert janela.trabalhando is False


def test_pasta_de_audios_aparece_na_lista(janela, tmp_path):
    import wave

    pasta = tmp_path / "sons"
    pasta.mkdir()
    with wave.open(str(pasta / "beep.wav"), "wb") as arquivo:
        arquivo.setnchannels(1)
        arquivo.setsampwidth(2)
        arquivo.setframerate(8000)
        arquivo.writeframes(b"\x00\x00" * 800)

    janela.config["pasta_audio"] = str(pasta)
    janela.atualizar_arquivos()

    assert len(janela.arquivos) == 1
    assert "beep.wav" in janela.lista_arquivos.get(0)

    janela.lista_arquivos.selection_set(0)
    janela._atualizar_botoes()
    assert janela.botao_tocar_arquivo.ligado is True
    assert janela.botao_guardar_arquivo.ligado is True


def test_ponte_comeca_desligada(janela):
    assert janela.ponte is None
    assert janela.botao_ponte.rotulo["text"] == "LIGAR A PONTE"


def test_ponte_sem_origem_avisa_em_vez_de_ligar(janela):
    janela.combo_fonte.current(0)  # — sem saída —
    janela._fonte_escolhida()

    assert "Escolha uma origem" in janela.rotulo_ponte["text"]

    janela.alternar_ponte()
    assert janela.ponte is None
    assert "Escolha o que capturar" in janela.status.get()


def test_medidor_de_nivel_desenha_a_escala(janela):
    vazio = janela._texto_nivel(0.0)
    cheio = janela._texto_nivel(1.0)

    assert vazio.count("█") == 0
    assert cheio.count("█") == len(cheio)
    # -30 dB cai no meio da escala de 60 dB.
    assert 0 < janela._texto_nivel(0.0316).count("█") < len(cheio)


def montar_origens(app, janelas=(), entradas=()):
    """Coloca uma lista de origens conhecida na aba PONTE."""
    app.janelas = list(janelas)
    app.entradas = list(entradas)
    app.combo_fonte["values"] = (
        ["— sem origem —"]
        + [f"JANELA · {j.rotulo()}" for j in app.janelas]
        + [f"ENTRADA · {d.rotulo()}" for d in app.entradas]
    )


def test_janela_escolhida_vira_origem_da_ponte(janela):
    from yummi.audio.devices import Dispositivo
    from yummi.audio.loopback import Janela

    alvo = Janela(pid=4242, titulo="YouTube", programa="brave.exe")
    entrada = Dispositivo(indice=9, nome="Mixagem estéreo", hostapi="Windows WDM-KS")
    montar_origens(janela, [alvo], [entrada])

    janela.combo_fonte.current(1)
    escolhida = janela._origem_escolhida()

    assert isinstance(escolhida, Janela)
    assert escolhida.pid == 4242
    # Captura por processo não pega o que sai no alto-falante: não há laço,
    # então nenhuma saída é descartada.
    assert janela._dispositivo_de_origem() is None


def test_entrada_depois_das_janelas_ainda_e_dispositivo(janela):
    from yummi.audio.devices import Dispositivo
    from yummi.audio.loopback import Janela

    alvo = Janela(pid=1, titulo="a", programa="brave.exe")
    entrada = Dispositivo(indice=9, nome="Mixagem estéreo", hostapi="Windows WDM-KS")
    montar_origens(janela, [alvo], [entrada])

    janela.combo_fonte.current(2)

    assert janela._dispositivo_de_origem() is entrada


def test_janela_e_lembrada_pelo_programa_e_nao_pelo_pid(janela):
    from yummi.audio.loopback import Janela

    montar_origens(janela, [Janela(pid=111, titulo="antes", programa="brave.exe")])
    janela.combo_fonte.current(1)
    janela._fonte_escolhida()

    assert janela.config["fonte_ponte"] == "janela:brave.exe"

    # O Brave fechou e abriu de novo: PID novo, título novo, mesmo programa.
    montar_origens(janela, [Janela(pid=999, titulo="depois", programa="brave.exe")])

    assert janela._posicao_da_origem_salva() == 1
