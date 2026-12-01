# Manifesto de release — pse-suite v0.21.0

> Gerado a partir de `pse --manifesto`. **Sem tag**: criar tag/release é decisão do dono
> (comando pronto no fim deste arquivo). O manifesto versionado é o registro.

```
pse-suite v0.21.0 — toda check tem capability; o bundle lê do catálogo

suite_version   : 0.21.0
schema_version  : laudo-pse-1.0
catalog_hash    : c5e0c2573812efdd8d07def79e700545102f69654bbd5c421acc320d4eeaeab0
checks          : 58 implementados, 0 previstos
capabilities    : 58 de 58, únicas
Autoprova       : OK
```

## O que mudou

1. **`capability` nos 58 checks** (`pse/data/checks-catalog.yaml`). String estável
   `<pilar>.<fato-em-kebab-case>`, única por check. As 30 já usadas pelo adaptador
   v0.3.0 foram mantidas **idênticas** (contrato); 28 são novas: E-11, E-12, E-13,
   P-13..P-20, P-22..P-24, S-09..S-22.
2. **Schema `pse/schemas/checks-catalog-1.0.json`** valida o catálogo de checks
   (`capability` obrigatória, formato e pilar). *Nota:* o `catalog-1.0.json`
   pré-existente descreve o catálogo de **dados do consumidor** (P-04), não o de
   checks; por isso o schema novo tem outro nome, em vez de contaminar aquele.
3. **Adaptador `evidence_bundle_v1`** lê a capability do catálogo; o dict
   `CHECK_CAPABILITIES` foi removido. Check sem capability ou fora do catálogo
   levanta `AdapterError` — nunca mais `unknown.unknown`.
4. **`pse evidence-bundle`** integrado ao `pse/cli.py` (subcomando; as flags de
   `pse --path` não mudaram).
5. README corrigido ("33 de 33" → 58 de 58) e docs do adaptador atualizadas.

## Prova

- `tests/contract/test_capabilities.py`: 58/58 únicas e bem formadas; nenhum bundle
  com `unknown.unknown`; mutação que apaga uma capability reprova o adaptador **e**
  o schema; duplicata é detectada; CLI integrada.
- A suíte **não cita ISO/NIST** (teste guarda o catálogo).

## Buraco honesto

- `capability` é identificador de **fato**, não de conformidade. Renomear uma é quebra
  de contrato (exige bump e nota aqui).
- `catalog_hash` muda com este release (o catálogo é parte da régua).

## Depende do dono

A tag pública parou na v0.3.0 (pendência citada no TPF). Para publicar:

```bash
git tag -a v0.21.0 -m "pse-suite v0.21.0" <commit-do-merge> && git push origin v0.21.0
```
