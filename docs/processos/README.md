# Processos da prática PSE Suite — BPMN 2.0 e DMN 1.3

Modelos de referência para adotar a PSE Suite e para a seção **Intervenção** do Projeto Técnico (TPF).
Abrem no [bpmn.io](https://demo.bpmn.io) / Camunda Modeler (`.bpmn`) e no [dmn.io](https://demo.bpmn.io/dmn) (`.dmn`).
Cada elemento traz, na documentação, **ENTRADAS · TRANSFORMAÇÃO · SAÍDAS**.

Base factual: pse-suite **v0.22.0** (`main` a98220b) e common-controls **v0.2.0** (`main` b3db1ed).
P1.1 foi derivado de `pse/cli.py` e `pse/engine/runner.py`; DMN-1 do README/COMO-ADOTAR §6; DMN-3 de
`docs/OSCAL_ASSESSMENT_RESULTS.md`. Triagem em 5 estados e prazo de 5 dias úteis vêm do TPF (roteiro v6).

## Arquivos

| Arquivo | O que é | Para o TPF |
|---|---|---|
| `P0_visao_geral.bpmn` | Início (preparar) → Meio (P1, P2) → Fim (P3, P4, P5, Go/No-Go) | Slide da Parte 4 + texto |
| `P1_ciclo_evidencia.bpmn` | Ciclo a cada PR/merge/agendamento: esteira orquestra, PSE é tarefa automática, autoprova em paralelo, gate DMN-1 | Slide da Parte 4 |
| `P1_1_executar_pse.bpmn` | Por dentro do comando: validação (exit 30), Trabalho A fora do piloto, checks, laudo, sanitização, veredito | Texto (anexo) |
| `P2_triagem.bpmn` | 5 estados (DMN-2), prazo de 5 dias úteis com escalonamento, registro para process mining | Slide da Parte 3 |
| `P3_excecao.bpmn` | Exceção com aprovação independente e vencimento; **vencida sem decisão, a esteira trava sozinha** e só a autoridade independente reemite a autorização | Slide da Parte 4 + texto |
| `P4_calibrar_publicar_regua.bpmn` | Falso positivo → buraco honesto ou check novo → release → **manifesto no common-controls** → pin do consumidor | Texto (roadmap) |
| `P5_traducao_controles_grc.bpmn` | Bundle → controles comuns → perfis → OSCAL → CISO Assistant (dry-run) | Texto (roadmap) |
| `DMN1_veredito.dmn` | Exit code e gate (30 > 10 > 20 > 11 > 0) | Texto |
| `DMN2_triagem.dmn` | Estado de triagem (reconcilia 3 classes da suíte × 5 estados) | Texto |
| `DMN3_avaliacao_controle.dmn` | Estado de um controle comum (satisfied … blocked) | Texto |
| `DMN4_pode_passar.dmn` | Pode passar? Exceção no prazo × autorização válida × emissor independente (qualquer "não" trava) | Slide da Parte 4 |
| `event-log.schema.json` | Log de eventos para process mining (caso = achado) | Monitoramento e Avaliação |
| `*.svg` | Renderizações feitas pelo próprio bpmn-js (abrem no GitHub) | Slides |

## Início, meio e fim — entradas, transformação e saídas

| Etapa | Entradas | Transformação | Saídas |
|---|---|---|---|
| **Início · Preparar** | Repositório-piloto autorizado, sem dado real; pin da PSE (`requirements-qa.txt`); `pse-config.yaml`; catálogo de dados e manifesto de terceiros (opcionais) | Instalar a versão fixada; modo `pse_inventory`; baseline sem bloquear | Baseline; configuração versionada; job no CI |
| **Meio · P1 Gerar evidência** | Commit (PR, merge ou agendamento); régua fixada | Ler sem executar; 58 checks; laudo com proveniência; sanitização; veredito; SARIF | Laudo ligado ao commit + `catalog_hash`; exit code; apontamentos no PR |
| **Meio · P2 Triar** | Achados (regra, arquivo:linha, base legal, pré-classe) | Julgamento humano (DMN-2); prazo de 5 dias úteis | Estado por achado; registro no log de triagem |
| **Fim · P3 Exceção** | Achado confirmado sem correção imediata | Pedido completo → aprovação independente → registro com vencimento | Exceção ativa ou correção |
| **Fim · P4 Calibrar** | Padrões de falso positivo e buracos | Buraco honesto **ou** check + mutação + testes → release → manifesto no common-controls → pin | Nova régua em uso, ponta a ponta |
| **Fim · P5 Traduzir** | Laudo | evidence bundle → controles (DMN-3) → perfis ISO/NIST/LGPD/OWASP → OSCAL → plano GRC | OSCAL AR; plano dry-run; parecer do auditor |
| **Fim · Decidir** | Log de eventos; custos | Indicadores (rastreabilidade 100%, triagem no prazo ≥ 90%) | Go / No-Go / Go condicionado |

## Triagem: 3 classes da suíte × 5 estados de decisão

A suíte (`docs/reconhecimento/`) pré-classifica em 3 classes; a revisora decide em 5 estados (DMN-2):

| Pré-classe da suíte (sugestão) | Estados finais mais comuns |
|---|---|
| VIOLAÇÃO-PROVÁVEL | Confirmado no escopo · Dependente de contexto |
| FALSO-POSITIVO-PROVÁVEL | Possível falso positivo (→ P4) |
| INCERTO | Dependente de contexto · Ausência de evidência |
| (estado do check: fora de alcance/indeterminado) | Fora de alcance |

## Process mining

`event-log.schema.json` define um evento por linha (JSON Lines): `case_id` = impressão do achado,
`activity` ∈ {detectado, triado, escalonado, corrigido, exceção-registrada, exceção-vencida, resolvido, reaberto},
`timestamp`, `actor` (papel, nunca nome), `commit`, `suite_version`, `catalog_hash`, `check_id`, `state`.
Gerar o log: `pse eventlog --input laudo.json [--input outro-laudo.json …] [--triagem triagem.jsonl] --output eventos.jsonl`.
`case_id` é o **mesmo** `pseFinding/v1` do SARIF (não depende da linha: o achado que muda de lugar continua o mesmo caso);
`detectado` sai do laudo; o resto vem do registro de triagem, que só aceita campos de lista fechada (papel, estado, pré-classe,
prazo de exceção) — **sem nome de pessoa nem texto livre**, e nada do conteúdo do achado (arquivo, linha, trecho) entra no log.
Com ele mede-se o processo **real × desenhado**: tempo até a triagem, retrabalho, achados que voltam.

## Caso real por trás do P3 e da DMN-4 (03/11 a 02/12/2026)

Uma exceção aceita com prazo até 03/11/2026 (revisão por segunda pessoa, impossível com um único responsável)
venceu sem decisão. Em 04/11 a autoridade independente passou a reprovar; em 07/11 a última autorização
expirou e a esteira do consumidor ficou travada — nada foi liberado por esquecimento. Em 02/12 a exceção foi
redecidida por escrito (motivo, fato novo, nova data; nada apagado) e a autoridade reemitiu a autorização.

**Onde isso está implementado (fora desta suíte):** a PSE Suite não tem válvula de exceção (`pse/cli.py`:
fail-closed sem flag que rebaixe o gate). O vencimento e a autorização independente vivem no consumidor:
`danzeroum/harness-authority` — `authority/verify_refs.py::classificar` (passado o `ate`, a observação vira
lacuna) — e `danzeroum/project` — `ci/audit_governance.py` (autorização expirada e emissor não autorizado,
ambos críticos). Registro: danzeroum/harness-authority#5 e danzeroum/project#104/#105.

A DMN-4 é travada contra o **princípio** (só "sim, sim, sim" passa; emissor indevido sempre acusa), não
contra código desta suíte — dizer o contrário seria o diagrama mentindo sobre onde a regra mora.

## Achados da validação pós-merge (02/12) refletidos nos modelos

1. **Filtro de conteúdo sensível do common-controls recusa o título do próprio S-06** ("API key / token de parceiro
   em texto claro"): todo laudo com credencial no código **não exporta OSCAL** (P5, evento "Falha fechada").
   O título do check S-09 ("Token sensível persistido no cliente") também contém uma palavra do filtro.
2. **Versão fixada desatualizada**: pse-suite 0.22.0 no `main`, common-controls fixado em 0.21.0 → bundle
   **BLOQUEADO** (P4, tarefa "Fixar a nova versão"). Tags públicas v0.21.0/v0.22.0 ainda não publicadas.
3. `docs/COMO-ADOTAR.md` citava "21 mutações canônicas"; corrigido neste PR para 58 (`pse --manifesto`).

## Regerar e validar

Os modelos são gerados por código (`_gerador/gen.py`), como o resto da documentação da suíte:

```bash
cd docs/processos/_gerador
python gen.py ..                                   # reescreve os .bpmn/.dmn
mkdir -p lib && (cd lib && npm init -y >/dev/null && npm install bpmn-js@17.11.1 dmn-js@16.8.2)
node render.cjs ..                                 # abre cada arquivo no bpmn-js/dmn-js; falha com aviso de importação; gera os .svg
```

`tests/test_processos.py` trava a coerência com o código: todo elemento desenhado e com entradas/saídas, e a
DMN-1 avaliada em todas as combinações contra `pse.evidence.veredito` (com mutação que prova que o teste morde),
e a DMN-4 avaliada nas 8 combinações contra o princípio fail-closed (também com mutação).

Recomendações aplicadas: Modelagem BPMN, DMN, Process Mining e Orquestração BPMS —
*Sistemas Orientados a Processos*, Erica Siqueira.
