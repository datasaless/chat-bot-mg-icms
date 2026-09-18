"""
src/config/settings.py
Configurações centrais do chatbot, lidas de variáveis de ambiente (.env).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent
SOURCE_DOCS_DIR = BASE_DIR / "data" / "source_docs"
CHROMA_DB_DIR = BASE_DIR / "data" / "chroma_db"


@dataclass(frozen=True)
class Settings:
    # Provedor de LLM: "groq" (padrão, API rápida e barata) ou "ollama" (local)
    llm_provider: str = os.getenv("LLM_PROVIDER", "groq")

    # Groq
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    # llama-3.3-70b-versatile foi descontinuado pela Groq em ago/2026;
    # openai/gpt-oss-120b é o substituto recomendado pela própria Groq.
    groq_model: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

    # Ollama (execução 100% local, sem custo de API)
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.1:8b")

    # Embeddings — modelo multilíngue leve, roda em CPU sem custo
    embedding_model_name: str = os.getenv(
        "EMBEDDING_MODEL", "paraphrase-multilingual-MiniLM-L12-v2"
    )

    # Recuperação
    top_k: int = int(os.getenv("RAG_TOP_K", "6"))
    chunk_size: int = int(os.getenv("RAG_CHUNK_SIZE", "500"))
    chunk_overlap: int = int(os.getenv("RAG_CHUNK_OVERLAP", "100"))
    min_relevance_score: float = float(os.getenv("RAG_MIN_SCORE", "0.15"))

    # Prioridade da legislação — a lei é a fonte normativa; os docs de produto
    # (Uai Sô) são derivados dela.
    # `legislation_boost` é somado ao score de similaridade dos chunks de
    # legislacao/ antes de filtrar e ordenar; `legislation_min_slots` reserva
    # as N primeiras posições do contexto para legislação, quando houver
    # trecho de lei relevante o suficiente.
    legislation_boost: float = float(os.getenv("RAG_LEGISLATION_BOOST", "0.12"))
    legislation_min_slots: int = int(os.getenv("RAG_LEGISLATION_MIN_SLOTS", "3"))
    # Guarda contra reservar vaga para lei irrelevante: a lei só ocupa uma vaga
    # reservada se sua similaridade estiver a no máximo esta distância do melhor
    # candidato. Evita que uma pergunta sobre o produto devolva apenas lei.
    legislation_slot_max_gap: float = float(os.getenv("RAG_LEGISLATION_SLOT_GAP", "0.15"))
    # Quantos candidatos buscar no banco antes de reordenar (top_k * fator).
    # Sem isso, um trecho de lei bom ficaria de fora antes do rerank.
    candidate_multiplier: int = int(os.getenv("RAG_CANDIDATE_MULTIPLIER", "3"))
    # Máximo de chunks do mesmo dispositivo (mesmo artigo/anexo) no contexto.
    # Evita que a redundância entre lei alteradora e lei alterada consuma o
    # top_k inteiro com cópias do mesmo parágrafo.
    max_chunks_per_dispositivo: int = int(os.getenv("RAG_MAX_POR_DISPOSITIVO", "2"))
    # Quantos chunks a expansão de remissão pode acrescentar ao contexto
    # (0 desliga). Segue "na forma do Anexo III" até o anexo citado.
    reference_expansion_max: int = int(os.getenv("RAG_EXPANSAO_REMISSAO", "4"))

    collection_name: str = "uaiso_docs"


settings = Settings()
