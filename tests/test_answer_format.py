from src.generation.answer_format import (
    format_answer,
    normalize_math,
    normalize_spaces,
)


def test_converte_colchete_simples_em_bloco_latex():
    """Foi o formato que o modelo usou na prática — e o que não renderiza."""
    texto = r"[ \text{IE} = \frac{\text{IQEi}}{\sum \text{IQEi}} ]"

    out = normalize_math(texto)

    assert out.startswith("$$")
    assert out.endswith("$$")
    assert r"\frac{\text{IQEi}}{\sum \text{IQEi}}" in out


def test_converte_delimitadores_latex_classicos():
    assert normalize_math(r"\[ x = y \]").strip() == "$$\nx = y\n$$"
    assert normalize_math(r"valor \( a + b \) final") == "valor $a + b$ final"


def test_converte_parenteses_com_comando_latex():
    out = normalize_math(r"(\displaystyle\sum \text{IQEi}) é o total")

    assert out == r"$\displaystyle\sum \text{IQEi}$ é o total"


def test_nao_estraga_parenteses_dentro_da_formula():
    """Regressão: a regra de parênteses reprocessava o interior do bloco."""
    texto = r"[ \text{IQEi} = (\text{IRAPi} \times 0,5) + (\text{IREi} \times 0,2) ]"

    out = normalize_math(texto)

    assert r"(\text{IRAPi} \times 0,5) + (\text{IREi} \times 0,2)" in out
    assert "$\text{IRAPi}" not in out


def test_preserva_link_markdown():
    texto = r"veja [a lei](https://exemplo.com) e \( x \)"

    out = normalize_math(texto)

    assert "[a lei](https://exemplo.com)" in out


def test_preserva_citacao_de_fonte():
    texto = r"conforme [Fonte 7] e a fórmula \( y \)"

    assert "[Fonte 7]" in normalize_math(texto)


def test_preserva_formula_ja_delimitada():
    texto = r"$$ x = \frac{a}{b} $$ e $\alpha$"

    assert normalize_math(texto) == texto


def test_e_idempotente():
    texto = r"""O índice:

[ \text{IE} = \frac{\text{IQEi}}{\sum \text{IQEi}} ]

onde (\sum \text{IQEi}) é o total.
"""
    uma = normalize_math(texto)

    assert normalize_math(uma) == uma


def test_remove_espacamento_manual_do_modelo():
    out = normalize_math(r"[ a \;+\; b ]")

    assert "\;" not in out
    assert "a + b" in out


def test_texto_sem_latex_fica_intacto():
    texto = "O VAAR é a complementação do FUNDEB (art. 14)."

    assert normalize_math(texto) == texto


def test_texto_vazio():
    assert normalize_math("") == ""


def test_normaliza_espaco_estreito_sem_quebra():
    """O modelo emitia "ANEXO III", que quebra busca e palavra-chave."""
    texto = "Lei nº 18.030/2009 (ANEXO III)"

    out = normalize_spaces(texto)

    assert out == "Lei nº 18.030/2009 (ANEXO III)"
    assert "ANEXO III" in out


def test_format_answer_aplica_espacos_e_formulas():
    texto = "ANEXO III: " + r"[ \text{IE} = \frac{a}{b} ]"

    out = format_answer(texto)

    assert "ANEXO III" in out
    assert "$$" in out
