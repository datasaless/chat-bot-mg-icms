from src.ingestion.legal_chunker import chunk_legal_text, compact_norm_label

LEI = """\
# Lei nº 18.030, de 12 de janeiro de 2009 — Lei Robin Hood

**Assunto:** distribuição da parcela do ICMS.

Art. 1º – A parcela pertencente aos municípios será distribuída conforme os
seguintes critérios:

I – VAF: valor adicionado fiscal;

II – área geográfica.

Art. 2º – Os valores do critério "educação" serão distribuídos com base no
Índice de Educação.

§ 1º – O índice observará a seguinte proporção.

ANEXO I

(a que se refere o art. 1º)

Critérios de distribuição

VAF — 75,00
"""


def test_compact_norm_label_encurta_a_data_da_norma():
    label = compact_norm_label(
        "Lei nº 18.030, de 12 de janeiro de 2009 — Lei Robin Hood"
    )
    assert label == "Lei nº 18.030/2009 — Lei Robin Hood"


def test_compact_norm_label_preserva_titulo_sem_data():
    assert compact_norm_label("Emenda Constitucional nº 108") == "Emenda Constitucional nº 108"


def test_todo_chunk_de_dispositivo_carrega_sua_ancora_legal():
    chunks = chunk_legal_text(LEI, chunk_size=200, overlap=40, doc_label="Lei nº 18.030/2009")

    dispositivos = [c for c in chunks if "Art." in c or "ANEXO" in c]
    assert dispositivos
    for chunk in dispositivos:
        assert chunk.startswith("[Lei nº 18.030/2009 — ")


def test_separa_artigos_e_anexos_em_segmentos_distintos():
    chunks = chunk_legal_text(LEI, chunk_size=500, overlap=100, doc_label="Lei")
    headers = [c.split("]")[0] + "]" for c in chunks]

    assert "[Lei — Art. 1º]" in headers
    assert "[Lei — Art. 2º]" in headers
    assert "[Lei — ANEXO I — Critérios de distribuição]" in headers


def test_preambulo_fica_sem_rotulo_de_dispositivo():
    chunks = chunk_legal_text(LEI, chunk_size=500, overlap=100, doc_label="Lei")

    assert chunks[0].startswith("[Lei]\n")
    assert "Lei Robin Hood" in chunks[0]


def test_paragrafo_do_artigo_fica_ancorado_no_artigo():
    chunks = chunk_legal_text(LEI, chunk_size=200, overlap=40, doc_label="Lei")

    com_paragrafo = [c for c in chunks if "§ 1º" in c]
    assert com_paragrafo
    assert all(c.startswith("[Lei — Art. 2º]") for c in com_paragrafo)


def test_nao_trata_artigo_citado_entre_aspas_como_novo_dispositivo():
    texto = (
        'Art. 1º – O art. 2º da Lei nº 18.030 passa a vigorar com a seguinte redação:\n\n'
        '"Art. 2º – Os valores serão distribuídos na forma do Anexo III.".'
    )
    chunks = chunk_legal_text(texto, chunk_size=500, overlap=100, doc_label="Lei")

    assert len(chunks) == 1
    assert chunks[0].startswith("[Lei — Art. 1º]")


def test_artigo_longo_e_subdividido_mantendo_o_cabecalho():
    longo = "Art. 5º – " + "texto do dispositivo. " * 200
    chunks = chunk_legal_text(longo, chunk_size=300, overlap=60, doc_label="Lei")

    assert len(chunks) > 1
    assert all(c.startswith("[Lei — Art. 5º]") for c in chunks)
    assert all(len(c) <= 300 for c in chunks)


def test_texto_sem_dispositivo_cai_no_chunking_simples():
    chunks = chunk_legal_text("Texto livre sem artigos.", chunk_size=500, overlap=100)

    assert chunks == ["Texto livre sem artigos."]


def test_texto_vazio_nao_gera_chunks():
    assert chunk_legal_text("   ", chunk_size=500, overlap=100) == []



def test_anexo_leva_o_proprio_titulo_no_rotulo():
    """O título do anexo é o que casa com a pergunta; a fórmula sozinha não."""
    anexo = (
        "ANEXO III\n\n"
        "(a que se referem os §§ 1º e 3º do art. 2º da Lei nº 18.030, de 2009)\n\n"
        "Índice de Educação – IE\n\n"
        "IE = IQEi\n\n"
        "I – IQEi = (IRAPi x 0,5) + (IREi x 0,2)\n"
    )
    chunks = chunk_legal_text(anexo, chunk_size=500, overlap=100, doc_label="Lei")

    assert all(c.startswith("[Lei — ANEXO III — Índice de Educação – IE]") for c in chunks)


def test_remissao_do_anexo_nao_e_confundida_com_titulo():
    anexo = "ANEXO I\n\n(a que se refere o art. 1º da Lei nº 18.030)\n\nTabela de pesos\n"
    chunks = chunk_legal_text(anexo, chunk_size=500, overlap=100, doc_label="Lei")

    assert chunks[0].startswith("[Lei — ANEXO I — Tabela de pesos]")


def test_anexo_sem_titulo_curto_mantem_rotulo_simples():
    anexo = "ANEXO II\n\n" + "linha muito longa de conteudo do anexo " * 4 + "\n"
    chunks = chunk_legal_text(anexo, chunk_size=500, overlap=100, doc_label="Lei")

    assert chunks[0].startswith("[Lei — ANEXO II]")
