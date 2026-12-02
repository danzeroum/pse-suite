# Exportador SARIF (`pse sarif`)

```bash
pse --path . --output laudo.json          # a auditoria (inalterada)
pse sarif --input laudo.json --output pse.sarif
```

Gera **SARIF 2.1.0** a partir do `laudo-pse-1.0`, validado contra o esquema OASIS
vendorizado em `pse/schemas/vendor/` (sem rede; ver o README de lá).

## Mapeamento

| Laudo | SARIF |
|---|---|
| `finding.check_id` | `result.ruleId` (e `rules[].id`: as 58 regras do catálogo) |
| pilar, domínio, `base_legal`, `capability` | `rules[].properties` (`pilar`, `dominio`, `base_legal`, `capability`) |
| `CRITICO` / `ALTO` | `level: error` |
| `MEDIO` | `level: warning` |
| `BAIXO` / `INFO` | `level: note` |
| `arquivo:linha` | `locations[].physicalLocation` (`%SRCROOT%`) |
| — | `partialFingerprints["pseFinding/v1"]`: hash de regra+arquivo+título+ordinal; **não usa a linha**, então sobrevive a deslocamentos de código |
| `checks_indeterminados` | `invocations[0].toolExecutionNotifications` (`estado: indeterminado`, `level: error`) |
| `checks_pulados`, `checks_nao_habilitados`, `packs_fora_de_escopo`, `packs_desabilitados` | notifications (`estado` correspondente) |
| `alcance.alcance_parcial` / `alcance.fora_de_alcance` | notifications `auditado_parcial` / `fora_de_alcance` |

## O que ele NÃO faz

* **Ausência de `result` não é conformidade.** Sem result para um check significa
  "sem achado *onde olhou*"; o que não foi decidido/olhado está nas notifications e em
  `run.properties.checks_executados`. Quem consome deve olhar as duas coisas.
* **Nunca exporta `snippet`**; o localizador é `arquivo:linha`. Todo texto passa por `pse.sanitize`.
* **Não cita ISO/NIST.** A tradução para normas vive fora da suíte.

## Limite de 5.000 results (GitHub)

O GitHub aceita até 5.000 results por upload (confira a documentação atual do code scanning;
é um limite do serviço, não da suíte). Acima disso o exportador mantém os 5.000 **mais severos**,
imprime `AVISO` no stderr, registra uma notification `estado: truncado` e marca
`run.properties.truncated: true`. Todos os achados seguem no laudo. `--max-results N` ajusta o teto.

## Workflow de exemplo (GitHub Actions)

```yaml
name: PSE
on: [pull_request]
permissions:
  contents: read
  security-events: write   # exigido pelo upload-sarif
jobs:
  pse:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11" }
      - run: pip install pse-suite==0.22.1   # pine a versão (COMO-ADOTAR)
      - name: Auditar
        run: pse --path . --config tests/qa/pse-config.yaml --output laudo.json
        continue-on-error: true   # o gate de bloqueio é o exit code, avaliado depois
        id: pse
      - run: pse sarif --input laudo.json --output pse.sarif
      - uses: github/codeql-action/upload-sarif@v3
        if: always()
        with: { sarif_file: pse.sarif, category: pse-suite }
      - name: Gate (fail-closed)
        if: steps.pse.outcome == 'failure'
        run: exit 1
```

> O `continue-on-error` aqui só adia o gate para depois do upload; o job continua falhando
> pelo último passo. Não use isso para *ignorar* o exit code da suíte.
