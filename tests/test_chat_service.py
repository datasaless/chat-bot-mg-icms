from src.chat.chat_service import ChatService
from src.domain.entities import DocumentChunk, RetrievedChunk, SourceType


class FakeEmbedder:
    def embed(self, texts):
        return [[1.0, 0.0] for _ in texts]


class FakeVectorStoreEmpty:
    def upsert(self, chunks, embeddings):
        pass

    def query(self, embedding, top_k):
        return []

    def is_empty(self):
        return True


class FakeVectorStoreWithData:
    def __init__(self, chunks_and_scores, por_dispositivo=None):
        self._data = chunks_and_scores
        # Resposta de query_dispositivo, por rótulo: {"ANEXO III": [chunk, ...]}
        self._por_dispositivo = por_dispositivo or {}
        self.dispositivos_consultados = []

    def upsert(self, chunks, embeddings):
        pass

    def query(self, embedding, top_k):
        return self._data[:top_k]

    def query_dispositivo(self, embedding, top_k, dispositivo):
        self.dispositivos_consultados.append(dispositivo)
        return self._por_dispositivo.get(dispositivo, [])[:top_k]

    def is_empty(self):
        return False


class FakeLLM:
    def __init__(self, response="resposta simulada"):
        self.response = response
        self.last_messages = None

    def complete(self, system_prompt, messages):
        self.last_messages = messages
        return self.response


def _make_chunk(
    path="doc.md",
    title="Documento",
    text="Conteúdo relevante",
    source_type=SourceType.GERAL,
):
    return DocumentChunk(
        id=path + text,
        text=text,
        source_title=title,
        source_path=path,
        source_type=source_type,
    )


def _make_law_chunk(path="legislacao/lei.md", title="Lei", text="Art. 1º ..."):
    return _make_chunk(path=path, title=title, text=text, source_type=SourceType.LEGISLACAO)


def test_avisa_quando_base_de_conhecimento_esta_vazia():
    service = ChatService(FakeEmbedder(), FakeVectorStoreEmpty(), FakeLLM())

    answer = service.ask("O que é o VAAR?")

    assert "não foi indexada" in answer.text.lower() or "índice" in answer.text.lower()
    assert answer.sources == []
    assert answer.context_found is False


def test_retorna_resposta_e_fontes_quando_ha_contexto_relevante():
    retrieved = [RetrievedChunk(chunk=_make_chunk(), score=0.9)]
    llm = FakeLLM(response="O VAAR é a complementação do FUNDEB.")
    service = ChatService(FakeEmbedder(), FakeVectorStoreWithData(retrieved), llm)

    answer = service.ask("O que é o VAAR?")

    assert answer.text == "O VAAR é a complementação do FUNDEB."
    assert len(answer.sources) == 1
    assert answer.sources[0].title == "Documento"
    assert answer.context_found is True


def test_ignora_chunks_com_score_abaixo_do_minimo():
    retrieved = [RetrievedChunk(chunk=_make_chunk(), score=0.01)]
    service = ChatService(FakeEmbedder(), FakeVectorStoreWithData(retrieved), FakeLLM())

    answer = service.ask("Pergunta qualquer")

    assert answer.sources == []
    assert answer.context_found is False


def test_deduplica_fontes_repetidas():
    retrieved = [
        RetrievedChunk(chunk=_make_chunk(text="trecho 1"), score=0.9),
        RetrievedChunk(chunk=_make_chunk(text="trecho 2"), score=0.8),
    ]
    service = ChatService(FakeEmbedder(), FakeVectorStoreWithData(retrieved), FakeLLM())

    answer = service.ask("Pergunta qualquer")

    assert len(answer.sources) == 1


def test_legislacao_tem_prioridade_sobre_documento_interno():
    retrieved = [
        RetrievedChunk(chunk=_make_chunk(text="regra interna"), score=0.80),
        RetrievedChunk(chunk=_make_law_chunk(), score=0.75),
    ]
    service = ChatService(
        FakeEmbedder(), FakeVectorStoreWithData(retrieved), FakeLLM(), top_k=2
    )

    answer = service.ask("O que diz a lei?")

    assert answer.sources[0].path == "legislacao/lei.md"


