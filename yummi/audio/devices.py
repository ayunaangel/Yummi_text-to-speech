"""Descoberta e escolha de dispositivos de áudio.

A lógica de escolha é separada da consulta ao PortAudio de propósito: assim
ela pode ser testada com listas inventadas, sem placa de som e sem servidor
gráfico.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

# Nomes usados pelos cabos virtuais mais comuns no Windows. Quem instala um
# desses ganha um "microfone" que na verdade é a saída do Yummi.
PADROES_CABO = (
    "cable input",
    "cable-a input",
    "cable-b input",
    "vb-audio",
    "voicemeeter input",
    "voicemeeter aux input",
    "voicemeeter vaio3",
    "virtual audio cable",
    "virtual cable",
    "line 1",
)

# Entradas que carregam o som do sistema inteiro, e não uma voz. Mandar isso
# de volta para o alto-falante é microfonia na certa — veja `destinos_seguros`.
PADROES_MIX_DO_SISTEMA = (
    "mixagem estéreo",
    "mixagem estereo",
    "stereo mix",
    "what u hear",
    "wave out mix",
    "loopback",
)

# Ordem de preferência das APIs de áudio do Windows. WDM-KS fica fora porque
# toma o dispositivo em modo exclusivo e falha com frequência.
HOSTAPIS_PREFERIDAS = ("Windows WASAPI", "Windows DirectSound", "MME", "ALSA", "Core Audio")


@dataclass(frozen=True)
class Dispositivo:
    """Um dispositivo de áudio disponível — entrada ou saída."""

    indice: int
    nome: str
    hostapi: str
    sample_rate: int = 48000
    padrao: bool = False

    @property
    def cabo_virtual(self) -> bool:
        return eh_cabo_virtual(self.nome)

    @property
    def mix_do_sistema(self) -> bool:
        return eh_mix_do_sistema(self.nome)

    def rotulo(self) -> str:
        marcas = []
        if self.cabo_virtual:
            marcas.append("cabo virtual")
        if self.padrao:
            marcas.append("padrão")
        sufixo = "  ~" + " · ".join(marcas) + "~" if marcas else ""
        return f"{self.nome} ({self.hostapi}){sufixo}"


def eh_cabo_virtual(nome: str) -> bool:
    """Diz se o nome do dispositivo parece ser um cabo de áudio virtual."""
    minusculo = nome.lower()
    return any(padrao in minusculo for padrao in PADROES_CABO)


def eh_mix_do_sistema(nome: str) -> bool:
    """Diz se a entrada captura tudo que sai pelos alto-falantes."""
    minusculo = nome.lower()
    return any(padrao in minusculo for padrao in PADROES_MIX_DO_SISTEMA)


def _listar(saida: bool) -> list[Dispositivo]:
    import sounddevice as sd  # importado aqui: abrir o PortAudio custa caro

    campo = "max_output_channels" if saida else "max_input_channels"
    hostapis = sd.query_hostapis()
    try:
        indice_padrao = int(sd.default.device[1 if saida else 0])
    except Exception:
        indice_padrao = -1

    achados = []
    for indice, info in enumerate(sd.query_devices()):
        if info[campo] <= 0:
            continue
        achados.append(
            Dispositivo(
                indice=indice,
                nome=str(info["name"]).strip(),
                hostapi=str(hostapis[info["hostapi"]]["name"]),
                sample_rate=int(info["default_samplerate"] or 48000),
                padrao=indice == indice_padrao,
            )
        )
    return achados


def listar_saidas() -> list[Dispositivo]:
    """Todas as saídas de áudio (onde o Yummi pode tocar)."""
    return _listar(saida=True)


def listar_entradas() -> list[Dispositivo]:
    """Todas as entradas de áudio (o que a ponte pode capturar)."""
    return _listar(saida=False)


def _mesmo_aparelho(um: str, outro: str) -> bool:
    """Diz se dois nomes se referem ao mesmo aparelho.

    A API MME corta o nome em 31 caracteres, então o mesmo alto-falante
    aparece escrito de um jeito em cada API de áudio.
    """
    a, b = um.lower().strip(), outro.lower().strip()
    return a.startswith(b) or b.startswith(a)


def _peso_hostapi(dispositivo: Dispositivo) -> int:
    try:
        return HOSTAPIS_PREFERIDAS.index(dispositivo.hostapi)
    except ValueError:
        return len(HOSTAPIS_PREFERIDAS)


def escolher_saida_voz(dispositivos: Sequence[Dispositivo]) -> Dispositivo | None:
    """O melhor candidato para "virar microfone": um cabo virtual."""
    cabos = [d for d in dispositivos if d.cabo_virtual]
    if not cabos:
        return None
    return min(cabos, key=_peso_hostapi)


def escolher_saida_monitor(
    dispositivos: Sequence[Dispositivo],
    evitar: Dispositivo | None = None,
) -> Dispositivo | None:
    """O melhor candidato para você se ouvir: uma saída real, não o cabo."""
    reais = [
        d
        for d in dispositivos
        if not d.cabo_virtual and (evitar is None or d.indice != evitar.indice)
    ]
    if not reais:
        return None

    # A saída padrão do sistema ganha de qualquer outra: é onde a pessoa já
    # estava ouvindo tudo antes de abrir o Yummi. Mas o PortAudio costuma
    # apontar a versão MME dela, então pegamos o mesmo aparelho na melhor API.
    padrao = next((d for d in reais if d.padrao), None)
    if padrao is not None:
        familia = [d for d in reais if _mesmo_aparelho(d.nome, padrao.nome)]
        return min(familia, key=_peso_hostapi)

    return min(reais, key=_peso_hostapi)


def encontrar_por_nome(
    dispositivos: Iterable[Dispositivo],
    nome: str | None,
) -> Dispositivo | None:
    """Reencontra um dispositivo salvo na configuração.

    Compara por nome porque o índice do PortAudio muda entre execuções.
    """
    if not nome:
        return None

    lista = list(dispositivos)
    for dispositivo in lista:
        if dispositivo.nome == nome:
            return dispositivo

    alvo = nome.lower()
    for dispositivo in lista:
        if dispositivo.nome.lower() == alvo:
            return dispositivo
    return None


def tem_cabo_virtual(dispositivos: Iterable[Dispositivo]) -> bool:
    """Se não houver nenhum, o Yummi não consegue falar no microfone."""
    return any(d.cabo_virtual for d in dispositivos)


def escolher_fonte(entradas: Sequence[Dispositivo]) -> Dispositivo | None:
    """A melhor entrada para a ponte capturar.

    Primeiro o retorno de um cabo virtual (é para lá que se aponta o Brave ou
    o Spotify), depois a mixagem estéreo. Microfone nunca: ninguém liga uma
    ponte para mandar o próprio microfone de volta.
    """
    cabos = [d for d in entradas if d.cabo_virtual]
    if cabos:
        return min(cabos, key=_peso_hostapi)

    mixes = [d for d in entradas if d.mix_do_sistema]
    if mixes:
        return min(mixes, key=_peso_hostapi)
    return None


def _familia_de_cabo(nome: str) -> str:
    """Nome do aparelho sem o lado, para reconhecer as duas pontas do cabo.

    "CABLE Input" e "CABLE Output" são o mesmo cabo virtual: mandar um para o
    outro é um laço que só para quando o programa fecha.
    """
    limpo = nome.lower().replace(" input", " ").replace(" output", " ")
    return " ".join(limpo.split())


def destinos_seguros(
    origem: Dispositivo | None,
    destinos: Sequence[Dispositivo],
) -> tuple[list[Dispositivo], list[str]]:
    """Filtra as saídas que fariam a ponte se realimentar.

    Devolve as que sobraram e o motivo de cada descarte, para a interface
    poder explicar por que aquela saída ficou de fora. Origem ``None`` é a
    captura por janela: ela pega o áudio de um processo, e não o que sai no
    dispositivo, então não existe laço possível.
    """
    if origem is None:
        return list(destinos), []

    usados: list[Dispositivo] = []
    motivos: list[str] = []

    for destino in destinos:
        if _familia_de_cabo(destino.nome) == _familia_de_cabo(origem.nome):
            motivos.append(f"{destino.nome} é o outro lado da própria origem")
        elif origem.mix_do_sistema and not destino.cabo_virtual:
            motivos.append(f"a origem já captura o que sai em {destino.nome}")
        else:
            usados.append(destino)

    return usados, motivos
