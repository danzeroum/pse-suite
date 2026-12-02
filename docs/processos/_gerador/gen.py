"""Gera os processos BPMN 2.0 (com diagrama) e as tabelas DMN 1.3 da prática PSE Suite.

Fonte dos fatos: pse-suite v0.22.0 (pse/cli.py, pse/engine/runner.py, docs/COMO-ADOTAR.md, docs/SARIF.md,
docs/reconhecimento/README.md) e common-controls v0.2.0 (docs/OSCAL_ASSESSMENT_RESULTS.md, ADR-005, ADR-006,
controls/*.yaml). Triagem em 5 estados e prazo de 5 dias úteis: TPF (roteiro v6).
Uso: python gen.py <pasta-de-saida>
"""
import sys
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
X0, CW, LH, LANE_LABEL = 210, 175, 200, 30
SIZE = {'task': (130, 80), 'sub': (130, 80), 'start': (36, 36), 'end': (36, 36), 'mid': (36, 36), 'gw': (50, 50)}
TAG = {
    'start': 'startEvent', 'startMsg': 'startEvent', 'startTimer': 'startEvent', 'end': 'endEvent', 'endError': 'endEvent',
    'endMsg': 'endEvent', 'task': 'task', 'user': 'userTask', 'service': 'serviceTask', 'rule': 'businessRuleTask',
    'send': 'sendTask', 'receive': 'receiveTask', 'sub': 'subProcess', 'xor': 'exclusiveGateway', 'and': 'parallelGateway',
    'timer': 'intermediateCatchEvent', 'throwMsg': 'intermediateThrowEvent', 'bTimer': 'boundaryEvent',
}
KIND = {'start': 'start', 'startMsg': 'start', 'startTimer': 'start', 'end': 'end', 'endError': 'end', 'endMsg': 'end',
        'xor': 'gw', 'and': 'gw', 'timer': 'mid', 'throwMsg': 'mid', 'bTimer': 'mid', 'sub': 'sub'}


def kind(t): return KIND.get(t, 'task')