def test_legislacao_ocupa_as_vagas_reservadas_do_contexto():
    retrieved = [
        RetrievedChunk(chunk=_make_chunk(path="a.md", text="interno A"), score=0.90),
        RetrievedChunk(chunk=_make_chunk(path="b.md", text="interno B"), score=0.89),
        RetrievedChunk(chunk=_make_law_chunk(path="legislacao/l1.md"), score=0.80),
        RetrievedChunk(chunk=_make_law_chunk(path="legislacao/l2.md"), score=0.79),
    ]
    service = ChatService(
        FakeEmbedder(),
        FakeVectorStoreWithData(retrieved),
        FakeLLM(),
        top_k=3,
        legislation_min_slots=2,
    )

    answer = service.ask("O que diz a lei?")
    paths = [source.path for source in answer.sources]

    assert paths[:2] == ["legislacao/l1.md", "legislacao/l2.md"]


def test_bonus_de_legislacao_ajuda_a_lei_a_passar_do_corte():
    retrieved = [RetrievedChunk(chunk=_make_law_chunk(), score=0.20)]
    service = ChatService(
        FakeEmbedder(),
        FakeVectorStoreWithData(retrieved),
        FakeLLM(),
        min_relevance_score=0.25,
        legislation_boost=0.12,
    )

    answer = service.ask("O que diz a lei?")

    assert answer.context_found is True
    # O score exibido é a similaridade original, não a inflada pelo bônus.
    assert answer.sources[0].relevance_score == 0.2


def test_score_exibido_ignora_o_bonus_para_documento_interno():
    retrieved = [RetrievedChunk(chunk=_make_chunk(), score=0.9)]
    service = ChatService(FakeEmbedder(), FakeVectorStoreWithData(retrieved), FakeLLM())

    answer = service.ask("Pergunta qualquer")

    assert answer.sources[0].relevance_score == 0.9


def test_lei_irrelevante_nao_toma_vaga_de_documento_muito_mais_relevante():
    """Pergunta sobre o produto não deve devolver só legislação."""
    retrieved = [
        RetrievedChunk(chunk=_make_chunk(path="uaiso.md", text="o Uai Sô é"), score=0.90),
        RetrievedChunk(chunk=_make_law_chunk(path="legislacao/l1.md"), score=0.40),
    ]
    service = ChatService(
        FakeEmbedder(),
        FakeVectorStoreWithData(retrieved),
        FakeLLM(),
        top_k=2,
        legislation_min_slots=2,
        legislation_slot_max_gap=0.15,
    )

    answer = service.ask("O que é o sistema Uai Sô?")

    assert answer.sources[0].path == "uaiso.md"


def test_limita_chunks_do_mesmo_dispositivo_no_contexto():
    """Lei alteradora cita a alterada: sem cap, o top_k vira cópias do mesmo artigo."""
    def art(n, i):
        return _make_law_chunk(
            path=f"legislacao/l{n}.md", text=f"[Lei — Art. 2º]\ntrecho {i} do art 2"
        )

    retrieved = [
        RetrievedChunk(chunk=art(1, 1), score=0.90),
        RetrievedChunk(chunk=art(1, 2), score=0.89),
        RetrievedChunk(chunk=art(1, 3), score=0.88),
        RetrievedChunk(chunk=art(1, 4), score=0.87),
        RetrievedChunk(
            chunk=_make_law_chunk(
                path="legislacao/anexo.md", text="[Lei — ANEXO III]\nIE = IQEi"
            ),
            score=0.50,
        ),
    ]
    service = ChatService(
        FakeEmbedder(),
        FakeVectorStoreWithData(retrieved),
        FakeLLM(),
        top_k=3,
        max_chunks_per_dispositivo=2,
    )

    answer = service.ask("Como se calcula o IE?")
    paths = [s.path for s in answer.sources]

    # Sem o cap, os 3 slots seriam todos do art. 2º e o anexo ficaria de fora.
    assert "legislacao/anexo.md" in paths


