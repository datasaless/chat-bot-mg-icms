"""
src/ingestion/legal_chunker.py
Chunking específico para textos normativos (leis, emendas constitucionais).

Diferente do chunker genérico, que corta por janela de caracteres, aqui a
unidade de corte é a estrutura do texto legal — artigo, parágrafo, inciso,
alínea, anexo — e cada chunk recebe um cabeçalho com sua âncora legal:

    [Lei nº 18.030/2009 — Lei Robin Hood — Art. 2º]
    § 1º – A distribuição aos municípios ...

Isso resolve dois problemas do corte por janela sobre legislação:

1. Chunk órfão: um "§ 4º ..." recuperado sozinho não dizia a que artigo
   pertencia, então o LLM não tinha como citar o dispositivo — mesmo com o
   prompt pedindo a citação.
2. Corte no meio de um dispositivo: a janela partia caput e incisos em
   chunks distintos, quebrando definições ao meio.

O cabeçalho consome parte do orçamento de caracteres do chunk. Isso é
intencional: o modelo de embeddings em uso (paraphrase-multilingual-MiniLM,
128 tokens) satura em torno de 500 caracteres, então o caminho para melhorar
a recuperação não é o chunk maior, é o chunk pequeno e bem ancorado.

Cada chunk também sai com o rótulo do seu dispositivo separado do texto
(`LegalChunk.dispositivo`), que a ingestão grava como metadado. É isso que
permite a expansão de remissão na recuperação: um artigo que diz "na forma do
Anexo III" pode ter esse anexo buscado por rótulo, sem depender de
similaridade — ver `ChatService._expand_references`.

Funções puras — sem I/O, sem dependências externas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from src.ingestion.chunker import chunk_text

# Fronteiras estruturais, reconhecidas apenas no início da linha.
# "Art. 1º", "Art. 158", "Art. 1º-A" — e não «“Art. 1º», que é a citação de
# um artigo alterado dentro do corpo de uma lei alteradora: essa citação
# pertence ao artigo que a introduz e não deve abrir um segmento novo.
_BOUNDARY_RE = re.compile(
    r"^(Art\.\s*\d+\s*(?:[ºo°]|\.º)?(?:\s*-\s*[A-Z])?|ANEXO\s+[IVXLCDM]+[-A-Z]*)",
    re.MULTILINE,
)

# Preâmbulo de anexo: "(a que se refere o art. 1º ...)" — só remissão, nenhuma
# informação sobre o assunto do anexo.
_ANNEX_CROSSREF_RE = re.compile(
    r"^[\"“]?\(a que se (?:refere|referem)\b",
    re.IGNORECASE,
)

# Quantas linhas percorrer antes de desistir de achar o título do anexo.
_ANNEX_TITLE_LOOKAHEAD = 12

# Orçamento mínimo de texto por chunk; abaixo disso o cabeçalho estaria
# consumindo o chunk em vez de contextualizá-lo.
_MIN_BUDGET = 120


@dataclass(frozen=True)
class LegalChunk:
    """Um chunk de texto normativo e o rótulo cru do dispositivo de origem.

    `dispositivo` é a forma canônica usada para casar remissões — "ANEXO III",
    "Art. 2º" — sem o título descritivo que entra no cabeçalho exibido. Fica
    vazio no preâmbulo da norma (título, ementa, metadados de fonte).
    """

    text: str
    dispositivo: str = ""


def chunk_legal_document(
    text: str,
    chunk_size: int = 500,
    overlap: int = 100,
    doc_label: str | None = None,
) -> list[LegalChunk]:
    """Divide um texto normativo em chunks ancorados no dispositivo de origem.

    `doc_label` é o identificador da norma (ex.: "Lei nº 18.030/2009"), usado
    no cabeçalho de cada chunk. Artigos que não cabem em `chunk_size` são
    subdivididos, mas cada pedaço mantém o cabeçalho.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size deve ser positivo")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap deve ser >= 0 e menor que chunk_size")

    text = text.strip()
    if not text:
        return []

    chunks: list[LegalChunk] = []
    for raw_label, display_label, body in _split_segments(text):
        header = _build_header(doc_label, display_label)
        budget = chunk_size - len(header)
        if budget < _MIN_BUDGET:
            # Cabeçalho desproporcional ao chunk: indexa sem ele, para não
            # devolver chunks que são quase só cabeçalho.
            header, budget = "", chunk_size
        for piece in _pack_blocks(body, budget, overlap):
            chunks.append(LegalChunk(text=header + piece, dispositivo=raw_label))

    return chunks