def build(pid, nome, lanes, nodes, flows, doc, annotations=()):
    """nodes: (id, tipo, nome, raia, coluna, doc[, extra]); flows: (origem, destino[, rótulo[, folga da volta]]).
    Para boundary: extra = id da atividade; para multi-instância: extra='multi'; para 'sub' com chamada: doc cita o processo."""
    li = {l[0]: i for i, l in enumerate(lanes)}
    pos, shapes = {}, []
    maxcol = max(n[4] for n in nodes)
    width = X0 + (maxcol + 1) * CW
    for n in nodes:
        nid, t, nm, lane, col = n[:5]
        w, h = SIZE[kind(t)]
        cx = X0 + col * CW + CW / 2
        cy = 40 + li[lane] * LH + LH / 2
        if t == 'bTimer':
            host = pos[n[6]]
            cx, cy = host[0] + host[2] / 2 - 30, host[1] + host[3]
            x, y = cx - w / 2, cy - h / 2
        else:
            dy = n[6] if len(n) > 6 and isinstance(n[6], int) else 0
            x, y = cx - w / 2, cy - h / 2 + dy
        pos[nid] = (x, y, w, h)
    xml = []
    a = xml.append
    a('<?xml version="1.0" encoding="UTF-8"?>')
    a('<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
      'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" xmlns:di="http://www.omg.org/spec/DD/20100524/DI" '
      f'id="defs_{pid}" targetNamespace="https://github.com/danzeroum/pse-suite/processos" exporter="gen.py" exporterVersion="1.0">')
    a(f'  <bpmn:collaboration id="col_{pid}"><bpmn:documentation>{escape(doc)}</bpmn:documentation>'
      f'<bpmn:participant id="pool_{pid}" name="{escape(nome)}" processRef="{pid}" />')
    for i, (txt) in enumerate(annotations):
        a(f'    <bpmn:textAnnotation id="ann_{pid}_{i}"><bpmn:text>{escape(txt)}</bpmn:text></bpmn:textAnnotation>')
    a('  </bpmn:collaboration>')
    a(f'  <bpmn:process id="{pid}" name="{escape(nome)}" isExecutable="false">')
    a(f'    <bpmn:laneSet id="ls_{pid}">')
    for lid, lnome in lanes:
        refs = ''.join(f'<bpmn:flowNodeRef>{n[0]}</bpmn:flowNodeRef>' for n in nodes if n[3] == lid)
        a(f'      <bpmn:lane id="{lid}" name="{escape(lnome)}">{refs}</bpmn:lane>')
    a('    </bpmn:laneSet>')
    inc = {n[0]: [] for n in nodes}; out = {n[0]: [] for n in nodes}
    for i, f in enumerate(flows):
        fid = f'fl_{pid}_{i}'; out[f[0]].append(fid); inc[f[1]].append(fid)
    for n in nodes:
        nid, t, nm, lane, col, nd = n[:6]
        extra = n[6] if len(n) > 6 else None
        attrs = f'id="{nid}" name="{escape(nm)}"'
        if t == 'bTimer':
            attrs += f' attachedToRef="{extra}" cancelActivity="false"'
        a(f'    <bpmn:{TAG[t]} {attrs}>')
        if nd:
            a(f'      <bpmn:documentation>{escape(nd)}</bpmn:documentation>')
        for fid in inc[nid]: a(f'      <bpmn:incoming>{fid}</bpmn:incoming>')
        for fid in out[nid]: a(f'      <bpmn:outgoing>{fid}</bpmn:outgoing>')
        if t in ('startMsg', 'endMsg', 'throwMsg'): a(f'      <bpmn:messageEventDefinition id="med_{nid}" />')
        if t in ('startTimer', 'timer', 'bTimer'): a(f'      <bpmn:timerEventDefinition id="ted_{nid}" />')
        if t == 'endError': a(f'      <bpmn:errorEventDefinition id="eed_{nid}" />')
        if extra == 'multi': a(f'      <bpmn:multiInstanceLoopCharacteristics isSequential="true" />')
        a(f'    </bpmn:{TAG[t]}>')
    for i, f in enumerate(flows):
        lab = f' name="{escape(f[2])}"' if len(f) > 2 and f[2] else ''
        a(f'    <bpmn:sequenceFlow id="fl_{pid}_{i}" sourceRef="{f[0]}" targetRef="{f[1]}"{lab} />')
    a('  </bpmn:process>')
    # ---------- diagrama
    H = 40 + len(lanes) * LH
    a(f'  <bpmndi:BPMNDiagram id="dia_{pid}"><bpmndi:BPMNPlane id="pl_{pid}" bpmnElement="col_{pid}">')
    a(f'    <bpmndi:BPMNShape id="pool_{pid}_di" bpmnElement="pool_{pid}" isHorizontal="true"><dc:Bounds x="120" y="40" width="{width - 90}" height="{H - 40}" /></bpmndi:BPMNShape>')
    for i, (lid, _) in enumerate(lanes):
        a(f'    <bpmndi:BPMNShape id="{lid}_di" bpmnElement="{lid}" isHorizontal="true"><dc:Bounds x="150" y="{40 + i * LH}" width="{width - 120}" height="{LH}" /></bpmndi:BPMNShape>')
    for n in nodes:
        x, y, w, h = pos[n[0]]
        mark = ' isMarkerVisible="true"' if n[1] == 'xor' else ''
        exp = ' isExpanded="false"' if n[1] == 'sub' else ''
        lab = ''
        if kind(n[1]) in ('start', 'end', 'mid', 'gw'):
            lab = f'<bpmndi:BPMNLabel><dc:Bounds x="{x - 45:.0f}" y="{y + h + 4:.0f}" width="{w + 90}" height="40" /></bpmndi:BPMNLabel>'
        a(f'    <bpmndi:BPMNShape id="{n[0]}_di" bpmnElement="{n[0]}"{mark}{exp}><dc:Bounds x="{x:.0f}" y="{y:.0f}" width="{w}" height="{h}" />{lab}</bpmndi:BPMNShape>')
    for i, f in enumerate(flows):
        s, t = pos[f[0]], pos[f[1]]
        sx, sy = s[0] + s[2], s[1] + s[3] / 2
        tx, ty = t[0], t[1] + t[3] / 2
        src = next(n for n in nodes if n[0] == f[0])
        if src[1] == 'bTimer':
            sx, sy = s[0] + s[2] / 2, s[1] + s[3]
            pts = [(sx, sy), (sx, ty), (tx, ty)] if ty > sy else [(sx, sy), (sx, sy + 25), (tx - 20, sy + 25), (tx - 20, ty), (tx, ty)]
        elif abs((s[0] + s[2] / 2) - (t[0] + t[2] / 2)) < 5 and t[1] > s[1] + s[3]:   # logo abaixo: reta
            cx = s[0] + s[2] / 2
            pts = [(cx, s[1] + s[3]), (cx, t[1])]
        elif tx > sx + 5:
            if abs(sy - ty) < 1:
                pts = [(sx, sy), (tx, ty)]
            else:
                mx = sx + 20 if kind(src[1]) == 'gw' else (sx + tx) / 2
                if kind(src[1]) == 'gw':
                    sx, sy = s[0] + s[2] / 2, (s[1] + s[3] if ty > sy else s[1])
                    pts = [(sx, sy), (sx, ty), (tx, ty)]
                else:
                    pts = [(sx, sy), (mx, sy), (mx, ty), (tx, ty)]
        else:  # volta: passa por baixo da raia de origem
            folga = f[3] if len(f) > 3 else 22   # volta longa: passa abaixo dos rótulos dos eventos/losangos
            bottom = max(s[1] + s[3], t[1] + t[3]) + folga
            sx2, sy2 = s[0] + s[2] / 2, s[1] + s[3]
            tx2, ty2 = t[0] + t[2] / 2, t[1] + t[3]
            pts = [(sx2, sy2), (sx2, bottom), (tx2, bottom), (tx2, ty2)]
        wp = ''.join(f'<di:waypoint x="{px:.0f}" y="{py:.0f}" />' for px, py in pts)
        lab = ''
        if len(f) > 2 and f[2]:
            (ax, ay), (bx, by) = pts[-2], pts[-1]
            if abs(ay - by) < 1:   # último trecho horizontal: rótulo logo antes do destino
                lx, ly = max(ax, bx - 128), by - 30
            else:                  # último trecho vertical (volta): rótulo ao lado
                lx, ly = bx + 6, (ay + by) / 2
            lab = f'<bpmndi:BPMNLabel><dc:Bounds x="{lx:.0f}" y="{ly:.0f}" width="122" height="28" /></bpmndi:BPMNLabel>'
        a(f'    <bpmndi:BPMNEdge id="fl_{pid}_{i}_di" bpmnElement="fl_{pid}_{i}">{wp}{lab}</bpmndi:BPMNEdge>')
    for i, _ in enumerate(annotations):
        a(f'    <bpmndi:BPMNShape id="ann_{pid}_{i}_di" bpmnElement="ann_{pid}_{i}"><dc:Bounds x="{X0 + i * 420}" y="{H + 15}" width="400" height="60" /></bpmndi:BPMNShape>')
    a('  </bpmndi:BPMNPlane></bpmndi:BPMNDiagram>')
    a('</bpmn:definitions>')
    (OUT / f'{pid}.bpmn').write_text('\n'.join(xml) + '\n', encoding='utf-8')
    return {'id': pid, 'nome': nome, 'nos': nodes, 'raias': lanes}


E = lambda e, t, s: f'ENTRADAS: {e} | TRANSFORMAÇÃO: {t} | SAÍDAS: {s}'
PROC = []