def _anexo_chunk(path="legislacao/l1.md", numeral="III", text="IE = IQEi"):
    return DocumentChunk(
        id=f"anexo-{numeral}-{path}",
        text=f"[Lei — ANEXO {numeral} — Índice de Educação]\n{text}",
        source_title="Lei",
        source_path=path,
        source_type=SourceType.LEGISLACAO,
        dispositivo=f"ANEXO {numeral}",
    )


def _artigo_que_remete(numeral="III"):
    return _make_law_chunk(
        path="legislacao/l1.md",
        text=f"[Lei — Art. 2º]\nO índice será calculado na forma do Anexo {numeral} desta lei.",
    )


def test_segue_remissao_a_anexo_citada_no_artigo():
    """O artigo em prosa vence o anexo por similaridade; a remissão traz o anexo."""
    anexo = _anexo_chunk()
    store = FakeVectorStoreWithData(
        [RetrievedChunk(chunk=_artigo_que_remete(), score=0.80)],
        por_dispositivo={"ANEXO III": [RetrievedChunk(chunk=anexo, score=0.41)]},
    )
    service = ChatService(FakeEmbedder(), store, FakeLLM(), top_k=3)

    answer = service.ask("Como é calculado o Índice de Educação?")
    prompt = answer_prompt(store, service)

    assert store.dispositivos_consultados == ["ANEXO III"]
    assert "IE = IQEi" in prompt


def answer_prompt(store, service):
    """Texto do prompt montado na última chamada ao LLM."""
    return service._llm_client.last_messages[-1].content


def test_expansao_coleta_multiplos_anexos_de_uma_remissao():
    store = FakeVectorStoreWithData(
        [RetrievedChunk(chunk=_artigo_que_remete("I, III e V"), score=0.80)],
        por_dispositivo={
            "ANEXO I": [RetrievedChunk(chunk=_anexo_chunk(numeral="I"), score=0.40)],
            "ANEXO III": [RetrievedChunk(chunk=_anexo_chunk(numeral="III"), score=0.40)],
            "ANEXO V": [RetrievedChunk(chunk=_anexo_chunk(numeral="V"), score=0.40)],
        },
    )
    service = ChatService(
        FakeEmbedder(), store, FakeLLM(), top_k=3, reference_expansion_max=2
    )

    service.ask("Quais os critérios?")

    # Respeita o teto: para nos dois primeiros anexos citados.
    assert store.dispositivos_consultados == ["ANEXO I", "ANEXO III"]


def test_nao_reexpande_anexo_que_ja_esta_no_contexto():
    anexo = _anexo_chunk()
    store = FakeVectorStoreWithData(
        [
            RetrievedChunk(chunk=_artigo_que_remete(), score=0.80),
            RetrievedChunk(chunk=anexo, score=0.60),
        ],
        por_dispositivo={"ANEXO III": [RetrievedChunk(chunk=anexo, score=0.41)]},
    )
    service = ChatService(FakeEmbedder(), store, FakeLLM(), top_k=3)

    service.ask("Como é calculado o Índice de Educação?")

    assert store.dispositivos_consultados == []


def test_expansao_desligada_nao_consulta_dispositivos():
    store = FakeVectorStoreWithData(
        [RetrievedChunk(chunk=_artigo_que_remete(), score=0.80)],
        por_dispositivo={"ANEXO III": [RetrievedChunk(chunk=_anexo_chunk(), score=0.41)]},
    )
    service = ChatService(
        FakeEmbedder(), store, FakeLLM(), top_k=3, reference_expansion_max=0
    )

    service.ask("Como é calculado o Índice de Educação?")

    assert store.dispositivos_consultados == []


def test_texto_sem_remissao_nao_dispara_expansao():
    store = FakeVectorStoreWithData(
        [RetrievedChunk(chunk=_make_law_chunk(text="[Lei — Art. 1º]\nTexto sem remissão."), score=0.80)]
    )
    service = ChatService(FakeEmbedder(), store, FakeLLM(), top_k=3)

    service.ask("Pergunta qualquer")

    assert store.dispositivos_consultados == []
