"""A biblioteca de clipes — a parte "Soundpad" do Yummi.

Cada clipe é um arquivo de áudio dentro da pasta de dados, mais uma linha
num índice JSON. Guardar o índice separado dos arquivos deixa renomear um
clipe barato e sobreviver a um arquivo apagado por fora sem corromper nada.
"""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .audio.loader import EXTENSOES_SUPORTADAS, Audio, medir_duracao, salvar_wav

NOME_INDICE = "biblioteca.json"


@dataclass
class Clipe:
    """Um áudio salvo, pronto para disparar."""

    id: str
    nome: str
    arquivo: str
    texto: str = ""
    criado_em: str = ""
    duracao: float | None = None
    atalho: str | None = None

    def rotulo(self, posicao: int | None = None) -> str:
        """Linha como aparece na lista da interface."""
        numero = f"{posicao:>2}. " if posicao is not None else ""
        tempo = f"  [{formatar_tempo(self.duracao)}]" if self.duracao else ""
        return f"{numero}{self.nome}{tempo}"


def formatar_tempo(segundos: float | None) -> str:
    total = int(segundos or 0)
    return f"{total // 60:02d}:{total % 60:02d}"


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def apelido(texto: str, tamanho: int = 40) -> str:
    """Nome de arquivo seguro a partir de um texto qualquer."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    limpo = re.sub(r"[^a-zA-Z0-9]+", "-", sem_acento).strip("-").lower()
    return (limpo or "clipe")[:tamanho]


def resumir(texto: str, tamanho: int = 42) -> str:
    """Primeira linha do texto, encurtada, para virar nome do clipe."""
    linha = " ".join(texto.split())
    if len(linha) <= tamanho:
        return linha or "Sem título"
    return linha[: tamanho - 1].rstrip() + "…"


@dataclass
class Biblioteca:
    """Coleção de clipes guardada numa pasta."""

    pasta: Path
    clipes: list[Clipe] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.pasta = Path(self.pasta)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.carregar()

    # -- persistência --------------------------------------------------
    @property
    def indice(self) -> Path:
        return self.pasta / NOME_INDICE

    def carregar(self) -> None:
        try:
            dados = json.loads(self.indice.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            dados = []

        clipes = []
        for item in dados if isinstance(dados, list) else []:
            if not isinstance(item, dict) or "arquivo" not in item:
                continue
            campos = {c: item.get(c) for c in Clipe.__dataclass_fields__ if c in item}
            campos.setdefault("id", uuid.uuid4().hex[:12])
            campos.setdefault("nome", campos["arquivo"])
            clipe = Clipe(**campos)
            # Um clipe cujo arquivo sumiu (apagado por fora) é descartado
            # em silêncio, em vez de virar um botão que não toca nada.
            if self.caminho(clipe).exists():
                clipes.append(clipe)

        self.clipes = clipes

    def salvar(self) -> None:
        try:
            self.indice.write_text(
                json.dumps([asdict(c) for c in self.clipes], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError:
            pass

    # -- consulta ------------------------------------------------------
    def caminho(self, clipe: Clipe) -> Path:
        return self.pasta / clipe.arquivo

    def obter(self, identificador: str) -> Clipe | None:
        return next((c for c in self.clipes if c.id == identificador), None)

    def __len__(self) -> int:
        return len(self.clipes)

    def __iter__(self):
        return iter(self.clipes)

    # -- escrita -------------------------------------------------------
    def _nome_de_arquivo_livre(self, base: str, extensao: str) -> str:
        candidato = f"{base}{extensao}"
        contador = 2
        while (self.pasta / candidato).exists():
            candidato = f"{base}-{contador}{extensao}"
            contador += 1
        return candidato

    def adicionar_audio(self, audio: Audio, nome: str, texto: str = "") -> Clipe:
        """Salva um áudio recém-sintetizado como clipe."""
        arquivo = self._nome_de_arquivo_livre(apelido(nome), ".wav")
        salvar_wav(self.pasta / arquivo, audio)

        clipe = Clipe(
            id=uuid.uuid4().hex[:12],
            nome=nome.strip() or arquivo,
            arquivo=arquivo,
            texto=texto,
            criado_em=_agora(),
            duracao=round(audio.duracao, 2),
        )
        self.clipes.append(clipe)
        self.salvar()
        return clipe

    def importar(self, origem: Path | str, nome: str | None = None) -> Clipe:
        """Copia um arquivo de áudio existente para dentro da biblioteca."""
        origem = Path(origem)
        if not origem.is_file():
            raise FileNotFoundError(f"Arquivo não encontrado: {origem}")

        extensao = origem.suffix.lower()
        if extensao not in EXTENSOES_SUPORTADAS:
            raise ValueError(
                f"Formato {extensao or '(sem extensão)'} não suportado. "
                f"Use um destes: {', '.join(EXTENSOES_SUPORTADAS)}"
            )

        arquivo = self._nome_de_arquivo_livre(apelido(origem.stem), extensao)
        shutil.copy2(origem, self.pasta / arquivo)

        clipe = Clipe(
            id=uuid.uuid4().hex[:12],
            nome=(nome or origem.stem).strip() or arquivo,
            arquivo=arquivo,
            criado_em=_agora(),
            duracao=medir_duracao(self.pasta / arquivo),
        )
        self.clipes.append(clipe)
        self.salvar()
        return clipe

    def renomear(self, identificador: str, nome: str) -> Clipe | None:
        clipe = self.obter(identificador)
        if clipe is None or not nome.strip():
            return None

        clipe.nome = nome.strip()
        self.salvar()
        return clipe

    def remover(self, identificador: str) -> bool:
        """Tira o clipe do índice e apaga o arquivo de áudio."""
        clipe = self.obter(identificador)
        if clipe is None:
            return False

        try:
            self.caminho(clipe).unlink(missing_ok=True)
        except OSError:
            pass

        self.clipes = [c for c in self.clipes if c.id != identificador]
        self.salvar()
        return True

    def mover(self, identificador: str, deslocamento: int) -> bool:
        """Reordena a lista (a ordem é a ordem dos atalhos numéricos)."""
        clipe = self.obter(identificador)
        if clipe is None:
            return False

        atual = self.clipes.index(clipe)
        novo = max(0, min(atual + deslocamento, len(self.clipes) - 1))
        if novo == atual:
            return False

        self.clipes.insert(novo, self.clipes.pop(atual))
        self.salvar()
        return True
