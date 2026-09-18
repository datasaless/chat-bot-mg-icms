from src.domain.entities import DocumentChunk, RetrievedChunk, SourceType
from src.generation.prompt_templates import build_context_block, build_user_prompt


def test_contexto_vazio_quando_sem_chunks():
    assert "nenhum trecho relevante" in build_context_block([]).lower()


def test_contexto_inclui_titulo_e_texto_dos_chunks():
    chunk = DocumentChunk(id="1", text="IQE = IRAP*0.5", source_title="Estado do Projeto",
                           source_path="uaiso_continuacao.md")
    block = build_context_block([RetrievedChunk(chunk=chunk, score=0.9)])

    assert "Estado do Projeto" in block
    assert "IQE = IRAP*0.5" in block


def test_prompt_do_usuario_inclui_pergunta_e_contexto():
    chunk = DocumentChunk(id="1", text="conteúdo", source_title="Doc", source_path="doc.md")
    prompt = build_user_prompt("O que é o IQE?", [RetrievedChunk(chunk=chunk, score=0.9)])

    assert "O que é o IQE?" in prompt
    assert "conteúdo" in prompt
    assert "CONTEXTO" in prompt


def _law_chunk(text="Art. 2º – ...", title="Lei nº 18.030/2009"):
    return DocumentChunk(
        id="1",
        text=text,
        source_title=title,
        source_path="legislacao/lei.md",
        source_type=SourceType.LEGISLACAO,
    )


def test_contexto_marca_legislacao_para_a_regra_de_precedencia():
    """A regra 5 do prompt depende dessa marcação existir no contexto."""
    block = build_context_block([RetrievedChunk(chunk=_law_chunk(), score=0.9)])

    assert "[LEGISLACAO]" in block


def test_contexto_marca_documento_interno():
    chunk = DocumentChunk(
        id="2", text="regra", source_title="Regras de Negócio", source_path="regras.md"
    )
    block = build_context_block([RetrievedChunk(chunk=chunk, score=0.9)])

    assert "[DOCUMENTO INTERNO: Regras de Negócio]" in block


def test_contexto_nao_numera_as_fontes():
    """Trecho numerado fazia o modelo citar 'Fonte 7' em vez do dispositivo."""
    chunks = [
        RetrievedChunk(chunk=_law_chunk(text="a"), score=0.9),
        RetrievedChunk(chunk=_law_chunk(text="b"), score=0.8),
    ]
    block = build_context_block(chunks)

    assert "Fonte 1" not in block
    assert "Fonte 2" not in block
