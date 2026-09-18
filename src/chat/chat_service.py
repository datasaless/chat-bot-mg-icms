"""
src/chat/chat_service.py
Caso de uso principal: responder a pergunta do usuário usando RAG.

Depende apenas das portas do domínio (EmbeddingModel, VectorStore, LLMClient)
— nunca de Chroma, Groq ou Streamlit diretamente. Isso permite testar a
lógica de orquestração com dublês simples (fakes), sem rede nem modelos reais.
"""
from __future__ import annotations

import re

from src.domain.entities import ChatAnswer, ChatMessage, RetrievedChunk, Role, Source
from src.domain.ports import EmbeddingModel, LLMClient, VectorStore
from src.generation.answer_format import format_answer
from src.generation.prompt_templates import SYSTEM_PROMPT, build_user_prompt

MIN_RELEVANCE_SCORE = 0.25
LEGISLATION_BOOST = 0.12
LEGISLATION_MIN_SLOTS = 3
LEGISLATION_SLOT_MAX_GAP = 0.15
CANDIDATE_MULTIPLIER = 3
MAX_CHUNKS_PER_DISPOSITIVO = 2
REFERENCE_EXPANSION_MAX = 4

# Remissão a anexo no corpo do dispositivo: "na forma do Anexo III desta lei",
# "nos termos dos Anexos I, III e V".
_ANNEX_REF_RE = re.compile(
    r"\bAnexos?\s+([IVXLCDM]+(?:\s*(?:,|\be\b)\s*[IVXLCDM]+)*)\b",
    re.IGNORECASE,
)


