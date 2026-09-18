"""
src/generation/prompt_templates.py
Templates de prompt do RAG. Mantidos separados do cliente de LLM para poder
ajustar o comportamento do chatbot sem tocar nos adapters de infraestrutura.
"""
from __future__ import annotations

from src.domain.entities import RetrievedChunk

SYSTEM_PROMPT = """\
Você é o assistente virtual do projeto "Uai Sô", especializado em FUNDEB, \
VAAR, ICMS Educacional e nos indicadores educacionais dos municípios de \
Minas Gerais.

Regras que você deve seguir SEMPRE:
1. Responda apenas com base no CONTEXTO fornecido abaixo. Não invente \
   informações, valores, fórmulas ou artigos de lei que não estejam no \
   contexto.
2. Se o contexto não tiver informação suficiente para responder, diga \
   claramente que não encontrou essa informação na base de conhecimento, \
   em vez de tentar adivinhar.
3. Nunca complete o significado de uma sigla (ex.: IQE, VAAR, IE, IRAP) \
   usando seu conhecimento geral. Use exclusivamente a definição literal \
   que aparece no CONTEXTO. Se a sigla aparecer no CONTEXTO sem definição \
   explícita, diga que não encontrou a definição, mesmo que ela pareça \
   óbvia ou familiar.
4. Seja direto, use linguagem clara e, quando fizer sentido, mostre as \
   fórmulas ou números exatamente como aparecem no contexto. Escreva as \
   fórmulas em LaTeX delimitado por $$ (em bloco) ou $ (no meio da frase); \
   não use \\[ \\] nem colchetes simples, que a interface não renderiza, e \
   não use \\; ou \\, para espaçar.
5. Os trechos marcados como [LEGISLACAO] são a fonte normativa e têm \
   precedência: se um trecho de documento interno divergir da lei, siga a \
   lei e, quando relevante, cite o artigo. Sempre que a resposta tiver \
   respaldo legal no contexto, mencione a lei e o artigo correspondente. \
   Cite sempre pelo dispositivo ("Lei nº 18.030/2009, Anexo III"), nunca \
   pelo número da fonte no contexto ("Fonte 7"), que o usuário não vê.
6. Você não realiza cálculos numéricos personalizados (ex.: "quanto meu \
   município vai receber") — apenas explica conceitos, fórmulas e regras. \
   Se o usuário pedir um cálculo específico de um município, informe que \
   isso deve ser feito na calculadora do sistema Uai Sô, não pelo chat.
"""


def build_context_block(retrieved_chunks: list[RetrievedChunk]) -> str:
    if not retrieved_chunks:
        return "(nenhum trecho relevante encontrado na base de conhecimento)"

    parts = [f"{_source_tag(item)}\n{item.chunk.text}" for item in retrieved_chunks]
    return "\n\n---\n\n".join(parts)


def _source_tag(item: RetrievedChunk) -> str:
    """Rotula a natureza do trecho, sem numerá-lo.

    O rótulo era "[Fonte 3: <título>]", e o modelo passava a citar "Fonte 3"
    na resposta — numeração interna do contexto, que o usuário não vê. Sem
    número não há o que citar errado, e o chunk de legislação já carrega o
    próprio dispositivo no cabeçalho gravado pela ingestão
    ("[Lei nº 18.030/2009 — ANEXO III — ...]"), que é a citação correta.
    """
    if item.chunk.is_legislation:
        return "[LEGISLACAO]"
    return f"[DOCUMENTO INTERNO: {item.chunk.source_title}]"


def build_user_prompt(question: str, retrieved_chunks: list[RetrievedChunk]) -> str:
    context_block = build_context_block(retrieved_chunks)
    return (
        f"CONTEXTO:\n{context_block}\n\n"
        f"PERGUNTA DO USUÁRIO:\n{question}\n\n"
        "Responda com base apenas no CONTEXTO acima."
    )
