# Base legal do Uai Sô — normas indexadas

Esta pasta contém o texto oficial das normas que fundamentam o FUNDEB, o
VAAR e o ICMS Educacional em Minas Gerais.

| Arquivo | Norma | Âmbito |
| --- | --- | --- |
| `ec_108_2020.md` | Emenda Constitucional nº 108, de 26/8/2020 | Federal |
| `lei_14113_2020_fundeb.md` | Lei nº 14.113, de 25/12/2020 (Fundeb) | Federal |
| `lei_18030_2009_robin_hood.md` | Lei nº 18.030, de 12/1/2009 (Lei Robin Hood) | MG |
| `lei_24431_2023.md` | Lei nº 24.431, de 14/9/2023 | MG |

A Lei nº 18.030/2009 está em **texto atualizado (consolidado)**, ou seja, já
incorpora as alterações da Lei nº 24.431/2023. A 24.431 é mantida à parte
apenas para rastrear o que mudou — ao responder sobre a regra em vigor, vale
a redação consolidada da 18.030.

Os textos originais, como copiados dos portais oficiais e antes da
normalização, estão em `data/source_docs_raw/` — fora da árvore indexada.

Para atualizar a base depois de alterar qualquer arquivo desta pasta:

```bash
python -m src.ingestion.build_index
```
