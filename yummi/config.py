"""Preferências do usuário, salvas em JSON.

Os dispositivos de áudio são guardados **pelo nome**, não pelo índice: o
índice do PortAudio muda quando você pluga um fone ou instala um driver, e
era isso que fazia a seleção "pular" de dispositivo entre execuções.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import paths

PADROES: dict[str, Any] = {
    # Saída que vira o seu microfone nos outros apps (um cabo virtual).
    "saida_voz": None,
    # Saída em que você se ouve (fone, caixa de som).
    "saida_monitor": None,
    # Ordem em que os motores de síntese são tentados.
    "motores": ["edge", "google"],
    # Voz do edge-tts. `python -m edge_tts --list-voices` mostra todas.
    "voz_edge": "pt-BR-FranciscaNeural",
    # Idioma do gTTS, usado quando o edge-tts não responde.
    "idioma_gtts": "pt-br",
    # Pasta da aba ARQUIVOS: onde ficam os MP3 que você toca no microfone.
    "pasta_audio": None,
    # Entrada capturada pela aba PONTE (o retorno do cabo, a mixagem estéreo).
    "fonte_ponte": None,
    # Atalhos globais ainda não são ligados por padrão (veja yummi/hotkeys.py).
    "atalhos_globais": False,
    "geometria": None,
}


@dataclass
class Config:
    """Um dicionário de preferências que sabe se salvar."""

    caminho: Path
    valores: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def carregar(cls, caminho: Path | None = None) -> Config:
        caminho = caminho or paths.arquivo_config()
        valores = dict(PADROES)

        try:
            lido = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # Arquivo ausente ou corrompido: seguimos com os padrões em vez de
            # explodir na cara de quem só queria abrir o programa.
            lido = {}

        if isinstance(lido, dict):
            valores.update({c: v for c, v in lido.items() if c in PADROES})

        return cls(caminho=caminho, valores=valores)

    def __getitem__(self, chave: str) -> Any:
        return self.valores.get(chave, PADROES.get(chave))

    def __setitem__(self, chave: str, valor: Any) -> None:
        self.valores[chave] = valor

    def salvar(self) -> None:
        try:
            self.caminho.parent.mkdir(parents=True, exist_ok=True)
            self.caminho.write_text(
                json.dumps(self.valores, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            # Não conseguir salvar preferência nunca deve derrubar o app.
            pass
