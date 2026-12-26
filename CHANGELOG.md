# Changelog

## 0.4.2 - Declaracao de BYP-01..05 no catalogo de checks

### Alterado

- `checks-catalog.yaml` declara os detectores `BYP-01..05`
  (`bypass_scanners`) fora de `checks:`, com guarda de paridade entre o
  catalogo e os detectores implementados. Sem mudanca de comportamento dos
  detectores nem do laudo.

## 0.4.1 - Correcao do BYP-01 em downgrade() Alembic e diagnostico de TRI-01

### Corrigido

- `BYP-01` (`bypass_scanners`): o `USING (true)` recriado de proposito dentro
  de `def downgrade()` de migracao Alembic deixa de ser falso positivo
  `critical`. A excecao e AST e estreita: exige modulo de migracao (par de topo
  `upgrade`+`downgrade` com `revision`/`op`/import de `alembic`) e cobre apenas
  o corpo literal de `downgrade()`. `upgrade()`, funcao auxiliar chamada de
  `downgrade()`, nivel de modulo e `.sql` continuam `critical`.
- `TRI-01` (`triage_expiry`): item cujo status menciona aceite/risco/excecao
  mas nao usa o vocabulario canonico (`aceite_de_risco`/`risk_accepted`) deixa
  de passar mudo; vira `review_status_unknown` (`high`), Never-Echo. Status
  operacional (ex.: `aberto`, `corrigido`) continua ignorado e status
  desconhecido continua nao silenciando aceite.

## 0.4.0 - Extensoes contract-aware (BTV, TRI, BYP)

Nota de versao: a versao do pacote foi realinhada de 0.24.0 para 0.4.0 para casar com o trem de releases do GitHub (v0.3.0 -> v0.4.0). A numeracao interna anterior, ate 0.24.0, nao foi publicada como release.

Tudo e opt-in por presenca de arquivo ou flag. Repositorios que nao usam a BTV
Suite recebem o mesmo laudo de antes, com o mesmo exit code.

### Adicionado

- `BTV-01..03` (modulo `btv_manifest`): estrutura do `btv.host.manifest.v1`,
  path traversal, existencia fisica, consistencia entre pilares adotados e
  caminhos de contrato (`BTV-01`); pinagem sem `main`, branch solta ou `.dev`
  (`BTV-02`); job de auditoria com skip silencioso quando falta secret
  (`BTV-03`). Auto-ativado quando existe `btv.manifest.json`.
- `BTV-04`: aviso quando `catalog.yaml` legado e `btv.data.catalog.v1`
  coexistem; `high` em divergencia de `sensitive_pii` ou de `dpa_status`.
- `TRI-01..03` (modulo `triage_expiry`): aceite de risco em `triagem.yaml` sem
  data de revisao ou com data impossivel (`TRI-01`); vencido, revogando o
  silenciamento (`TRI-02`); dentro da janela de aviso (`TRI-03`).
- Ponte `btv.data.catalog.v1` (modulo `data_catalog_bridge`), leitor JSON puro
  sem import de pilar `btv-*`: `P-04`, `P-05`, `S-22` e `S-04`, cruzando com a
  triagem (aceite vigente silencia, vencido reativa).
- `BYP-01..05` (modulo `bypass_scanners`): `USING (true)` em policies,
  float em campo financeiro, credencial operacional em rota publica, parser
  sem `allow_abbrev=False` e log com identificador sensivel. Never-Echo:
  so `path`, `line`, `code`, `severity` e `symbol`. Supressao auditavel por
  `pse-ignore: BYP-0X reason=<motivo>` ou aceite datado em `triagem.yaml`.
- Flags: `--as-of`, `--warn-days`, `--data-catalog`, `--scan-bypass`.
- CI: `ruff check`, `ruff format --check`, matriz Python 3.11, 3.12 e 3.13,
  scan `anti-leak` e job `smoke-install` em venv limpo.

### Alterado

- Todo `argparse.ArgumentParser` do pacote usa `allow_abbrev=False`: flags
  abreviadas passam a ser recusadas (exit 2).

### Compatibilidade

- Os achados novos ficam em `relatorios.extensoes_v040`; `findings`, o catalogo
  de checks, SARIF e eventlog nao mudam.
- Os codigos `P-04`, `P-05`, `S-22` e `S-04` da ponte rotulam o que o catalogo
  BTV prova; os checks de mesmo ID da regua legada continuam intactos.
