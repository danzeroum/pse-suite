# Manifesto de release — pse-suite v0.22.0

> Sem tag (decisão do dono). Empilhado sobre a v0.21.0 (PR da Fase 1).

```
pse-suite v0.22.0 — pse sarif

suite_version : 0.22.0
catalog_hash  : c5e0c2573812efdd8d07def79e700545102f69654bbd5c421acc320d4eeaeab0   (inalterado: a régua e os checks não mudaram)
checks        : 58 implementados, 58 capabilities
```

## O que mudou
- `pse sarif --input laudo.json --output pse.sarif` → SARIF 2.1.0 (`pse/sarif.py`).
- Esquema SARIF 2.1.0 (OASIS, errata 01) **vendorizado** em `pse/schemas/vendor/` com fonte,
  versão e SHA-256; testes sem rede; alterar o esquema reprova o teste.
- `docs/SARIF.md`: mapeamento, limites e workflow `upload-sarif`.
- 24 testes (`tests/test_sarif.py`): positivo, negativo e mutação.

## Decisões
- `ruleId` = ID do check; `rule.properties` = pilar, domínio, base_legal, capability. Sem ISO/NIST.
- CRITICO/ALTO→error; MEDIO→warning; BAIXO/INFO→note.
- `partialFingerprints["pseFinding/v1"]` = hash(regra, arquivo, título, ordinal) — **sem a linha**.
- Indeterminado, pulado, não habilitado, pack fora de escopo, **fora de alcance** e **auditado parcial**
  vão em `toolExecutionNotifications` com `estado`. Ausência de result ≠ conformidade (aviso em `run.properties`).
- `snippet` nunca é exportado; texto sanitizado por `pse.sanitize`.
- >5.000 results: mantém os mais severos, avisa (stderr + notification + `truncated`).

## Buracos honestos
- Finding **sem** `arquivo` sai sem `locations`; não verifiquei como o GitHub trata resultado sem
  localização (pode descartá-lo na UI). Todos esses estão no SARIF e no laudo.
- O limite de 5.000 vem da documentação do GitHub como eu a conheço; **não conferi online nesta sessão** — confirme.
- Validação é contra o esquema JSON; não testei o upload real (sem rede/credencial).

## Depende do dono
Tag/release `v0.22.0` (e `v0.21.0`); pin do consumidor no workflow de exemplo.