# ================================================================ P0 — visão geral (início, meio, fim)
PROC.append(build('P0_visao_geral', 'P0 · Prática PSE Suite — visão geral (início, meio, fim)',
  [('L0_eq', 'Equipe do repositório (dono, quem desenvolve)'), ('L0_auto', 'Esteira de CI + PSE Suite + common-controls'), ('L0_gov', 'Revisão, privacidade e governança')],
  [
   ('p0_s', 'start', 'Decisão de adotar no repositório-piloto', 'L0_eq', 0, E('repositório autorizado, sem dado real', 'decisão de iniciar o piloto', 'escopo aprovado')),
   ('p0_prep', 'task', 'INÍCIO · Preparar: fixar versão/hash, configurar, baseline sem bloquear', 'L0_eq', 1,
    E('repositório-piloto; versão da PSE (pin em requirements-qa.txt); pse-config.yaml; catálogo de dados e manifesto de terceiros (opcionais)',
      'instalar a versão fixada; configurar modo inventory; rodar o baseline sem bloquear merge',
      'baseline de achados; configuração versionada; job no CI')),
   ('p0_p1', 'sub', 'MEIO · P1 Ciclo de evidência a cada mudança', 'L0_auto', 2, E('commit/PR/merge ou agendamento; régua fixada', 'ler o código, aplicar 58 checks, montar laudo, decidir veredito', 'laudo + SARIF + exit code')),
   ('p0_p2', 'sub', 'MEIO · P2 Triagem humana (5 estados, prazo 5 dias úteis)', 'L0_gov', 3, E('achados do laudo', 'classificar cada achado (DMN-2)', 'estado por achado + registro no log de triagem')),
   ('p0_x', 'xor', 'Tratamento?', 'L0_gov', 4, 'Decisão a partir do estado de triagem.'),
   ('p0_fix', 'task', 'FIM · Corrigir o código', 'L0_eq', 5, E('achado confirmado', 'correção e novo commit', 'próximo laudo confirma a correção')),
   ('p0_p3', 'sub', 'FIM · P3 Exceção / aceite de risco', 'L0_gov', 5, E('achado confirmado sem correção imediata', 'pedido, aprovação independente, registro com vencimento; vencida sem decisão, trava', 'exceção registrada e autorização independente')),
   ('p0_p4', 'sub', 'FIM · P4 Calibrar e publicar a régua', 'L0_auto', 5, E('falsos positivos e buracos', 'ajuste de check ou buraco honesto; release; manifesto no common-controls', 'nova versão da régua em uso')),
   ('p0_j', 'xor', '', 'L0_gov', 6, ''),
   ('p0_p5', 'sub', 'FIM · P5 Traduzir para controles, perfis e GRC', 'L0_auto', 7, E('laudo', 'evidence bundle → controles comuns → perfis ISO/NIST/LGPD/OWASP → OSCAL → plano GRC', 'OSCAL AR; plano dry-run')),
   ('p0_kpi', 'rule', 'Medir indicadores (process mining) e decidir Go / No-Go', 'L0_gov', 8, E('log de eventos (laudos + triagem)', 'rastreabilidade 100%? triagem no prazo ≥ 90%? custo?', 'decisão Go / No-Go / Go condicionado')),
   ('p0_e', 'end', 'Decisão de continuidade registrada', 'L0_gov', 9, ''),
  ],
  [('p0_s', 'p0_prep'), ('p0_prep', 'p0_p1'), ('p0_p1', 'p0_p2'), ('p0_p2', 'p0_x'),
   ('p0_x', 'p0_fix', 'confirmado'), ('p0_x', 'p0_p3', 'aceitar risco'), ('p0_x', 'p0_p4', 'falso positivo / buraco'),
   ('p0_fix', 'p0_j'), ('p0_p3', 'p0_j'), ('p0_p4', 'p0_j'), ('p0_j', 'p0_p5'), ('p0_p5', 'p0_kpi'), ('p0_kpi', 'p0_e')],
  'Visão de ponta a ponta. P1 a P5 repetem a cada mudança de código; a decisão Go/No-Go acontece no fim das 12 semanas do piloto.',
  ['P1–P5 se repetem a cada mudança no código. Início = preparar; Meio = gerar evidência e triar; Fim = tratar, aprender, traduzir e decidir.']))

# ================================================================ P1 — ciclo de evidência
PROC.append(build('P1_ciclo_evidencia', 'P1 · Ciclo de evidência por mudança de código',
  [('L1_dev', 'Quem desenvolve'), ('L1_ci', 'Esteira de CI (orquestra)'), ('L1_pse', 'PSE Suite (tarefa automática)'), ('L1_rev', 'Revisor(a) de privacidade/segurança')],
  [
   ('p1_s1', 'startMsg', 'PR aberto ou merge', 'L1_ci', 0, 'Gatilho da esteira (não é modo da ferramenta).', -55),
   ('p1_s2', 'startTimer', 'Execução agendada', 'L1_ci', 0, 'Mesmo inventário estático, em horário fixo.', 45),
   ('p1_j0', 'xor', '', 'L1_ci', 1, ''),
   ('p1_co', 'service', 'Checkout + instalar a versão fixada da PSE', 'L1_ci', 2, E('commit; requirements-qa.txt (pin)', 'checkout e pip install', 'ambiente isolado com a régua fixada')),
   ('p1_and', 'and', '', 'L1_ci', 3, ''),
   ('p1_run', 'sub', 'P1.1 Executar a PSE (modo inventory)', 'L1_pse', 4, E('código do commit; pse-config.yaml', 'ver P1.1', 'laudo-pse-1.0 + exit code')),
   ('p1_self', 'service', 'Autoprova: pse --self-test (58 mutações)', 'L1_ci', 4, E('fixture embarcada no wheel', 'exige vermelho e roda as mutações canônicas', 'a régua ainda morde? (sim/não)')),
   ('p1_andj', 'and', '', 'L1_ci', 5, ''),
   ('p1_pub', 'service', 'Publicar laudo + SARIF (artefato e code scanning)', 'L1_ci', 6, E('laudo.json', 'pse sarif (SARIF 2.1.0, sem snippet, sanitizado)', 'artefato do CI; apontamentos no PR')),
   ('p1_gate', 'rule', 'Gate: veredito (DMN-1)', 'L1_ci', 7, E('exit code; branch; autoprova', 'tabela DMN-1 (30 > 10 > 20 > 11 > 0)', 'bloqueia / avisa / passa')),
   ('p1_x', 'xor', 'Bloqueia o merge?', 'L1_ci', 8, 'sim = exit 10, 20, 30, 11 no main ou autoprova falhou; não = 0, 11 em feature ou fase de observação do piloto (fases 1–2).'),
   ('p1_fix', 'user', 'Recebe o aviso no PR, corrige e reenvia', 'L1_dev', 10, E('achado bloqueante', 'correção', 'novo commit (novo ciclo P1)')),
   ('p1_e1', 'end', 'Merge bloqueado até nova mudança', 'L1_dev', 11, ''),
   ('p1_sum', 'service', 'Anexar resumo sanitizado ao PR', 'L1_ci', 10, E('laudo', 'resumo sem dado sensível', 'comentário no PR')),
   ('p1_tri', 'sub', 'P2 Triagem dos achados', 'L1_rev', 11, E('achados', 'ver P2', 'estado por achado')),
   ('p1_e2', 'end', 'Laudo arquivado e triagem aberta', 'L1_rev', 12, 'Fim do ciclo: o laudo fica ligado ao commit e à impressão digital da régua.'),
  ],
  [('p1_s1', 'p1_j0'), ('p1_s2', 'p1_j0'), ('p1_j0', 'p1_co'), ('p1_co', 'p1_and'), ('p1_and', 'p1_run'), ('p1_and', 'p1_self'),
   ('p1_run', 'p1_andj'), ('p1_self', 'p1_andj'), ('p1_andj', 'p1_pub'), ('p1_pub', 'p1_gate'), ('p1_gate', 'p1_x'),
   ('p1_x', 'p1_fix', 'sim'), ('p1_fix', 'p1_e1'),
   ('p1_x', 'p1_sum', 'não'), ('p1_sum', 'p1_tri'), ('p1_tri', 'p1_e2')],
  'Processo central do piloto. A esteira orquestra; a PSE é tarefa automática síncrona (gate); publicação de SARIF é paralela ao gate.',
  ['Tolerância a falha: se a PSE não decide (indeterminado, exit 20), bloqueia igual a violação — nunca verde por não ter olhado.']))

