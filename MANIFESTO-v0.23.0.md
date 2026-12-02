# Manifesto de release — pse-suite v0.23.0

> Sem tag (decisão do dono). Empilhado sobre a v0.22.1 (PR #6).

catalog_hash : c5e0c2573812efdd8d07def79e700545102f69654bbd5c421acc320d4eeaeab0 (inalterado)

## O que mudou
- `pse eventlog`: laudos (+ registro de triagem em JSON Lines) → log de eventos no esquema `event-log-1.0` para process mining.
- `case_id` = `pseFinding/v1` do SARIF, pela **mesma função** (`pse.sarif.finding_fingerprints`); o mesmo achado em dois commits é o mesmo caso.
- `detectado` só no primeiro laudo do caso; `reaberto` se voltar depois de `resolvido`; demais atividades vêm da triagem.
- Ator sempre por papel (enum); registro de triagem com campos fechados: nome/texto livre são recusados; nenhum dado do achado vai ao log.
- `pse/schemas/event-log-1.0.json` = cópia idêntica de `docs/processos/event-log.schema.json` (teste guarda a igualdade).

## Prova
`tests/test_eventlog.py` (21): esquema, igualdade com o SARIF, dois commits, reaberto, 9 entradas inválidas, sem dado pessoal, CLI.

## Buracos honestos
- `detectado` repetido por laudo não é emitido (caso aberto); `resolvido` automático (achado que some do laudo) **não** é inferido — vem só da triagem.
- Laudo de alvo fora de git exige `--commit`.
- `pre_class` só entra pelo registro de triagem (o laudo não carrega a pré-classe do DMN-2).
