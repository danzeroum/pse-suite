# Manifesto de release — pse-suite v0.24.0

> Sem tag (decisão do dono). Empilhado sobre a v0.23.0 (PR #7).

catalog_hash : c5e0c2573812efdd8d07def79e700545102f69654bbd5c421acc320d4eeaeab0 (inalterado)

## O que mudou
- `pse evidence-bundle --include-scope-coverage`: extensão **opcional e opt-in** `scope_coverage` no evidence-bundle
  (AUDITADO PARCIAL → `partial`, FORA DE ALCANCE → `out_of_scope`; só linguagem + contagem). Contrato: ADR-008 do common-controls.
- Padrão **inalterado**: sem a flag o bundle é idêntico ao da v0.22.1 (compatível com consumidor antigo).

## Prova
`tests/contract/test_scope_coverage.py` (9): opt-in/opt-out, valida no subesquema do contrato, sem caminho/nota/ferramenta,
laudo sem `alcance` não declara nada, coberto pelo hash, CLI, forma igual à referência congelada.

## Buracos honestos
- A cópia do subesquema vive no teste (a suíte não importa o common-controls); a deriva é denunciada pela fixture congelada, não por validação cruzada.
- Só `kind: language`. Outros assuntos de alcance (diretório, check) exigiriam nova versão do campo.