# ================================================================ P1.1 — executar a PSE (derivado de pse/cli.py)
PROC.append(build('P1_1_executar_pse', 'P1.1 · Executar a PSE Suite (pse --path ... --modo pse_inventory)',
  [('L11_pse', 'PSE Suite'), ('L11_err', 'Recusas (exit 30)'), ('L11_a', 'Trabalho A (fora do escopo do piloto)')],
  [
   ('q_s', 'start', 'Chamada do comando', 'L11_pse', 0, E('--path, --config, --modo, --pilar/--domain', '', '')),
   ('q_sel', 'service', 'Resolver seleção (pilar × domínio) e carregar config', 'L11_pse', 1, E('argumentos; pse-config.yaml', 'resolve packs e domínios efetivos', 'seleção efetiva')),
   ('q_val', 'service', 'Validar entrada: alvo existe, config, autorização, limites, seleção alcança check', 'L11_pse', 2,
    E('seleção; config', 'k_anonymity_min ≥ 5; dpd_max_delta ≤ 0,10; pse_active nunca em production; recorte vazio = inválido', 'entrada válida ou recusa')),
   ('q_x1', 'xor', 'Entrada válida?', 'L11_pse', 3, ''),
   ('q_e30', 'endError', 'Exit 30 — entrada inválida', 'L11_err', 3, 'Recusa de execução, não achado: "achado o operador aprende a ignorar; recusa, não".'),
   ('q_x2', 'xor', 'Modo?', 'L11_pse', 4, ''),
   ('q_att', 'service', 'Validar atestação (escopo, prazo, alvo) + healthcheck', 'L11_a', 5, E('authorization no config; tokens', 'contrato do Trabalho A', 'autorizado ou não')),
   ('q_xa', 'xor', 'Atestação válida? (sim segue)', 'L11_a', 6, ''),
   ('q_ind', 'task', 'Checks A → indeterminados (nenhum byte emitido)', 'L11_a', 7, E('atestação inválida', 'nenhuma requisição', 'checks_indeterminados (exit 20)')),
   ('q_j', 'xor', '', 'L11_pse', 8, ''),
   ('q_run', 'service', 'Executar cada check do catálogo', 'L11_pse', 9,
    E('código; catálogo (58 checks, régua em pse/data)', 'cada check vai para: executado, pulado (com motivo), indeterminado ou não habilitado', 'findings + destinos'), 'multi'),
   ('q_lau', 'service', 'Montar laudo com proveniência', 'L11_pse', 10, E('resultados', 'suite, suite_version, schema_version, catalog_hash, repo_commit, config_fingerprint, timestamp; bloco alcance', 'laudo')),
   ('q_san', 'service', 'Sanitizar evidência (arquivo:linha, nunca o literal)', 'L11_pse', 11, E('laudo', 'remove CPF, e-mail, chave do texto', 'laudo sanitizado')),
   ('q_x3', 'xor', 'Laudo válido no schema?', 'L11_pse', 12, ''),
   ('q_e30b', 'endError', 'Exit 30 — defeito da suíte', 'L11_err', 13, 'Evidência fora do schema não sai como evidência válida.'),
   ('q_ver', 'rule', 'Calcular veredito (DMN-1)', 'L11_pse', 13, E('findings por severidade; indeterminados', 'precedência 30 > 10 > 20 > 11 > 0', 'exit_code no laudo')),
   ('q_e', 'end', 'Laudo + exit 0 / 10 / 11 / 20', 'L11_pse', 14, ''),
  ],
  [('q_s', 'q_sel'), ('q_sel', 'q_val'), ('q_val', 'q_x1'), ('q_x1', 'q_e30', 'não'), ('q_x1', 'q_x2', 'sim'),
   ('q_x2', 'q_j', 'pse_inventory (piloto)'), ('q_x2', 'q_att', 'pse_passive / pse_active'), ('q_att', 'q_xa'),
   ('q_xa', 'q_j'), ('q_xa', 'q_ind', 'não'), ('q_ind', 'q_j'), ('q_j', 'q_run'), ('q_run', 'q_lau'), ('q_lau', 'q_san'),
   ('q_san', 'q_x3'), ('q_x3', 'q_e30b', 'não'), ('q_x3', 'q_ver', 'sim'), ('q_ver', 'q_e')],
  'Derivado de pse/cli.py (main) e pse/engine/runner.py, versão 0.22.0. Nenhum passo inventado.',
  ['Quatro destinos para cada check, todos visíveis no laudo: executado, pulado (N/A com motivo), indeterminado (bloqueia), não habilitado.']))