def chunk_legal_text(
    text: str,
    chunk_size: int = 500,
    overlap: int = 100,
    doc_label: str | None = None,
) -> list[str]:
    """Mesma divisão de `chunk_legal_document`, devolvendo apenas os textos."""
    return [
        chunk.text
        for chunk in chunk_legal_document(text, chunk_size, overlap, doc_label)
    ]


def compact_norm_label(title: str) -> str:
    """Encurta o título da norma para caber no cabeçalho de cada chunk.

    "Lei nº 18.030, de 12 de janeiro de 2009 — Lei Robin Hood"
        -> "Lei nº 18.030/2009 — Lei Robin Hood"
    """
    compact = re.sub(
        r",?\s*de\s+\d{1,2}\s+de\s+[a-zç]+\s+de\s+(\d{4})",
        r"/\1",
        title,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", compact).strip()


def _split_segments(text: str) -> list[tuple[str, str, str]]:
    """Quebra o texto em (rótulo cru, rótulo exibido, corpo).

    O trecho anterior ao primeiro artigo — título, ementa, metadados de fonte
    — vira um segmento sem rótulo.
    """
    matches = list(_BOUNDARY_RE.finditer(text))
    if not matches:
        return [("", "", text)]

    segments: list[tuple[str, str, str]] = []

    preamble = text[: matches[0].start()].strip()
    if preamble:
        segments.append(("", "", preamble))

    starts = [m.start() for m in matches]
    for match, start, end in zip(matches, starts, starts[1:] + [len(text)]):
        body = text[start:end].strip()
        if body:
            label = _normalize_label(match.group(1))
            segments.append((label, _enrich_annex_label(label, body), body))

    return segments


def _enrich_annex_label(label: str, body: str) -> str:
    """Acrescenta ao rótulo do anexo o título que o próprio anexo declara.

    Um anexo é quase todo fórmula e tabela: "IE = IQEi", "∑ IQEi". O que casa
    com a pergunta do usuário é o título — "Índice de Educação – IE" — que
    fica numa linha solta depois da remissão inicial e se dilui no embedding.
    Promovendo-o ao cabeçalho, ele passa a valer para todos os chunks do
    anexo, inclusive os que só têm fórmula:

        [Lei nº 18.030/2009 — ANEXO III — Índice de Educação – IE]

    O título também é o que distingue anexos de mesmo número em leis
    diferentes, o que a expansão de remissão usa para desambiguar.
    """
    if not label.upper().startswith("ANEXO"):
        return label

    for line in body.splitlines()[1 : 1 + _ANNEX_TITLE_LOOKAHEAD]:
        line = line.strip().strip("“”\"")
        if not line or line.upper().startswith("ANEXO"):
            continue
        if _ANNEX_CROSSREF_RE.match(line):
            continue
        # Linha longa é conteúdo do anexo, não título — não vale como rótulo,
        # e a partir dela não há mais título a procurar.
        return f"{label} — {line}" if len(line) <= 80 else label

    return label


def _normalize_label(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip()


def _build_header(doc_label: str | None, label: str | None) -> str:
    parts = [part for part in (doc_label, label) if part]
    return f"[{' — '.join(parts)}]\n" if parts else ""


def _pack_blocks(body: str, budget: int, overlap: int) -> list[str]:
    """Agrupa parágrafos do dispositivo em chunks de até `budget` caracteres.

    Os documentos separam cada caput, parágrafo, inciso e alínea por linha em
    branco, então o parágrafo é a menor unidade que faz sentido preservar
    inteira. Um parágrafo maior que o orçamento cai no chunker genérico.
    """
    blocks = [block.strip() for block in body.split("\n\n")]
    blocks = [block for block in blocks if block]
    if not blocks:
        return []

    chunks: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            chunks.append("\n\n".join(current))
            current.clear()

    for block in blocks:
        if len(block) > budget:
            flush()
            chunks.extend(chunk_text(block, budget, min(overlap, budget - 1)))
            continue

        projected = len("\n\n".join([*current, block]))
        if current and projected > budget:
            tail = current[-1]
            flush()
            # Sobreposição semântica: repete o último parágrafo quando ele é
            # curto (tipicamente o caput ou um inciso), para o chunk seguinte
            # não começar sem a frase que o introduz.
            if len(tail) <= overlap and len(tail) + len(block) + 2 <= budget:
                current.append(tail)

        current.append(block)

    flush()
    return chunks
