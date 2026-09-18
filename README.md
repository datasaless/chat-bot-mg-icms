# 🎓 Chatbot RAG — FUNDEB, VAAR & ICMS Educacional (MG)

Chatbot com **RAG (Retrieval-Augmented Generation)** que responde perguntas
conceituais sobre FUNDEB, VAAR, ICMS Educacional, indicadores e legislação
de Minas Gerais, com base na documentação do projeto **Uai Sô** (PI-V) e no
texto oficial das normas que fundamentam o domínio.

> Este é um projeto **novo e independente**. O repositório do Uai Sô é usado
> apenas como **fonte de documentação** (README, notas de continuação) para
> alimentar a base de conhecimento do RAG — o chatbot não reutiliza nem
> depende do código do Uai Sô em tempo de execução.

## Índice

- [Arquitetura](#arquitetura)
- [Base de conhecimento](#base-de-conhecimento)
- [Recuperação: por que a legislação tem tratamento próprio](#recuperação-por-que-a-legislação-tem-tratamento-próprio)
- [Justificativa das escolhas de stack](#justificativa-das-escolhas-de-stack)
- [Como rodar](#como-rodar)
- [Configuração](#configuração)
- [Custo estimado](#custo-estimado)
- [Latência estimada](#latência-estimada)
- [Método de avaliação](#método-de-avaliação)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Limitações e próximos passos](#limitações-e-próximos-passos)

## Arquitetura

```
Usuário
   │
   ▼
Streamlit (app.py) ── interface de chat, histórico, loading, erros, fontes
   │
   ▼
ChatService (src/chat) ── orquestra o caso de uso "responder pergunta"
   │
   ├──► EmbeddingModel (SentenceTransformer, local) ─┐
   │                                                  │
   ├──► VectorStore (ChromaDB, local/persistente) ◄───┘  recuperação semântica
   │        gerado 1x por: python -m src.ingestion.build_index
   │        a partir de data/source_docs/ (docs do Uai Sô + legislação)
   │
   ├──► rerank: boost de legislação, vagas reservadas, teto por dispositivo,
   │            expansão de remissão  (ver seção "Recuperação")
   │
   └──► LLMClient (Groq API, padrão | Ollama, alternativa local)
            gera a resposta final com base apenas no contexto recuperado
            └──► answer_format: normaliza LaTeX para o dialeto do Streamlit
```

Princípios seguidos:

- **Ports & Adapters (DDD leve)**: `src/domain/ports.py` define os
  contratos (`EmbeddingModel`, `VectorStore`, `LLMClient`); as
  implementações concretas (Chroma, sentence-transformers, Groq, Ollama)
  vivem em módulos separados e são plugadas via `src/chat/factory.py`.
  Trocar Groq por Ollama, ou Chroma por outro banco vetorial, não exige
  tocar em `chat_service.py` nem em `app.py`.
- **Ingestão separada da consulta**: `src/ingestion/build_index.py` roda
  uma única vez (ou sempre que a documentação mudar) e persiste os
  embeddings em disco (`data/chroma_db/`). O chat nunca reprocessa os
  documentos a cada pergunta.
- **Sem alucinação de cálculos**: o LLM nunca faz contas de repasse por
  município — o prompt de sistema o instrui a redirecionar esse tipo de
  pergunta para a calculadora do Uai Sô, e a responder apenas com base no
  contexto recuperado, dizendo explicitamente quando não sabe.
- **A lei é a fonte de verdade**: quando um documento de produto e o texto
  legal falam do mesmo assunto, a recuperação privilegia a lei, e a resposta
  cita o dispositivo (artigo, parágrafo, anexo).

## Base de conhecimento

Tudo em `data/source_docs/` é indexado recursivamente. A pasta tem duas
naturezas de documento, e essa distinção é usada na recuperação
(`SourceType` em `src/domain/entities.py`):

| Caminho | `SourceType` | Conteúdo |
|---|---|---|
| `uaiso_readme.md` | `GERAL` | Visão geral do sistema Uai Sô, páginas, fluxo de dados |
| `uaiso_continuacao.md` | `GERAL` | Estado do projeto, fórmulas **como implementadas** (`Repasse_ICMS`, `CoefVAAR`, `ValorVAAR`), como adicionar um ano |
| `legislacao/ec_108_2020.md` | `LEGISLACAO` | Emenda Constitucional nº 108/2020 (federal) |
| `legislacao/lei_14113_2020_fundeb.md` | `LEGISLACAO` | Lei nº 14.113/2020 — Fundeb; Art. 14 = VAAR (federal) |
| `legislacao/lei_18030_2009_robin_hood.md` | `LEGISLACAO` | Lei nº 18.030/2009 — Lei Robin Hood, texto consolidado (MG) |
| `legislacao/lei_24431_2023.md` | `LEGISLACAO` | Lei nº 24.431/2023 — ICMS Educacional; Anexo II = fórmula do IQE (MG) |
| `legislacao/LEIA-ME.md` | `LEGISLACAO` | Índice das normas e nota sobre o texto consolidado |

Os textos originais, como copiados dos portais oficiais e antes da
normalização, ficam em `data/source_docs_raw/` — **fora** da árvore indexada,
apenas para rastrear a procedência de cada norma.

Não há documento de paráfrase das regras: as fórmulas e condicionalidades são
respondidas a partir do texto legal, e `uaiso_continuacao.md` descreve só o
que é decisão de implementação. Isso evita o risco de o bot citar uma versão
resumida — e eventualmente mais restritiva — de uma regra que a lei enuncia
de outro jeito.

## Recuperação: por que a legislação tem tratamento próprio

Indexar lei junto com documentação de produto quebra o RAG ingênuo de quatro
maneiras. Cada uma tem uma contramedida no código:

| Problema observado | Contramedida | Onde |
|---|---|---|
| Chunk órfão: um `§ 4º ...` recuperado sozinho não dizia a que artigo pertencia, então o LLM não tinha como citar o dispositivo | Chunking pela estrutura do texto legal (artigo, parágrafo, inciso, alínea, anexo), com cabeçalho de âncora legal em cada chunk: `[Lei nº 18.030/2009 — Art. 2º]` | `src/ingestion/legal_chunker.py` |
| A paráfrase do produto ganhava da lei por similaridade, porque usa o mesmo vocabulário da pergunta | `legislation_boost` somado ao score dos chunks de `legislacao/` antes de filtrar e ordenar | `chat_service.py` |
| Perguntas jurídicas vinham respondidas só por doc de produto | `legislation_min_slots` reserva as primeiras posições do contexto para a lei — com `legislation_slot_max_gap` como guarda, para a vaga não ser ocupada por lei irrelevante em pergunta sobre o sistema | `chat_service.py` |
| Lei alteradora e lei alterada repetem o mesmo parágrafo, e as cópias consumiam o `top_k` inteiro | `max_chunks_per_dispositivo` limita chunks do mesmo artigo/anexo no contexto | `chat_service.py` |
| Um artigo que diz "na forma do Anexo III" não trazia o anexo, que por similaridade ficava de fora | Expansão de remissão: o rótulo do dispositivo é gravado como metadado na ingestão e o anexo citado é buscado **por rótulo**, sem depender de embedding | `chat_service._expand_references` |

Há ainda `src/generation/answer_format.py`: os modelos alternam entre várias
convenções de LaTeX para a mesma fórmula e o `st.markdown` só renderiza
`$`/`$$`. O prompt pede `$$`, mas instrução de formato é probabilística — a
normalização é a rede de segurança determinística por cima dela.

## Justificativa das escolhas de stack

| Decisão | Escolha | Por quê |
|---|---|---|
| LLM | **Groq API** (`openai/gpt-oss-120b`) | Inference em hardware próprio (LPU) com centenas de tokens/s — latência muito baixa; tier gratuito sem cartão de crédito; preço por token entre os mais baixos do mercado (US$0,15/US$0,60 por milhão de tokens). `openai/gpt-oss-20b` é uma alternativa ainda mais rápida e barata (US$0,075/US$0,30 por milhão), caso a velocidade importe mais que a qualidade da resposta. Alternativa local via **Ollama** já implementada atrás da mesma interface (`LLMClient`), bastando trocar `LLM_PROVIDER=ollama` no `.env` — útil se não houver internet ou se quiser custo zero mesmo no free tier. |
| Embeddings | `sentence-transformers` (`paraphrase-multilingual-MiniLM-L12-v2`), local | Modelo leve (~120 MB), multilíngue (essencial para PT-BR), roda em CPU em milissegundos e sem custo por chamada — evita pagar por embeddings a cada ingestão. Satura em ~128 tokens, o que motivou o chunk pequeno e bem ancorado do `legal_chunker` em vez de chunk maior. |
| Banco vetorial | **ChromaDB** (persistência local em arquivo) | Embarcado, sem servidor externo, gratuito, simples de configurar — adequado ao volume deste projeto e ao requisito de deploy local. Suporta metadados por chunk, o que viabiliza o filtro por dispositivo e a expansão de remissão. |
| Interface | **Streamlit** | Interface web mínima, mesma tecnologia do projeto Uai Sô, permite construir um chat funcional (histórico, loading, tratamento de erro, exibição de fontes) em poucas linhas. |
| Arquitetura | DDD leve (ports & adapters) + Clean Code | Mantém RAG, geração de texto e interface desacoplados, o que facilita testes automatizados e a troca futura de provedor de LLM/embeddings sem retrabalho. |

## Como rodar

### 1. Pré-requisitos

- Python 3.10+
- Uma chave de API gratuita da Groq: crie em https://console.groq.com/keys
  (ou, alternativamente, o [Ollama](https://ollama.com) instalado e rodando
  localmente, caso prefira `LLM_PROVIDER=ollama`).
- ~500 MB livres em disco: o modelo de embeddings (~120 MB) é baixado no
  primeiro uso e o índice do Chroma é persistido localmente.

### 2. Instalação

```bash
git clone <URL_DESTE_REPOSITORIO>
cd chat-bot-mg-icms
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Configuração

```bash
cp .env.example .env
# edite o .env e cole sua GROQ_API_KEY
```

### 4. Construir o índice (ingestão) — rodar 1x, ou sempre que atualizar os docs

```bash
python -m src.ingestion.build_index
```

Isso lê tudo em `data/source_docs/`, aplica o chunker adequado a cada tipo de
documento (estrutural para legislação, por janela para os demais), gera
embeddings localmente e persiste no ChromaDB (`data/chroma_db/`).

> A ingestão **recria** a coleção. Sempre que adicionar, editar ou remover um
> arquivo em `data/source_docs/`, rode este comando de novo — senão o chat
> continua respondendo pelo índice antigo e pode citar um arquivo que não
> existe mais.

### 5. Rodar a aplicação

```bash
streamlit run app.py
```

Acesse `http://localhost:8501`.

### 6. (Opcional) Rodar a avaliação automatizada

```bash
python -m tests.eval_qa
```

## Configuração

Todas as variáveis abaixo são lidas de `.env` por `src/config/settings.py` e
têm padrão razoável — o `.env` só precisa da `GROQ_API_KEY`.

| Variável | Padrão | O que faz |
|---|---|---|
| `LLM_PROVIDER` | `groq` | `groq` (API) ou `ollama` (100% local) |
| `GROQ_API_KEY` | — | Chave da Groq; obrigatória com `LLM_PROVIDER=groq` |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Modelo na Groq |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Endereço do Ollama local |
| `OLLAMA_MODEL` | `llama3.1:8b` | Modelo no Ollama |
| `EMBEDDING_MODEL` | `paraphrase-multilingual-MiniLM-L12-v2` | Modelo de embeddings (local) |
| `RAG_TOP_K` | `6` | Chunks enviados como contexto ao LLM |
| `RAG_CHUNK_SIZE` | `500` | Tamanho do chunk (janela), em caracteres |
| `RAG_CHUNK_OVERLAP` | `100` | Sobreposição entre chunks de janela |
| `RAG_MIN_SCORE` | `0.15` | Similaridade mínima para um chunk entrar no contexto |
| `RAG_LEGISLATION_BOOST` | `0.12` | Acréscimo no score dos chunks de `legislacao/` |
| `RAG_LEGISLATION_MIN_SLOTS` | `3` | Vagas do contexto reservadas para legislação |
| `RAG_LEGISLATION_SLOT_GAP` | `0.15` | Distância máxima do melhor candidato para a lei ocupar vaga reservada |
| `RAG_CANDIDATE_MULTIPLIER` | `3` | Candidatos buscados antes do rerank (`top_k` × fator) |
| `RAG_MAX_POR_DISPOSITIVO` | `2` | Teto de chunks do mesmo artigo/anexo no contexto |
| `RAG_EXPANSAO_REMISSAO` | `4` | Chunks que a expansão de remissão pode acrescentar (`0` desliga) |

## Custo estimado

Com o Groq (`openai/gpt-oss-120b`, US$0,15 / US$0,60 por milhão de
tokens de entrada/saída):

- Uma interação típica (pergunta + ~6 trechos de contexto + resposta) usa
  aproximadamente 600–1.000 tokens de entrada e 150–300 de saída.
- Custo por pergunta: **≈ US$0,0002–0,0003** (uma fração de centavo de
  dólar) — confirmado na prática pelo `tests/eval_qa.py`, que mediu
  ≈US$0,0002 para um lote de 6 perguntas.
- O tier gratuito da Groq (sem cartão) já cobre um volume alto de perguntas
  para fins de demonstração e uso pessoal, sem custo algum.
- Os embeddings (sentence-transformers) rodam localmente e têm **custo
  zero**, independentemente do volume de perguntas — inclusive na ingestão
  das ~170 KB de texto legal.
- Usando `LLM_PROVIDER=ollama`, o custo de inferência também é zero
  (limitado apenas pelo hardware local).

## Latência estimada

- **Recuperação (embeddings + busca no Chroma + rerank)**: tipicamente
  < 200ms em CPU comum, para os 543 chunks da base atual. O rerank opera
  sobre `top_k × RAG_CANDIDATE_MULTIPLIER` candidatos já em memória.
- **Geração (Groq, `openai/gpt-oss-120b`)**: ~1–2 segundos para uma
  resposta de 150–300 tokens, dado o throughput de centenas de tokens/s da
  Groq. Medido na prática: latência média de ≈1,3s por pergunta no
  `tests/eval_qa.py`.
- **Latência total por pergunta**: tipicamente entre 1 e 3 segundos. No
  último lote medido: mediana ≈1,3s, média 3,35s — a média é puxada por um
  caso isolado de 10,6s (a pergunta fora de escopo, em que o modelo elabora
  a recusa).
- **Primeira pergunta da sessão** é mais lenta (alguns segundos): carrega o
  modelo de embeddings em memória. O `@st.cache_resource` em `app.py` faz
  isso uma única vez por processo.
- Com Ollama local, a latência passa a depender do hardware disponível
  (pode ser bem mais lenta em máquinas sem GPU).

## Método de avaliação

O arquivo `tests/eval_qa.py` define um conjunto de perguntas-gabarito
("golden set") cobrindo fórmulas, legislação, condicionalidades e
funcionamento do sistema — incluindo uma pergunta propositalmente fora do
escopo, para verificar se o chatbot **recusa responder** quando não há
contexto suficiente (evitando alucinação).

Cada caso declara as palavras-chave esperadas **e** a fonte esperada. Perguntas
normativas exigem que a resposta venha citada da lei correspondente
(`lei_24431_2023.md`, `lei_14113_2020_fundeb.md`), não de um documento de
produto — é assim que a priorização de legislação fica coberta por teste, e
não apenas configurada.

Para cada pergunta, o script mede:

1. **Assertividade** — se a resposta contém pelo menos uma palavra-chave
   esperada **e** cita a fonte correta.
2. **Latência** — tempo de resposta ponta a ponta.
3. **Custo estimado** — tokens aproximados × preço do modelo configurado.

**Resultado da última execução: 4/6 (66,7%), latência média 3,35s, custo do
lote ≈US$0,00017.** Os dois casos que falham estão descritos em
[Limitações](#limitações-e-próximos-passos) — é uma regressão conhecida,
introduzida pela indexação do texto legal integral, não um resultado
estável.

Isso complementa os testes unitários em `tests/` (que usam dublês das
portas do domínio, sem depender de rede ou de modelos reais, e cobrem o
chunker genérico, o chunker legal, o carregador de documentos, os templates
de prompt, a normalização de LaTeX e a lógica de orquestração do
`ChatService`, incluindo rerank e expansão de remissão).

Já `tests/debug_retrieval.py` isola só a recuperação (sem chamar o LLM):
mostra, para um conjunto de perguntas, todos os chunks candidatos com seu
score de similaridade bruto, sem aplicar o limiar `RAG_MIN_SCORE`. Foi essa
ferramenta que revelou um bug real no chunker (títulos curtos seguidos de
tabelas longas geravam dezenas de chunks quase idênticos, que dominavam o
`top_k` e escondiam os trechos corretos) — corrigido, o que na época elevou a
assertividade do golden set de 33% para 100%, com a base menor.

```bash
# Testes unitários (rápidos, sem rede)
pytest tests/ -v

# Diagnóstico de recuperação (scores brutos, sem LLM)
python -m tests.debug_retrieval

# Avaliação fim-a-fim (requer índice construído e API configurada)
python -m tests.eval_qa
```

## Estrutura do projeto

```
chat-bot-mg-icms/
├── app.py                        # Interface Streamlit (chat)
├── requirements.txt
├── .env.example
├── src/
│   ├── domain/
│   │   ├── entities.py           # ChatMessage, DocumentChunk, ChatAnswer, Source, SourceType
│   │   └── ports.py              # Contratos: EmbeddingModel, VectorStore, LLMClient
│   ├── config/
│   │   └── settings.py           # Configuração via .env
│   ├── ingestion/
│   │   ├── document_loader.py    # Lê data/source_docs/ e classifica o SourceType
│   │   ├── chunker.py            # Divisão por janela (função pura)
│   │   ├── legal_chunker.py      # Divisão por dispositivo legal, com âncora
│   │   ├── embedder.py           # Adapter: sentence-transformers
│   │   └── build_index.py        # Pipeline de ingestão (CLI)
│   ├── retrieval/
│   │   └── chroma_store.py       # Adapter: ChromaDB
│   ├── generation/
│   │   ├── prompt_templates.py   # System prompt + montagem do contexto
│   │   ├── answer_format.py      # Normaliza LaTeX para o dialeto do Streamlit
│   │   ├── groq_client.py        # Adapter: Groq API
│   │   └── ollama_client.py      # Adapter: Ollama local
│   └── chat/
│       ├── chat_service.py       # Caso de uso: RAG + rerank + expansão de remissão
│       └── factory.py            # Composition root (monta os adapters)
├── data/
│   ├── source_docs/              # Base de conhecimento indexada (Markdown)
│   │   ├── uaiso_readme.md
│   │   ├── uaiso_continuacao.md
│   │   └── legislacao/
│   │       ├── LEIA-ME.md
│   │       ├── ec_108_2020.md
│   │       ├── lei_14113_2020_fundeb.md
│   │       ├── lei_18030_2009_robin_hood.md
│   │       └── lei_24431_2023.md
│   ├── source_docs_raw/          # Texto oficial bruto (procedência; não indexado)
│   └── chroma_db/                # Índice vetorial persistido (gerado, fora do git)
└── tests/
    ├── test_chunker.py
    ├── test_legal_chunker.py
    ├── test_document_loader.py
    ├── test_prompt_templates.py
    ├── test_answer_format.py
    ├── test_chat_service.py
    ├── debug_retrieval.py        # Diagnóstico de recuperação (scores brutos)
    └── eval_qa.py                # Avaliação fim-a-fim (golden set)
```

## Limitações e próximos passos

- A Groq descontinua modelos com alguma frequência (ex.: `llama-3.3-70b-versatile`
  foi desativado em ago/2026). Se `GROQ_MODEL` retornar erro 404
  `model_not_found`, confira a lista atual em
  [console.groq.com/docs/models](https://console.groq.com/docs/models) e
  atualize a variável no `.env` — o código não precisa mudar.
- A Lei nº 18.030/2009 está indexada em texto consolidado (já com as
  alterações da Lei nº 24.431/2023). A 24.431 é mantida à parte para
  rastrear o que mudou, o que gera redundância entre as duas — mitigada pelo
  teto de chunks por dispositivo, não eliminada.
- **Regressão conhecida — documento de produto soterrado pela lei.** Com o
  texto legal integral indexado, a base passou a ter 494 chunks de legislação
  contra 21 de documentação de produto (96%/4%). Numa pergunta sobre o
  sistema ("quais páginas o Uai Sô oferece?"), os 18 vizinhos mais próximos
  são **todos** de legislação: o chunk correto do `uaiso_readme.md` não entra
  no pool de candidatos, e o bot recusa por falta de contexto. O
  `RAG_LEGISLATION_SLOT_GAP` não protege contra isso, porque ele reordena o
  pool — e o documento certo nunca chegou lá. Medido: pool de 18 → 0 chunks
  `GERAL`; pool de 60 → 1, com similaridade 0,38.
  A correção é reservar cota de candidatos por `SourceType`, com uma busca
  filtrada por `where={"source_type": "geral"}` mesclada ao pool — o mesmo
  padrão que `query_dispositivo` já usa em `chroma_store.py`. Aumentar
  `RAG_CANDIDATE_MULTIPLIER` **não** resolve.
- Pela mesma razão, "quais são as condicionalidades do VAAR?" recupera a Lei
  14.113/2020 (similaridade 0,62) mas não os incisos do Art. 14, §1º, e o bot
  recusa uma pergunta que a base responde.
- A base cobre as quatro normas centrais do domínio. Decretos e resoluções
  estaduais que regulamentam detalhes operacionais do ICMS Educacional não
  estão indexados; perguntas sobre eles devem cair na recusa por falta de
  contexto.
- O chatbot **não** executa cálculos de repasse por município — isso
  permanece na calculadora determinística do Uai Sô, por design.
- Não há autenticação nem persistência de conversas entre sessões.
