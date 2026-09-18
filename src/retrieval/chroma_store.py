"""
src/retrieval/chroma_store.py
Implementação concreta de VectorStore usando ChromaDB com persistência local
em disco (data/chroma_db). Escolhido por: roda embarcado (sem servidor
separado), gratuito, e suficiente para uma base documental pequena/média
como a deste projeto.
"""
from __future__ import annotations

from pathlib import Path

import chromadb

from src.domain.entities import DocumentChunk, RetrievedChunk, SourceType
from src.domain.ports import VectorStore


class ChromaVectorStore(VectorStore):
    def __init__(self, persist_dir: Path, collection_name: str) -> None:
        self._client = chromadb.PersistentClient(path=str(persist_dir))
        self._collection_name = collection_name
        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert(self, chunks: list[DocumentChunk], embeddings: list[list[float]]) -> None:
        if not chunks:
            return
        self._collection.upsert(
            ids=[chunk.id for chunk in chunks],
            embeddings=embeddings,
            documents=[chunk.text for chunk in chunks],
            metadatas=[
                {
                    "source_title": chunk.source_title,
                    "source_path": chunk.source_path,
                    "source_type": chunk.source_type.value,
                    "dispositivo": chunk.dispositivo,
                }
                for chunk in chunks
            ],
        )

    def query(self, embedding: list[float], top_k: int) -> list[RetrievedChunk]:
        if self.is_empty():
            return []

        result = self._collection.query(query_embeddings=[embedding], n_results=top_k)
        return self._to_retrieved(result)

    def query_dispositivo(
        self, embedding: list[float], top_k: int, dispositivo: str
    ) -> list[RetrievedChunk]:
        """Busca apenas dentro de um dispositivo, identificado pelo rótulo.

        Usado pela expansão de remissão: o dispositivo é escolhido de forma
        determinística (o texto recuperado diz "na forma do Anexo III"), e a
        similaridade só ordena os chunks *dentro* dele. A busca não se restringe
        à lei de origem de propósito — "Anexo III desta lei", dentro de um
        trecho citado por lei alteradora, aponta para a lei alterada, não para
        a que cita. O título descritivo no cabeçalho é o que desambigua.
        """
        if self.is_empty() or not dispositivo:
            return []

        result = self._collection.query(
            query_embeddings=[embedding],
            n_results=top_k,
            where={"dispositivo": dispositivo},
        )
        return self._to_retrieved(result)

    def _to_retrieved(self, result: dict) -> list[RetrievedChunk]:
        retrieved: list[RetrievedChunk] = []
        ids = result.get("ids", [[]])[0]
        documents = result.get("documents", [[]])[0]
        metadatas = result.get("metadatas", [[]])[0]
        distances = result.get("distances", [[]])[0]

        for chunk_id, document, metadata, distance in zip(ids, documents, metadatas, distances):
            chunk = DocumentChunk(
                id=chunk_id,
                text=document,
                source_title=metadata.get("source_title", "Desconhecido"),
                source_path=metadata.get("source_path", ""),
                source_type=_parse_source_type(metadata.get("source_type")),
                dispositivo=str(metadata.get("dispositivo") or ""),
            )
            # Chroma retorna distância (quanto menor, mais similar); convertemos
            # para um score de similaridade no intervalo aproximado [0, 1].
            score = 1.0 - distance
            retrieved.append(RetrievedChunk(chunk=chunk, score=score, raw_score=score))

        return retrieved

    def is_empty(self) -> bool:
        return self._collection.count() == 0

    def reset(self) -> None:
        """Recria a coleção vazia.

        Necessário porque `upsert` só sobrescreve ids existentes: sem isso,
        mudar a estratégia de chunking deixaria no índice os chunks do build
        anterior, que nenhum documento-fonte gera mais.
        """
        self._client.delete_collection(self._collection.name)
        self._collection = self._client.get_or_create_collection(
            name=self._collection_name,
            metadata={"hnsw:space": "cosine"},
        )


def _parse_source_type(value: object) -> SourceType:
    """Tolera índices antigos, gerados antes de source_type existir."""
    try:
        return SourceType(value)
    except ValueError:
        return SourceType.GERAL
