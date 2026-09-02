import pytest

from yummi.audio.devices import (
    Dispositivo,
    destinos_seguros,
    eh_cabo_virtual,
    eh_mix_do_sistema,
    encontrar_por_nome,
    escolher_fonte,
    escolher_saida_monitor,
    escolher_saida_voz,
    tem_cabo_virtual,
)


def dispositivo(indice, nome, hostapi="Windows WASAPI"):
    return Dispositivo(indice=indice, nome=nome, hostapi=hostapi)


CENARIO = [
    dispositivo(0, "Alto-falantes (Realtek)", "MME"),
    dispositivo(1, "CABLE Input (VB-Audio Virtual Cable)", "Windows DirectSound"),
    dispositivo(2, "Fone de ouvido (2- USB Audio)", "Windows WASAPI"),
    dispositivo(3, "CABLE Input (VB-Audio Virtual Cable)", "Windows WASAPI"),
]


@pytest.mark.parametrize(
    "nome",
    [
        "CABLE Input (VB-Audio Virtual Cable)",
        "VoiceMeeter Input (VB-Audio VoiceMeeter VAIO)",
        "Line 1 (Virtual Audio Cable)",
    ],
)
def test_reconhece_cabos_virtuais(nome):
    assert eh_cabo_virtual(nome)


@pytest.mark.parametrize(
    "nome",
    ["Alto-falantes (Realtek High Definition Audio)", "Fone de ouvido", "HDMI Output"],
)
def test_nao_confunde_saida_real_com_cabo(nome):
    assert not eh_cabo_virtual(nome)


def test_saida_de_voz_prefere_o_cabo_na_melhor_api():
    escolhido = escolher_saida_voz(CENARIO)
    assert escolhido is not None
    assert escolhido.indice == 3  # o CABLE via WASAPI, não o via DirectSound


def test_sem_cabo_nao_ha_saida_de_voz():
    assert escolher_saida_voz([dispositivo(0, "Alto-falantes")]) is None


def test_monitor_nunca_e_o_cabo():
    monitor = escolher_saida_monitor(CENARIO)
    assert monitor is not None
    assert not monitor.cabo_virtual
    assert monitor.indice == 2  # o fone WASAPI ganha do Realtek em MME


def test_monitor_evita_o_dispositivo_ja_usado_pela_voz():
    saidas = [dispositivo(0, "Fone", "MME"), dispositivo(1, "Caixa", "MME")]
    monitor = escolher_saida_monitor(saidas, evitar=saidas[0])
    assert monitor is not None and monitor.indice == 1


def test_monitor_devolve_nada_quando_so_existe_cabo():
    assert escolher_saida_monitor([dispositivo(0, "CABLE Input")]) is None


def test_encontrar_por_nome_ignora_o_indice_antigo():
    # É o caso real: o cabo virou índice 7 depois de plugar um fone.
    salvos = [dispositivo(7, "CABLE Input (VB-Audio Virtual Cable)")]
    achado = encontrar_por_nome(salvos, "CABLE Input (VB-Audio Virtual Cable)")
    assert achado is not None and achado.indice == 7


def test_encontrar_por_nome_aceita_diferenca_de_caixa():
    achado = encontrar_por_nome(CENARIO, "fone de ouvido (2- usb audio)")
    assert achado is not None and achado.indice == 2


@pytest.mark.parametrize("nome", [None, "", "Dispositivo Que Sumiu"])
def test_encontrar_por_nome_sem_resultado(nome):
    assert encontrar_por_nome(CENARIO, nome) is None


def test_tem_cabo_virtual():
    assert tem_cabo_virtual(CENARIO)
    assert not tem_cabo_virtual([dispositivo(0, "Alto-falantes")])


def test_rotulo_marca_o_cabo():
    assert "cabo virtual" in CENARIO[3].rotulo()
    assert "cabo virtual" not in CENARIO[0].rotulo()


def test_monitor_prefere_a_saida_padrao_do_sistema():
    saidas = [
        dispositivo(0, "2D HD LG TV", "Windows WASAPI"),
        Dispositivo(indice=1, nome="Alto-falantes", hostapi="Windows WASAPI", padrao=True),
    ]
    monitor = escolher_saida_monitor(saidas)
    assert monitor is not None and monitor.nome == "Alto-falantes"


def test_padrao_do_sistema_nao_vence_se_for_o_cabo():
    saidas = [
        Dispositivo(indice=0, nome="CABLE Input", hostapi="Windows WASAPI", padrao=True),
        dispositivo(1, "Fone", "MME"),
    ]
    monitor = escolher_saida_monitor(saidas)
    assert monitor is not None and monitor.nome == "Fone"


