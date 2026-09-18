"""
src/generation/answer_format.py
Normaliza a formatação matemática da resposta do LLM para o dialeto que o
Streamlit renderiza.

O `st.markdown` renderiza LaTeX apenas entre `$` (inline) ou `$$` (bloco).
Os modelos, porém, alternam entre várias convenções para a mesma fórmula:

    \\[ \\text{IE} = \\frac{...}{...} \\]     (delimitador LaTeX clássico)
    [ \\text{IE} = \\frac{...}{...} ]        (sem as barras — foi o que veio)
    \\( \\sum \\text{IQEi} \\)                (inline LaTeX)
    (\\displaystyle\\sum \\text{IQEi})       (parênteses comuns com comandos)

Nenhuma delas renderiza: o usuário vê a marcação crua. O prompt pede `$$`,
mas instrução de formato é probabilística — esta normalização é a rede de
segurança determinística por cima dela.

Função pura, sem dependência de Streamlit: a camada de apresentação escolhe
quando aplicar, e o teste não precisa subir interface.
"""
from __future__ import annotations

import re

# \[ ... \] e \( ... \) — delimitadores LaTeX explícitos.
_BLOCK_LATEX_RE = re.compile(r"\\\[(.+?)\\\]", re.DOTALL)
_INLINE_LATEX_RE = re.compile(r"\\\((.+?)\\\)", re.DOTALL)

# [ ... ] e ( ... ) contendo ao menos um comando LaTeX (\text, \frac, \sum...).
# A exigência do comando é o que evita estragar texto comum: um link markdown
# `[titulo](url)` ou uma citação `[Fonte 3]` não têm barra invertida. O
# `(?!\()` protege o link markdown mesmo que o rótulo tenha um comando.
# Um comando LaTeX: \text, \frac, \sum... ou os de espaçamento \; e \,.
_COMANDO = r"\\(?:[a-zA-Z]+|[;,])"

_BRACKET_MATH_RE = re.compile(
    r"\[\s*([^\[\]]*" + _COMANDO + r"[^\[\]]*?)\s*\](?!\()",
    re.DOTALL,
)
_PAREN_MATH_RE = re.compile(
    r"\(\s*([^()]*" + _COMANDO + r"[^()]*?)\s*\)",
    re.DOTALL,
)

# Trechos já delimitados por $ ou $$ são preservados intactos.
_ALREADY_MATH_RE = re.compile(r"\${1,2}[^$]+\${1,2}", re.DOTALL)


# Espaços "tipográficos" que o modelo insere entre o rótulo e o número
# ("Lei nº 18.030", "ANEXO III"). Renderizam igual a um espaço
# comum, mas quebram busca na página, copiar/colar e qualquer verificação por
# palavra-chave — inclusive a do golden set em tests/eval_qa.py.
_ESPACOS_ESPECIAIS = {
    " ": " ",  # no-break space
    " ": " ",  # narrow no-break space
    " ": " ",  # thin space
    " ": " ",  # figure space
}


def format_answer(text: str) -> str:
    """Normaliza a resposta do LLM para exibição: espaços e fórmulas."""
    return normalize_math(normalize_spaces(text))


def normalize_spaces(text: str) -> str:
    """Troca espaços tipográficos por espaço comum."""
    if not text:
        return text
    for especial, comum in _ESPACOS_ESPECIAIS.items():
        text = text.replace(especial, comum)
    return text


def normalize_math(text: str) -> str:
    """Converte as variantes de LaTeX da resposta para `$`/`$$`.

    Idempotente: aplicar duas vezes não altera o resultado, porque o que já
    está entre `$` é isolado antes das substituições.
    """
    if not text or "\\" not in text:
        return text

    preservados: list[str] = []

    def guardar(match: re.Match[str]) -> str:
        preservados.append(match.group(0))
        return f"\x00{len(preservados) - 1}\x00"

    def proteger(texto: str) -> str:
        """Tira de circulação o que já é fórmula delimitada por $ ou $$.

        Roda de novo depois de cada conversão: sem isso, a regra de
        parênteses reprocessaria o interior de uma fórmula recém-convertida e
        transformaria `(\\text{IRAPi} \\times 0,5)` em `$...$` no meio dela,
        quebrando a expressão.
        """
        return _ALREADY_MATH_RE.sub(guardar, texto)

    text = proteger(text)
    for padrao, envolver in (
        (_BLOCK_LATEX_RE, _bloco),
        (_BRACKET_MATH_RE, _bloco),
        (_INLINE_LATEX_RE, _inline),
        (_PAREN_MATH_RE, _inline),
    ):
        text = proteger(padrao.sub(lambda m: envolver(m.group(1)), text))

    def restaurar(match: re.Match[str]) -> str:
        return preservados[int(match.group(1))]

    text = re.sub(r"\x00(\d+)\x00", restaurar, text)
    # As fórmulas em bloco entram com linha em branco de cada lado; onde o
    # texto original já tinha uma, sobram linhas vazias.
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _bloco(expr: str) -> str:
    """Fórmula em bloco: precisa de linha própria para o Streamlit centralizar."""
    return "\n\n$$\n" + _limpar(expr) + "\n$$\n\n"


def _inline(expr: str) -> str:
    return f"${_limpar(expr)}$"


def _limpar(expr: str) -> str:
    """Remove espaçamento manual que o modelo insere e o KaTeX não precisa."""
    expr = expr.replace("\\;", " ").replace("\\,", " ")
    return re.sub(r"[ \t]+", " ", expr).strip()