class ChatService:
    def __init__(
        self,
        embedder: EmbeddingModel,
        vector_store: VectorStore,
        llm_client: LLMClient,
        top_k: int = 4,
        min_relevance_score: float = MIN_RELEVANCE_SCORE,
        legislation_boost: float = LEGISLATION_BOOST,
        legislation_min_slots: int = LEGISLATION_MIN_SLOTS,
        legislation_slot_max_gap: float = LEGISLATION_SLOT_MAX_GAP,
        candidate_multiplier: int = CANDIDATE_MULTIPLIER,
        max_chunks_per_dispositivo: int = MAX_CHUNKS_PER_DISPOSITIVO,
        reference_expansion_max: int = REFERENCE_EXPANSION_MAX,
    ) -> None:
        self._embedder = embedder
        self._vector_store = vector_store
        self._llm_client = llm_client
        self._top_k = top_k
        self._min_relevance_score = min_relevance_score
        self._legislation_boost = legislation_boost
        self._legislation_min_slots = legislation_min_slots
        self._legislation_slot_max_gap = legislation_slot_max_gap
        self._candidate_multiplier = max(1, candidate_multiplier)
        self._max_chunks_per_dispositivo = max(1, max_chunks_per_dispositivo)
        self._reference_expansion_max = max(0, reference_expansion_max)

    def ask(self, question: str, history: list[ChatMessage] | None = None) -> ChatAnswer:
        history = history or []

        if self._vector_store.is_empty():
            return ChatAnswer(
                text=(
                    "A base de conhecimento ainda não foi indexada. Rode "
                    "`python -m src.ingestion.build_index` antes de usar o chat."
                ),
                sources=[],
                context_found=False,
            )

        question_embedding = self._embedder.embed([question])[0]

        # Busca um pool maior de candidatos: o rerank abaixo pode promover um
        # trecho de lei que, pela similaridade bruta, ficaria fora do top_k.
        candidates = self._vector_store.query(
            question_embedding, self._top_k * self._candidate_multiplier
        )
        relevant = self._rank(candidates)
        relevant = self._expand_references(relevant, candidates, question_embedding)

        user_prompt = build_user_prompt(question, relevant)
        messages = [*history, ChatMessage(role=Role.USER, content=user_prompt)]

        answer_text = format_answer(
            self._llm_client.complete(SYSTEM_PROMPT, messages)
        )

        sources = [
            Source(
                title=item.chunk.source_title,
                path=item.chunk.source_path,
                snippet=_snippet(item.chunk.text),
                relevance_score=round(item.similarity, 3),
            )
            for item in _deduplicate_by_source(relevant)
        ]

        return ChatAnswer(text=answer_text, sources=sources, context_found=bool(relevant))

    def _rank(self, candidates: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """Aplica o bônus de legislação, filtra por relevância e ordena.

        A legislação tem prioridade em três níveis:
        1. bônus somado ao score, o que também ajuda a lei a passar do corte;
        2. desempate a favor da lei quando os scores empatam;
        3. reserva das primeiras posições do contexto (legislation_min_slots),
           desde que a lei seja de fato pertinente à pergunta — uma lei cuja
           similaridade fique mais de `legislation_slot_max_gap` abaixo do
           melhor candidato não toma vaga reservada. Sem essa guarda, uma
           pergunta sobre o produto ("o que é o Uai Sô?") devolveria só lei.
        """
        boosted = [
            item.with_score(item.similarity + self._legislation_boost)
            if item.chunk.is_legislation
            else item.with_score(item.similarity)
            for item in candidates
        ]
        relevant = [item for item in boosted if item.score >= self._min_relevance_score]
        relevant.sort(key=lambda item: (item.score, item.chunk.is_legislation), reverse=True)
        relevant = self._cap_per_dispositivo(relevant)

        if not relevant:
            return []

        best_similarity = max(item.similarity for item in relevant)
        floor = best_similarity - self._legislation_slot_max_gap
        laws = [
            item
            for item in relevant
            if item.chunk.is_legislation and item.similarity >= floor
        ]

        reserved = min(self._legislation_min_slots, self._top_k, len(laws))
        head = laws[:reserved]
        head_ids = {id(item) for item in head}
        tail = [item for item in relevant if id(item) not in head_ids]

        return (head + tail)[: self._top_k]

    def _expand_references(
        self,
        selected: list[RetrievedChunk],
        candidates: list[RetrievedChunk],
        question_embedding: list[float],
    ) -> list[RetrievedChunk]:
        """Segue remissões a anexo encontradas nos trechos já selecionados.

        Um artigo em prosa ("o índice será calculado na forma do Anexo III")
        casa muito melhor com a pergunta do usuário do que o anexo em si, que
        é só fórmula — 0,76 contra 0,41 na medição deste corpus. Por
        similaridade o anexo nunca chega ao contexto, e o LLM responde,
        corretamente, que não tem a fórmula. Mas a remissão está escrita no
        texto recuperado: basta segui-la, de forma determinística.

        O anexo é buscado por rótulo em todo o corpus, não só na lei de
        origem: num trecho citado por lei alteradora, "desta lei" aponta para
        a lei alterada, não para a que cita. Entre anexos de mesmo número,
        decide a similaridade do conteúdo com a pergunta.

        As remissões são procuradas em todo o pool de candidatos, não apenas
        nos trechos que entraram no contexto: a remissão é propriedade do
        dispositivo, e o trecho que a contém costuma ser justamente um dos que
        o teto por dispositivo descartou. O pool já passou pelo filtro de
        relevância, então isso não amplia a busca além do que era pertinente.
        """
        if not selected or not self._reference_expansion_max:
            return selected

        ja_no_contexto = {item.chunk.dispositivo for item in selected}
        vistos = {item.chunk.id for item in selected}
        extra: list[RetrievedChunk] = []

        for label in _referenced_annexes(candidates):
            if len(extra) >= self._reference_expansion_max:
                break
            if label in ja_no_contexto:
                continue
            encontrados = self._vector_store.query_dispositivo(
                question_embedding, self._reference_expansion_max, label
            )
            # Anexos de mesmo número existem em leis diferentes (o ANEXO III
            # da 18.030 é o Índice de Educação; o da 24.431, o de Esportes).
            # A remissão aponta para um anexo, não para vários: fica só a lei
            # do trecho mais próximo da pergunta.
            if encontrados:
                lei = encontrados[0].chunk.source_path
                encontrados = [e for e in encontrados if e.chunk.source_path == lei]

            for item in encontrados:
                if item.chunk.id in vistos:
                    continue
                vistos.add(item.chunk.id)
                extra.append(item)
                if len(extra) >= self._reference_expansion_max:
                    break

        return selected + extra

    def _cap_per_dispositivo(
        self, ordered: list[RetrievedChunk]
    ) -> list[RetrievedChunk]:
        """Limita quantos chunks do mesmo dispositivo entram no contexto.

        Sem isso o top_k é engolido por redundância: a Lei 24.431/2023 cita o
        art. 2º da Lei 18.030/2009 na íntegra, então o mesmo parágrafo aparece
        duas vezes com score altíssimo e, somadas as subdivisões do artigo, as
        13 primeiras posições eram todas o mesmo dispositivo. O contexto ficava
        com seis cópias do mesmo texto em vez de seis trechos diferentes — e o
        Anexo III, que traz a fórmula, nunca chegava ao LLM.
        """
        kept: list[RetrievedChunk] = []
        counts: dict[str, int] = {}
        for item in ordered:
            key = _dispositivo_key(item)
            if counts.get(key, 0) >= self._max_chunks_per_dispositivo:
                continue
            counts[key] = counts.get(key, 0) + 1
            kept.append(item)
        return kept


def _referenced_annexes(items: list[RetrievedChunk]) -> list[str]:
    """Rótulos de anexo citados no texto dos chunks, na ordem de aparição."""
    labels: list[str] = []
    for item in items:
        for grupo in _ANNEX_REF_RE.findall(item.chunk.text):
            for numeral in grupo.replace(" e ", ",").split(","):
                numeral = numeral.strip().upper()
                if not numeral:
                    continue
                label = "ANEXO " + numeral
                if label not in labels:
                    labels.append(label)
    return labels


def _dispositivo_key(item: RetrievedChunk) -> str:
    """Identifica o dispositivo de um chunk pelo cabeçalho que a ingestão gravou.

    Chunks sem cabeçalho (documentos que não são legislação) são agrupados
    apenas pelo arquivo de origem.
    """
    text = item.chunk.text
    if text.startswith("["):
        end = text.find("]")
        if end != -1:
            return f"{item.chunk.source_path}#{text[1:end]}"
    return item.chunk.source_path


def _snippet(text: str, max_length: int = 220) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= max_length else text[:max_length].rstrip() + "…"


def _deduplicate_by_source(retrieved):
    seen: set[str] = set()
    unique = []
    for item in retrieved:
        if item.chunk.source_path not in seen:
            seen.add(item.chunk.source_path)
            unique.append(item)
    return unique