# ================================================================ P2 — triagem
PROC.append(build('P2_triagem', 'P2 · Triagem humana dos achados',
  [('L2_rev', 'Revisor(a)'), ('L2_resp', 'Responsável pelo repositório'), ('L2_ext', 'Dono do contexto / área externa'), ('L2_pse', 'Mantenedor(a) da PSE')],
  [
   ('t_s', 'startMsg', 'Achado publicado no laudo', 'L2_rev', 0, E('finding: regra, severidade, arquivo:linha, base legal, recomendação; pré-classe (opcional)', '', ''), -52),
   ('t_ler', 'user', 'Ler o achado no contexto do código', 'L2_rev', 1, E('finding; código no commit', 'entender o que a regra viu', 'julgamento inicial'), -52),
   ('t_tim', 'bTimer', '5 dias úteis sem triagem', 'L2_rev', 1, 'Evento de tempo não interruptivo: mede a meta de 90% de triagem no prazo.', 't_ler'),
   ('t_esc', 'send', 'Escalonar ao responsável', 'L2_resp', 2, E('achado vencido', 'aviso', 'responsável ciente')),
   ('t_ee', 'end', 'Escalonado', 'L2_resp', 3, ''),
   ('t_dmn', 'rule', 'Classificar estado (DMN-2)', 'L2_rev', 3, E('pré-classe; julgamento; alcance', 'tabela DMN-2', 'um de 5 estados'), -52),
   ('t_x', 'xor', 'Estado?', 'L2_rev', 4, '', -52),
   ('t_conf', 'user', 'Decidir tratamento: corrigir, exceção (P3) ou aceitar', 'L2_resp', 5, E('achado confirmado', 'decisão do dono', 'tarefa de correção ou pedido de exceção')),
   ('t_fp', 'user', 'Revisão manual e decisão documentada', 'L2_rev', 5, E('possível falso positivo', 'confirmar ou descartar com motivo', 'decisão + padrão para calibrar'), -52),
   ('t_cal', 'send', 'Enviar padrão à calibração (P4)', 'L2_pse', 6, E('padrão de falso positivo', 'mensagem', 'entrada do P4')),
   ('t_aus', 'user', 'Verificar controle fora do repositório ou registrar lacuna', 'L2_ext', 5, E('ausência de evidência (ex.: catálogo, DPA)', 'procurar evidência externa', 'evidência externa OU lacuna'), -52),
   ('t_ctx', 'user', 'Encaminhar ao dono do contexto e registrar resposta', 'L2_ext', 5, E('dependente de contexto', 'pergunta objetiva', 'resposta registrada'), 52),
   ('t_out', 'task', 'Registrar motivo (linguagem/escopo fora de alcance)', 'L2_rev', 5, E('fora de alcance', 'registro', 'limite declarado'), 52),
   ('t_j', 'xor', '', 'L2_rev', 7, '', -52),
   ('t_log', 'service', 'Registrar decisão no log de triagem', 'L2_rev', 8, E('estado; decisão; quem; quando', 'evento (case = achado)', 'log para process mining'), -52),
   ('t_e', 'end', 'Achado triado', 'L2_rev', 9, '', -52),
  ],
  [('t_s', 't_ler'), ('t_tim', 't_esc'), ('t_esc', 't_ee'), ('t_ler', 't_dmn'), ('t_dmn', 't_x'),
   ('t_x', 't_conf', 'confirmado no escopo'), ('t_x', 't_fp', 'possível falso positivo'), ('t_x', 't_aus', 'ausência de evidência'),
   ('t_x', 't_ctx', 'dependente de contexto'), ('t_x', 't_out', 'fora de alcance'), ('t_fp', 't_cal'),
   ('t_conf', 't_j'), ('t_cal', 't_j'), ('t_aus', 't_j'), ('t_ctx', 't_j'), ('t_out', 't_j'), ('t_j', 't_log'), ('t_log', 't_e')],
  'Ausência de evidência não é evidência de ausência. Todo caminho termina no registro da decisão (base do process mining).',
  ['Pré-classe da suíte (violação provável / falso positivo provável / incerto) é sugestão; o estado final é decisão humana (DMN-2).']))

# ================================================================ P3 — exceção
# A trava no vencimento e a autoridade independente vêm de um caso real (03/11 a 02/12/2026), em que
# uma exceção venceu sem decisão e a esteira travou sozinha. Implementação viva FORA desta suíte:
# danzeroum/harness-authority (authority/verify_refs.py::classificar) e danzeroum/project
# (ci/audit_governance.py, external_audit). Ver DMN-4.
PROC.append(build('P3_excecao', 'P3 · Exceção e aceite de risco (com vencimento e autoridade independente)',
  [('L3_resp', 'Responsável pelo repositório (solicita)'), ('L3_apr', 'Aprovador(a) independente'),
   ('L3_gov', 'Governança (registro)'), ('L3_aut', 'Autoridade independente (emite a autorização)')],
  [
   ('x_s', 'start', 'Achado confirmado sem correção imediata', 'L3_resp', 0, ''),
   ('x_ped', 'user', 'Preparar pedido: risco, dono, prazo, controles compensatórios', 'L3_resp', 1, E('achado confirmado (ou exceção a renovar)', 'justificativa e, na renovação, o fato novo', 'pedido de exceção')),
   ('x_x1', 'xor', 'Pedido completo?', 'L3_resp', 2, 'Campos exigidos pelo common-controls: risk_id, owner, approved_by, expiry_date, compensating_controls.'),
   ('x_av', 'user', 'Avaliar o pedido', 'L3_apr', 3, E('pedido', 'análise independente de quem pediu', 'aprovado ou recusado')),
   ('x_x2', 'xor', 'Aprovado?', 'L3_apr', 4, ''),
   ('x_cor', 'user', 'Corrigir o código (volta ao tratamento)', 'L3_resp', 5, E('recusa', 'correção', 'novo commit')),
   ('x_e1', 'end', 'Corrigido', 'L3_resp', 6, ''),
   ('x_reg', 'service', 'Registrar exceção com vencimento', 'L3_gov', 5, E('pedido aprovado', 'registro no projeto consumidor', 'exceção ativa (não satisfaz controle: só documenta o risco)')),
   ('x_aut', 'service', 'Verificar e emitir a autorização com validade', 'L3_aut', 6, E('configuração real + exceções vigentes', 'conferir de fora; quem pediu não emite', 'autorização (atestado) com validade e emissor identificado')),
   ('x_t', 'timer', 'Data de vencimento da exceção', 'L3_gov', 7, ''),
   ('x_x4', 'xor', 'Redecidida antes do vencimento?', 'L3_gov', 8, 'DMN-4 decide se a esteira passa.'),
   ('x_trava', 'service', 'Reprovar; a autorização expira e a esteira trava sozinha', 'L3_aut', 9, E('exceção vencida sem decisão', 'a exceção volta a ser lacuna (DMN-4: trava)', 'esteira bloqueada até nova decisão; nada é liberado por esquecimento')),
   ('x_rev', 'user', 'Reabrir o achado e redecidir por escrito', 'L3_gov', 10, E('exceção vencida ou a vencer', 'rodar o laudo atual; registrar motivo, fato novo e nova data — nada é apagado', 'decisão registrada')),
   ('x_x3', 'xor', 'Ainda necessário?', 'L3_gov', 11, ''),
   ('x_e2', 'end', 'Exceção encerrada', 'L3_gov', 12, ''),
  ],
  [('x_s', 'x_ped'), ('x_ped', 'x_x1'), ('x_x1', 'x_ped', 'não'), ('x_x1', 'x_av', 'sim'), ('x_av', 'x_x2'),
   ('x_x2', 'x_cor', 'não'), ('x_cor', 'x_e1'), ('x_x2', 'x_reg', 'sim'), ('x_reg', 'x_aut'), ('x_aut', 'x_t'),
   ('x_t', 'x_x4'), ('x_x4', 'x_rev', 'sim'), ('x_x4', 'x_trava', 'não'), ('x_trava', 'x_rev'), ('x_rev', 'x_x3'),
   ('x_x3', 'x_ped', 'sim: renovar', 62), ('x_x3', 'x_e2', 'não')],
  'Exceção pertence ao projeto consumidor, nunca à suíte. Sem prazo, "aceito" vira "esquecido". '
  'Vencida sem decisão, a esteira trava sozinha; só a autoridade independente reemite a autorização.',
  annotations=('Caso real: exceção aceita até 03/11/2026 venceu sem decisão; a autoridade reprovou em 04/11, '
               'a autorização expirou em 07/11 e a esteira ficou travada até a redecisão e reemissão em 02/12.',)))