def test_rotulo_marca_a_saida_padrao():
    padrao = Dispositivo(indice=0, nome="Alto-falantes", hostapi="MME", padrao=True)
    assert "padrão" in padrao.rotulo()


def test_monitor_troca_a_versao_mme_do_padrao_pela_wasapi():
    # É o caso real do Windows: o PortAudio aponta como padrão a entrada MME,
    # cujo nome vem cortado em 31 caracteres.
    saidas = [
        Dispositivo(
            indice=3,
            nome="Alto-falantes (Realtek(R) Audio",
            hostapi="MME",
            padrao=True,
        ),
        dispositivo(11, "Alto-falantes (Realtek(R) Audio)", "Windows WASAPI"),
        dispositivo(10, "2D HD LG TV", "Windows WASAPI"),
    ]
    monitor = escolher_saida_monitor(saidas)
    assert monitor is not None and monitor.indice == 11


def test_monitor_nao_pula_para_outro_aparelho_com_api_melhor():
    saidas = [
        Dispositivo(indice=0, nome="Fone USB", hostapi="MME", padrao=True),
        dispositivo(1, "TV HDMI", "Windows WASAPI"),
    ]
    monitor = escolher_saida_monitor(saidas)
    assert monitor is not None and monitor.nome == "Fone USB"


def entrada(indice, nome, hostapi="Windows WASAPI"):
    return Dispositivo(indice=indice, nome=nome, hostapi=hostapi)


def test_fonte_prefere_o_retorno_do_cabo_virtual():
    entradas = [
        entrada(0, "Grupo de microfones (Realtek)"),
        entrada(1, "Mixagem estéreo (Realtek HD Audio Stereo input)"),
        entrada(2, "CABLE Output (VB-Audio Virtual Cable)"),
    ]
    escolhida = escolher_fonte(entradas)
    assert escolhida is not None and escolhida.indice == 2


def test_fonte_cai_para_a_mixagem_estereo():
    entradas = [
        entrada(0, "Grupo de microfones (Realtek)"),
        entrada(1, "Mixagem estéreo (Realtek HD Audio Stereo input)"),
    ]
    escolhida = escolher_fonte(entradas)
    assert escolhida is not None and escolhida.indice == 1


def test_fonte_nunca_escolhe_o_microfone_sozinha():
    assert escolher_fonte([entrada(0, "Grupo de microfones (Realtek)")]) is None


@pytest.mark.parametrize(
    "nome", ["Mixagem estéreo (Realtek)", "Stereo Mix", "What U Hear", "Speakers (loopback)"]
)
def test_reconhece_mix_do_sistema(nome):
    assert eh_mix_do_sistema(nome)


def test_microfone_nao_e_mix_do_sistema():
    assert not eh_mix_do_sistema("Grupo de microfones (Realtek(R) Audio)")


def test_ponte_recusa_devolver_para_o_outro_lado_do_mesmo_cabo():
    # CABLE Output -> CABLE Input é um laço que nunca para.
    origem = entrada(2, "CABLE Output (VB-Audio Virtual Cable)")
    cabo = dispositivo(1, "CABLE Input (VB-Audio Virtual Cable)")
    fone = dispositivo(3, "Fone de ouvido")

    usados, motivos = destinos_seguros(origem, [cabo, fone])

    assert [d.nome for d in usados] == ["Fone de ouvido"]
    assert "outro lado" in motivos[0]


def test_mixagem_estereo_nao_volta_para_o_alto_falante():
    # O alto-falante já é capturado pela própria mixagem: microfonia na certa.
    origem = entrada(1, "Mixagem estéreo (Realtek)")
    cabo = dispositivo(2, "CABLE Input (VB-Audio Virtual Cable)")
    fone = dispositivo(3, "Alto-falantes (Realtek)")

    usados, motivos = destinos_seguros(origem, [cabo, fone])

    assert [d.nome for d in usados] == ["CABLE Input (VB-Audio Virtual Cable)"]
    assert "já captura" in motivos[0]


def test_retorno_do_cabo_pode_ir_para_o_fone():
    origem = entrada(2, "CABLE Output (VB-Audio Virtual Cable)")
    fone = dispositivo(3, "Alto-falantes (Realtek)")

    usados, motivos = destinos_seguros(origem, [fone])

    assert usados == [fone]
    assert motivos == []
