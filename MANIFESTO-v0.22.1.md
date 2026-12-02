# Manifesto de release — pse-suite v0.22.1

> Sem tag (decisão do dono). Correção do adaptador `evidence-bundle`, achada pela validação ENTRE repositórios.

catalog_hash : c5e0c2573812efdd8d07def79e700545102f69654bbd5c421acc320d4eeaeab0 (inalterado: régua e checks não mudaram)

## O que mudou
1. **Hash canônico do bundle agora segue o ADR-002 do common-controls** (JSON compacto, chaves ordenadas, envelope `evidence_bundle`).
   Antes, todo bundle da pse era recusado pelo verificador: "hash canônico não confere".
2. **`producer.suite_commit` vem do contexto** (`suite_commit`). `artifact.repo_commit` é o commit do *alvo* auditado
   (e é `null` fora de git); usá-lo como commit da suíte declarava proveniência errada.
   O fallback para `repo_commit` permanece só por compatibilidade e está documentado como legado.
3. `repo_commit: null` não derruba mais o fingerprint de evidência.

## Prova
`tests/contract/test_bundle_contrato_comum.py` (vetor dourado do ADR-002 congelado, adulteração muda o hash, commit da suíte vindo do
contexto, laudo sem `repo_commit`). Mutações M26-M35 do adaptador seguem verdes.

## Buraco honesto
O fallback legado ainda aceita o commit do alvo como commit da suíte se o contexto não o trouxer; o common-controls o recusa por
divergir do commit fixado (falha fechada), mas o adaptador não avisa. Remover o fallback quebra a API; decisão do dono.

## Depende do dono
Tags v0.21.0, v0.22.0, v0.22.1.