# ================================================================ P4 — calibrar e publicar a régua
PROC.append(build('P4_calibrar_publicar_regua', 'P4 · Calibrar, publicar e propagar a régua',
  [('L4_rev', 'Revisor(a) / consumidor'), ('L4_mnt', 'Mantenedor(a) da PSE'), ('L4_ci', 'CI da PSE'), ('L4_dono', 'Dono (decide release)'),
   ('L4_cc', 'Mantenedor(a) do common-controls'), ('L4_cons', 'Repositório consumidor')],
  [
   ('c_s', 'startMsg', 'Padrão de falso positivo ou buraco identificado', 'L4_rev', 0, ''),
   ('c_an', 'user', 'O fato é verificável no repositório?', 'L4_mnt', 1, E('padrão; exemplos', 'analisar se um check verificaria o fato e não a fachada', 'decisão')),
   ('c_x1', 'xor', 'Verificável?', 'L4_mnt', 2, ''),
   ('c_bur', 'task', 'Registrar buraco honesto (BURACOS-ASSUMIDOS)', 'L4_mnt', 3, E('vetor não verificável', 'registro assinado', 'limite declarado'), -50),
   ('c_e0', 'end', 'Buraco assumido', 'L4_mnt', 4, '', -50),
   ('c_dev', 'user', 'Ajustar/criar check + mutação canônica + fixtures (ruim, silenciosa, boa)', 'L4_mnt', 3, E('padrão', 'código + dado da régua', 'PR na pse-suite'), 50),
   ('c_ci', 'service', 'Testes, autoprova e docs geradas (--check)', 'L4_ci', 4, E('PR', 'pytest; self-test; INDICE/TESTES em dia', 'verde ou vermelho')),
   ('c_x2', 'xor', 'Verde?', 'L4_ci', 5, ''),
   ('c_man', 'task', 'Bump de versão + MANIFESTO (catalog_hash)', 'L4_mnt', 6, E('PR verde', 'versão nova', 'MANIFESTO-vX')),
   ('c_tag', 'user', 'Aprovar merge e publicar tag/release', 'L4_dono', 7, E('MANIFESTO', 'merge + git tag', 'release público vX')),
   ('c_cc', 'task', 'Fixar a nova versão (suites/pse-suite/vX.yaml)', 'L4_cc', 8,
    E('tag publicada', 'manifesto de capability', 'catálogo de controles aceita a versão nova')),
   ('c_g', 'service', 'Rodar os 11 portões do common-controls', 'L4_cc', 9, E('manifesto novo', 'compatibilidade, perfis, cobertura, mutações', 'verde')),
   ('c_pin', 'user', 'Atualizar o pin e rodar baseline', 'L4_cons', 10, E('versão nova aceita pelo catálogo', 'requirements-qa.txt', 'nova régua em uso')),
   ('c_e', 'end', 'Nova régua em uso, ponta a ponta', 'L4_cons', 11, ''),
  ],
  [('c_s', 'c_an'), ('c_an', 'c_x1'), ('c_x1', 'c_bur', 'não'), ('c_bur', 'c_e0'), ('c_x1', 'c_dev', 'sim'), ('c_dev', 'c_ci'),
   ('c_ci', 'c_x2'), ('c_x2', 'c_dev', 'não'), ('c_x2', 'c_man', 'sim'), ('c_man', 'c_tag'), ('c_tag', 'c_cc'), ('c_cc', 'c_g'),
   ('c_g', 'c_pin'), ('c_pin', 'c_e')],
  'Inclui a passagem entre repositórios: sem o manifesto da versão nova no common-controls, todo bundle da versão nova sai BLOQUEADO (achado da validação de 02/12).',
  ['Achado real: pse-suite 0.22.0 no main, common-controls fixado em 0.21.0 → OSCAL com bundle BLOQUEADO. Este processo fecha essa lacuna.']))

