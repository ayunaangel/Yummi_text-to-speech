"""Decodificação e transformação de áudio.

Tudo aqui trabalha com um único formato interno: ``float32`` mono, entre
-1.0 e 1.0. A versão anterior do Yummi passava por dois arquivos temporários
e pelo ffmpeg para chegar nesse mesmo ponto; aqui o MP3 é decodificado
direto da memória pela libsndfile, que vem junto do ``soundfile``.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Formatos que a libsndfile lê e que fazem sentido numa soundboard.
EXTENSOES_SUPORTADAS = (".wav", ".mp3", ".ogg", ".flac", ".opus", ".aiff")


@dataclass(frozen=True)
class Audio:
    """Um trecho de áudio pronto para tocar."""

    dados: np.ndarray
    sample_rate: int

    @property
    def duracao(self) -> float:
        """Duração em segundos."""
        if self.sample_rate <= 0:
            return 0.0
        return len(self.dados) / self.sample_rate

    def __len__(self) -> int:
        return len(self.dados)


def para_mono(dados: np.ndarray) -> np.ndarray:
    """Reduz qualquer número de canais a um só."""
    array = np.asarray(dados, dtype=np.float32)
    if array.ndim == 1:
        return array
    return array.mean(axis=1, dtype=np.float32)


def normalizar(dados: np.ndarray, pico: float = 0.9) -> np.ndarray:
    """Iguala o volume de clipes vindos de fontes diferentes.

    Sem isso, um MP3 importado da internet sai muito mais alto (ou mais
    baixo) que a fala gerada pelo próprio Yummi — e não existe mais slider
    de volume para corrigir na mão.
    """
    array = np.asarray(dados, dtype=np.float32)
    if array.size == 0:
        return array

    maior = float(np.max(np.abs(array)))
    if maior <= 1e-6:
        return array
    return (array * (pico / maior)).astype(np.float32)


def reamostrar(dados: np.ndarray, origem: int, destino: int) -> np.ndarray:
    """Converte a taxa de amostragem por interpolação linear.

    É o suficiente para fala e não custa uma dependência a mais: cada saída
    de áudio (o cabo virtual e o seu fone) costuma pedir uma taxa diferente,
    e abrir o stream numa taxa que o driver não aceita é justamente o erro
    que derrubava a reprodução na versão antiga.
    """
    array = np.asarray(dados, dtype=np.float32)
    if origem == destino or array.size == 0 or origem <= 0 or destino <= 0:
        return array

    amostras = int(round(len(array) * destino / origem))
    if amostras <= 0:
        return np.zeros(0, dtype=np.float32)

    # Posições das novas amostras na escala de tempo das antigas.
    posicoes = np.linspace(0, len(array) - 1, amostras, dtype=np.float64)
    return np.interp(posicoes, np.arange(len(array)), array).astype(np.float32)


def carregar(fonte: Path | str | bytes) -> Audio:
    """Lê um arquivo (ou bytes em memória) e devolve áudio mono normalizado."""
    import soundfile as sf  # importado aqui para o app abrir mais rápido

    alvo: object = io.BytesIO(fonte) if isinstance(fonte, bytes) else str(fonte)
    dados, sample_rate = sf.read(alvo, dtype="float32", always_2d=False)
    return Audio(dados=normalizar(para_mono(dados)), sample_rate=int(sample_rate))


def salvar_wav(caminho: Path | str, audio: Audio) -> Path:
    """Grava o áudio como WAV PCM 16 bits."""
    import soundfile as sf

    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(caminho), audio.dados, audio.sample_rate, subtype="PCM_16")
    return caminho


def medir_duracao(caminho: Path | str) -> float | None:
    """Duração de um arquivo sem carregá-lo inteiro. ``None`` se não der."""
    try:
        import soundfile as sf

        info = sf.info(str(caminho))
        return float(info.duration)
    except Exception:
        return None
