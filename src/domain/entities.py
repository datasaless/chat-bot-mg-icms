"""
src/domain/entities.py
Entidades e objetos de valor do domínio do chatbot.

Não dependem de nenhuma tecnologia de infraestrutura (Chroma, Groq, Streamlit).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Role(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


@dataclass(frozen=True)
class ChatMessage:
    """Uma mensagem trocada entre usuário e chatbot."""
    role: Role
    content: str


class SourceType(str, Enum):
    """Natureza da fonte de um chunk.

    LEGISLACAO tem precedência sobre GERAL na recuperação: a lei é a base
    normativa do domínio, enquanto os documentos de produto (Uai Sô, regras
    de negócio) são derivados dela.
    """
    LEGISLACAO = "legislacao"
    GERAL = "geral"


@dataclass(frozen=True)
class DocumentChunk:
    """Um pedaço de texto indexado, pronto para ser recuperado pelo RAG."""
    id: str
    text: str
    source_title: str
    source_path: str
    source_type: SourceType = SourceType.GERAL
    # Rótulo canônico do dispositivo de origem ("Art. 2º", "ANEXO III"), usado
    # para casar remissões na recuperação. Vazio em docs que não são lei.
    dispositivo: str = ""

    @property
    def is_legislation(self) -> bool:
        return self.source_type is SourceType.LEGISLACAO


@dataclass(frozen=True)
class RetrievedChunk:
    """Um DocumentChunk recuperado para uma pergunta, com seu score de similaridade.

    `score` é o score efetivo usado para ordenar/filtrar (já com o bônus de
    legislação aplicado, quando houver); `raw_score` preserva a similaridade
    original vinda do banco vetorial, para depuração e exibição honesta.
    """
    chunk: DocumentChunk
    score: float
    raw_score: float | None = None

    @property
    def similarity(self) -> float:
        return self.raw_score if self.raw_score is not None else self.score

    def with_score(self, score: float) -> "RetrievedChunk":
        return RetrievedChunk(chunk=self.chunk, score=score, raw_score=self.similarity)


@dataclass(frozen=True)
class Source:
    """Referência de fonte exibida ao usuário junto da resposta."""
    title: str
    path: str
    snippet: str
    relevance_score: float = 0.0

@dataclass(frozen=True)
class ChatAnswer:
    """Resposta final do chatbot, já pronta para exibição na interface."""
    text: str
    sources: list[Source] = field(default_factory=list)
    context_found: bool = True