# ================================================================ P5 — tradução para controles e GRC
PROC.append(build('P5_traducao_controles_grc', 'P5 · Traduzir evidência para controles, perfis e GRC',
  [('L5_ci', 'Esteira de CI (consumidor)'), ('L5_pse', 'PSE Suite'), ('L5_cc', 'common-controls'), ('L5_blk', 'common-controls · recusa e bloqueio'), ('L5_aud', 'Auditor(a) / GRC'), ('L5_grc', 'Ferramenta de GRC (CISO Assistant)')],
  [
   ('g_s', 'start', 'Laudo publicado', 'L5_ci', 0, ''),
   ('g_eb', 'service', 'pse evidence-bundle (laudo → evidence-bundle/v1)', 'L5_pse', 1, E('laudo; contexto (repositório, commit, tree, lock, escopo)', '58 assertions com capability; hash canônico', 'evidence bundle')),
   ('g_val', 'service', 'Validar bundle: schema, hash e proveniência fixada', 'L5_cc', 2, E('bundle; suites/pse-suite/vX.yaml', 'versão, commit e catalog_hash precisam bater com o fixado', 'aceito ou bloqueado')),
   ('g_x1', 'xor', 'Conteúdo sensível?', 'L5_cc', 3, 'Falha fechada.'),
   ('g_err', 'endError', 'Falha fechada (nada exportado)', 'L5_blk', 3, 'Hoje dispara com o título do próprio S-06 ("API key / token…") — falso positivo a corrigir.'),
   ('g_x2', 'xor', 'Proveniência e contrato ok?', 'L5_cc', 4, ''),
   ('g_blk', 'task', 'Marcar bundle BLOQUEADO', 'L5_blk', 5, E('versão/commit fora do fixado', '', 'todo controle = blocked')),
   ('g_dmn', 'rule', 'Avaliar 20 controles comuns (DMN-3)', 'L5_cc', 5, E('assertions + evidência do projeto', 'tabela DMN-3', 'satisfied / partially_satisfied / not_satisfied / indeterminate')),
   ('g_j', 'xor', '', 'L5_cc', 6, ''),
   ('g_pf', 'service', 'Aplicar perfis (ISO 27001, ISO 27701, NIST PF, NIST CSF, LGPD, OWASP)', 'L5_cc', 7, E('estado dos controles', 'cobertura technical-partial', 'itens de perfil sempre not-satisfied + revisão humana')),
   ('g_os', 'service', 'Exportar OSCAL Assessment Results 1.1.3', 'L5_cc', 8, E('controles e perfis', 'observations (TEST/EXAMINE) e findings', 'ar.json validado no schema')),
   ('g_and', 'and', '', 'L5_cc', 9, ''),
   ('g_aud', 'user', 'Conferir evidência e completar a parte organizacional', 'L5_aud', 10, E('OSCAL AR', 'política, contrato, treinamento, decisão', 'parecer do auditor')),
   ('g_dry', 'service', 'Conector CISO Assistant --dry-run (plano de requisições)', 'L5_grc', 10, E('OSCAL AR', 'applied control + evidência in_review + revisão pending; sem status implementado', 'plano; 0 escritas')),
   ('g_x3', 'xor', 'Escrita autorizada? (fora do piloto)', 'L5_aud', 11, ''),
   ('g_w', 'service', 'Registrar controles aplicados e evidências', 'L5_grc', 12, E('plano aprovado; credencial da instância', 'POST applied-controls, evidences (in_review) e evidence-revisions (pending) — NÃO implementado', 'registros na ferramenta, sem status "implementado"')),
   ('g_jj', 'xor', '', 'L5_aud', 13, ''),
   ('g_e', 'end', 'Evidência indexada por controle, a conferir', 'L5_aud', 14, ''),
  ],
  [('g_s', 'g_eb'), ('g_eb', 'g_val'), ('g_val', 'g_x1'), ('g_x1', 'g_err', 'sim'), ('g_x1', 'g_x2', 'não'),
   ('g_x2', 'g_blk', 'não'), ('g_x2', 'g_dmn', 'sim'), ('g_blk', 'g_j'), ('g_dmn', 'g_j'), ('g_j', 'g_pf'), ('g_pf', 'g_os'),
   ('g_os', 'g_and'), ('g_and', 'g_aud'), ('g_and', 'g_dry'), ('g_dry', 'g_x3'), ('g_aud', 'g_x3'),
   ('g_x3', 'g_w', 'sim'), ('g_x3', 'g_jj', 'não'), ('g_w', 'g_jj'), ('g_jj', 'g_e')],
  'Assíncrono em relação ao gate do P1: falha aqui nunca altera o veredito do laudo. Acoplamento fraco por arquivo (bundle, OSCAL) e REST (GRC).',
  ['Nenhum item de perfil (ISO/NIST) vira "satisfeito" automaticamente: o check prova só a parte técnica.']))

# ================================================================ DMN
def dmn(did, nome, inputs, outputs, rules, hit='FIRST', doc=''):
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<definitions xmlns="https://www.omg.org/spec/DMN/20191111/MODEL/" xmlns:dmndi="https://www.omg.org/spec/DMN/20191111/DMNDI/" '
         'xmlns:dc="http://www.omg.org/spec/DMN/20180521/DC/" '
         f'id="defs_{did}" name="{escape(nome)}" namespace="https://github.com/danzeroum/pse-suite/processos">',
         f'  <decision id="{did}" name="{escape(nome)}">', f'    <description>{escape(doc)}</description>',
         f'    <decisionTable id="dt_{did}" hitPolicy="{hit}">']
    for i, (lab, expr, typ) in enumerate(inputs):
        x.append(f'      <input id="in_{did}_{i}" label="{escape(lab)}"><inputExpression id="ie_{did}_{i}" typeRef="{typ}"><text>{escape(expr)}</text></inputExpression></input>')
    for i, (lab, name, typ) in enumerate(outputs):
        x.append(f'      <output id="out_{did}_{i}" label="{escape(lab)}" name="{name}" typeRef="{typ}" />')
    for r, row in enumerate(rules):
        ins, outs, note = row[:len(inputs)], row[len(inputs):len(inputs) + len(outputs)], row[-1]
        x.append(f'      <rule id="r_{did}_{r}"><description>{escape(note)}</description>')
        x += [f'        <inputEntry id="ie_{did}_{r}_{i}"><text>{escape(v)}</text></inputEntry>' for i, v in enumerate(ins)]
        x += [f'        <outputEntry id="oe_{did}_{r}_{i}"><text>{escape(v)}</text></outputEntry>' for i, v in enumerate(outs)]
        x.append('      </rule>')
    x += ['    </decisionTable>', '  </decision>',
          f'  <dmndi:DMNDI><dmndi:DMNDiagram id="dd_{did}"><dmndi:DMNShape id="ds_{did}" dmnElementRef="{did}"><dc:Bounds height="80" width="180" x="160" y="100" /></dmndi:DMNShape></dmndi:DMNDiagram></dmndi:DMNDI>',
          '</definitions>']
    (OUT / f'{did}.dmn').write_text('\n'.join(x) + '\n', encoding='utf-8')


