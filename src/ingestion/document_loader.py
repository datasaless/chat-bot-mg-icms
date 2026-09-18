"""
src/ingestion/document_loader.py
Lê os documentos-fonte (Markdown/texto) que compõem a base de conhecimento
do RAG. Não sabe nada sobre chunking, embeddings ou banco vetorial.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.domain.entities import SourceType

SUPPORTED_EXTENSIONS = {".md", ".txt"}

# Subpasta de data/source_docs que contém a legislação. Documentos daí são
# marcados como SourceType.LEGISLACAO e ganham prioridade na recuperação.
LEGISLACAO_DIRNAME = "legislacao"


@dataclass(frozen=True)
class RawDocument:
    title: str
    path: str
    text: str
    source_type: SourceType = SourceType.GERAL


def load_documents(source_dir: Path) -> list[RawDocument]:
    """Carrega recursivamente todos os documentos suportados de source_dir."""
    documents: list[RawDocument] = []

    for file_path in sorted(source_dir.rglob("*")):
        if file_path.is_file() and file_path.suffix.lower() in SUPPORTED_EXTENSIONS:
            text = file_path.read_text(encoding="utf-8").strip()
            if not text:
                continue
            relative_path = file_path.relative_to(source_dir)
            documents.append(
                RawDocument(
                    title=_derive_title(file_path, text),
                    path=str(relative_path),
                    text=text,
                    source_type=_derive_source_type(relative_path),
                )
            )
    return documents


def _derive_source_type(relative_path: Path) -> SourceType:
    """Classifica o documento pela pasta em que está, dentro de source_docs."""
    parts = [part.lower() for part in relative_path.parts[:-1]]
    if LEGISLACAO_DIRNAME in parts:
        return SourceType.LEGISLACAO
    return SourceType.GERAL


def _derive_title(file_path: Path, text: str) -> str:
    """Usa o primeiro cabeçalho Markdown como título, ou o nome do arquivo."""
    for line in text.splitlines():
        stripped = line.strip().lstrip("#").strip()
        if line.strip().startswith("#") and stripped:
            return stripped
    return file_path.stem.replace("_", " ").title()