dmn('DMN1_veredito', 'DMN-1 · Veredito do laudo (exit code e gate)',
    [('Entrada inválida ou laudo fora do schema?', 'entrada_invalida', 'boolean'), ('Qtd. CRÍTICO', 'criticos', 'number'),
     ('Qtd. indeterminados', 'indeterminados', 'number'), ('Qtd. ALTO', 'altos', 'number'), ('Branch', 'branch', 'string')],
    [('Exit code', 'exit_code', 'number'), ('Gate do CI', 'gate', 'string')],
    [['true', '-', '-', '-', '-', '30', '"bloqueia"', 'Precedência 30: recusa de execução'],
     ['false', '> 0', '-', '-', '-', '10', '"bloqueia"', 'CRÍTICO sempre bloqueia (fail-closed)'],
     ['false', '0', '> 0', '-', '-', '20', '"bloqueia"', 'Indeterminado bloqueia igual a violação'],
     ['false', '0', '0', '> 0', '"main"', '11', '"bloqueia"', 'Política do consumidor (CODEOWNERS): ALTO bloqueia no main'],
     ['false', '0', '0', '> 0', 'not("main")', '11', '"avisa"', 'Política do consumidor: ALTO só avisa em feature branch'],
     ['false', '0', '0', '0', '-', '0', '"passa"', 'Conforme ao que a régua alcança — não é conformidade legal']],
    doc='Fonte: pse-suite README (Veredito) e docs/COMO-ADOTAR.md §6. Precedência 30 > 10 > 20 > 11 > 0. Na fase de observação do piloto, o gate é registrado mas não bloqueia.')

dmn('DMN2_triagem', 'DMN-2 · Estado de triagem de um achado',
    [('Alcance do check no arquivo', 'alcance', 'string'), ('Tipo de achado', 'tipo', 'string'),
     ('O código faz o que a regra descreve?', 'faz', 'string'), ('Depende de informação de outro dono?', 'depende', 'boolean'),
     ('Pré-classe da suíte (sugestão)', 'pre_classe', 'string')],
    [('Estado', 'estado', 'string'), ('Próximo passo', 'passo', 'string')],
    [['"fora de alcance"', '-', '-', '-', '-', '"Fora de alcance"', '"registrar motivo"', 'Linguagem sem parser, arquivo ilegível ou fora do escopo'],
     ['-', '"ausência de artefato"', '-', '-', '-', '"Ausência de evidência"', '"verificar controle externo ou registrar lacuna"', 'Ex.: catálogo de dados, modelo de consentimento, DPA'],
     ['-', '-', '"não"', '-', '-', '"Possível falso positivo"', '"revisão manual + enviar padrão ao P4"', 'Ex.: URL do próprio projeto no User-Agent'],
     ['-', '-', '-', 'true', '-', '"Dependente de contexto"', '"encaminhar ao dono e registrar resposta"', 'Ex.: o alvo processa dado real em produção?'],
     ['-', '-', '"sim"', 'false', '-', '"Confirmado no escopo"', '"corrigir, exceção (P3) ou aceitar"', 'Violação real no código analisado'],
     ['-', '-', '"incerto"', '-', '-', '"Dependente de contexto"', '"encaminhar ao dono e registrar resposta"', 'Incerteza honesta não vira confirmação']],
    doc='Reconcilia as 3 classes de pré-triagem da suíte (VIOLAÇÃO-PROVÁVEL, FALSO-POSITIVO-PROVÁVEL, INCERTO — docs/reconhecimento) com os 5 estados de decisão do TPF. A pré-classe é sugestão; a decisão é humana.')

dmn('DMN3_avaliacao_controle', 'DMN-3 · Estado de um controle comum (common-controls)',
    [('Bundle bloqueado?', 'bloqueado', 'boolean'), ('Alguma evidência obrigatória failed?', 'falhou', 'boolean'),
     ('Alguma passed?', 'passou', 'boolean'), ('Alguma indeterminada/ausente/vencida/planejada?', 'indeterminada', 'boolean'),
     ('Controle active?', 'ativo', 'boolean')],
    [('evaluation-state', 'estado', 'string'), ('OSCAL target.status.state', 'oscal', 'string')],
    [['true', '-', '-', '-', '-', '"blocked"', '"not-satisfied"', 'Hash, versão/commit/catalog_hash fora do fixado ou schema'],
     ['false', 'true', '-', '-', '-', '"not_satisfied"', '"not-satisfied"', 'reason: fail'],
     ['false', 'false', 'true', 'true', '-', '"partially_satisfied"', '"not-satisfied"', 'reason: other'],
     ['false', 'false', 'false', '-', '-', '"indeterminate"', '"not-satisfied"', 'skipped/errored/not_assessed/ausente/vencida/planejada'],
     ['false', 'false', 'true', 'false', 'true', '"satisfied"', '"satisfied"', 'Toda evidência obrigatória passed e fresca'],
     ['false', 'false', 'true', 'false', 'false', '"indeterminate"', '"not-satisfied"', 'Controle planned não pode ser satisfeito']],
    doc='Fonte: common-controls docs/OSCAL_ASSESSMENT_RESULTS.md (v0.2.0). Itens de perfil ISO/NIST/LGPD/OWASP: sempre not-satisfied com requires-human-review, mesmo com todos os controles satisfeitos.')

dmn('DMN4_pode_passar', 'DMN-4 · Pode passar? (exceção com prazo e autorização independente)',
    [('Toda exceção aceita está no prazo (ou não há exceção)?', 'excecao_no_prazo', 'boolean'),
     ('A autorização (atestado) está dentro da validade?', 'autorizacao_valida', 'boolean'),
     ('Emitida pela autoridade independente?', 'emissor_independente', 'boolean')],
    [('Resultado', 'resultado', 'string')],
    [['-', '-', 'false', '"trava e acusa"', 'Autorização escrita por quem é auditado: achado próprio, mesmo que também esteja vencida'],
     ['false', '-', '-', '"trava"', 'Exceção vencida sem decisão volta a ser lacuna; a autoridade deixa de emitir'],
     ['-', 'false', '-', '"trava"', 'Autorização expirada bloqueia do mesmo modo que ausente'],
     ['true', 'true', 'true', '"passa"', 'Única combinação que libera']],
    doc='Princípio fail-closed: qualquer "não" trava. A PSE Suite não tem válvula de exceção no código (pse/cli.py); '
        'a implementação viva está no consumidor: danzeroum/harness-authority authority/verify_refs.py::classificar '
        '(a observação vira lacuna passado o "ate") e danzeroum/project ci/audit_governance.py (atestado expirado e '
        'EMISSOR-NAO-AUTORIZADO, ambos críticos). No caso real, a autoridade reprovou em 04/11 e a esteira travou em 07/11, '
        'quando a última autorização expirou.')

print('ok', len(PROC), 'processos + 4 DMN em', OUT)
