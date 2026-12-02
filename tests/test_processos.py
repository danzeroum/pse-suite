"""Processos de referencia (docs/processos): BPMN e DMN nao podem mentir sobre o codigo.

Os diagramas explicam a pratica (TPF e adocao). Diagrama que diverge do codigo e
documentacao que mente — o mesmo defeito que tests/test_indice.py trava para
docs/TESTES.md. Aqui:

  * todo .bpmn/.dmn e XML valido, e todo elemento do processo tem desenho
    (diagrama incompleto abre vazio no bpmn.io sem erro nenhum);
  * a DMN-1 (veredito) e avaliada em TODAS as combinacoes e comparada com a
    funcao real `pse.evidence.veredito` e com as constantes de `pse.model`;
  * uma mutacao da tabela (trocar 10 por 20) tem de ser pega — teste que nunca
    reprovou nada e hipotese, nao trava.
"""
from __future__ import annotations

import itertools
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from pse.evidence import veredito
from pse.model import (EXIT_CONFORME, EXIT_ENTRADA_INVALIDA, EXIT_INDETERMINADO,
                       EXIT_VIOLACAO_ALTA, EXIT_VIOLACAO_CRITICA, Severidade)

DIR = Path(__file__).resolve().parent.parent / "docs" / "processos"
B = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
BDI = "{http://www.omg.org/spec/BPMN/20100524/DI}"
D = "{https://www.omg.org/spec/DMN/20191111/MODEL/}"
NOS = ("startEvent", "endEvent", "task", "userTask", "serviceTask", "businessRuleTask", "sendTask",
       "receiveTask", "subProcess", "exclusiveGateway", "parallelGateway", "intermediateCatchEvent",
       "intermediateThrowEvent", "boundaryEvent")
BPMN = sorted(DIR.glob("*.bpmn"))
DMN = sorted(DIR.glob("*.dmn"))
CODIGOS = {EXIT_CONFORME, EXIT_VIOLACAO_CRITICA, EXIT_VIOLACAO_ALTA, EXIT_INDETERMINADO, EXIT_ENTRADA_INVALIDA}


def test_existem_os_processos_e_as_decisoes():
    assert len(BPMN) >= 7 and len(DMN) >= 4, "docs/processos perdeu modelos"


@pytest.mark.parametrize("arq", BPMN, ids=lambda p: p.name)
def test_bpmn_valido_e_desenhado(arq):
    raiz = ET.parse(arq).getroot()
    proc = raiz.find(f"{B}process")
    ids = {e.get("id") for t in NOS for e in proc.iter(f"{B}{t}")}
    fluxos = list(proc.iter(f"{B}sequenceFlow"))
    assert ids and fluxos
    for f in fluxos:
        assert f.get("sourceRef") in ids and f.get("targetRef") in ids, f"fluxo orfao {f.get('id')}"
    desenhados = {s.get("bpmnElement") for s in raiz.iter(f"{BDI}BPMNShape")}
    arestas = {s.get("bpmnElement") for s in raiz.iter(f"{BDI}BPMNEdge")}
    assert ids <= desenhados, f"sem desenho: {sorted(ids - desenhados)}"
    assert {f.get("id") for f in fluxos} <= arestas
    alcancaveis = {f.get("targetRef") for f in fluxos} | {e.get("id") for e in proc.iter(f"{B}startEvent")} \
        | {e.get("id") for e in proc.iter(f"{B}boundaryEvent")}
    assert ids <= alcancaveis, f"elemento sem entrada: {sorted(ids - alcancaveis)}"
    for e in proc.iter():
        if e.tag.split("}")[1] in ("task", "userTask", "serviceTask", "businessRuleTask", "sendTask", "subProcess"):
            doc = e.find(f"{B}documentation")
            assert doc is not None and "ENTRADAS" in doc.text and "SAÍDAS" in doc.text, \
                f"{arq.name}:{e.get('id')} sem entradas/saidas documentadas"


@pytest.mark.parametrize("arq", DMN, ids=lambda p: p.name)
def test_dmn_valido(arq):
    tabela = ET.parse(arq).getroot().find(f"{D}decision/{D}decisionTable")
    entradas = tabela.findall(f"{D}input")
    for regra in tabela.findall(f"{D}rule"):
        assert len(regra.findall(f"{D}inputEntry")) == len(entradas)


# ---------------------------------------------------------------- DMN-1 x codigo
def _regras(arq):
    t = ET.parse(arq).getroot().find(f"{D}decision/{D}decisionTable")
    assert t.get("hitPolicy") == "FIRST"
    nomes = [i.find(f"{D}inputExpression/{D}text").text for i in t.findall(f"{D}input")]
    return nomes, [([e.find(f"{D}text").text for e in r.findall(f"{D}inputEntry")],
                    [e.find(f"{D}text").text for e in r.findall(f"{D}outputEntry")]) for r in t.findall(f"{D}rule")]


def _casa(teste, valor):
    """Subconjunto de FEEL usado na tabela: -, true/false, numero, > n, "texto", not("texto")."""
    teste = teste.strip()
    if teste == "-":
        return True
    if teste in ("true", "false"):
        return valor is (teste == "true")
    if m := re.fullmatch(r">\s*(\d+)", teste):
        return valor > int(m.group(1))
    if re.fullmatch(r"\d+", teste):
        return valor == int(teste)
    if m := re.fullmatch(r'not\("(.*)"\)', teste):
        return valor != m.group(1)
    if m := re.fullmatch(r'"(.*)"', teste):
        return valor == m.group(1)
    raise AssertionError(f"expressao FEEL nao suportada pelo teste: {teste!r}")


def _avaliar(regras, nomes, contexto):
    for ins, outs in regras:
        if all(_casa(t, contexto[n]) for t, n in zip(ins, nomes)):
            return int(outs[0]), outs[1].strip('"')
    raise AssertionError(f"nenhuma regra para {contexto}")


def _combinacoes():
    for inv, crit, ind, alto, branch in itertools.product((False, True), (0, 1), (0, 1), (0, 1), ("main", "feature")):
        yield {"entrada_invalida": inv, "criticos": crit, "indeterminados": ind, "altos": alto, "branch": branch}


def _codigo_real(c):
    if c["entrada_invalida"]:
        return EXIT_ENTRADA_INVALIDA  # nasce antes do laudo (pse/cli.py::_erro)
    sev = {Severidade.CRITICO.value: c["criticos"], Severidade.ALTO.value: c["altos"]}
    return veredito(sev, ["x"] * c["indeterminados"])[1]


def _divergencias(regras, nomes):
    erros = []
    for c in _combinacoes():
        codigo, gate = _avaliar(regras, nomes, c)
        if codigo != _codigo_real(c):
            erros.append((c, codigo, _codigo_real(c)))
        esperado = "passa" if codigo == 0 else ("avisa" if codigo == 11 and c["branch"] != "main" else "bloqueia")
        if gate != esperado:
            erros.append((c, gate, esperado))
    return erros


def test_dmn1_veredito_bate_com_o_codigo_em_todas_as_combinacoes():
    nomes, regras = _regras(DIR / "DMN1_veredito.dmn")
    assert _divergencias(regras, nomes) == []
    assert {int(o[0]) for _, o in regras} == CODIGOS


def test_dmn1_mutacao_e_detectada():
    """Trocar 10 por 20 (inverter a precedencia CRITICO x indeterminado) tem de reprovar."""
    nomes, regras = _regras(DIR / "DMN1_veredito.dmn")
    mutadas = [(i, [("20" if o == "10" else "10" if o == "20" else o) for o in outs]) for i, outs in regras]
    assert _divergencias(mutadas, nomes), "a trava da DMN-1 nao morde"


def test_readme_lista_todos_os_modelos():
    texto = (DIR / "README.md").read_text(encoding="utf-8")
    faltam = [p.name for p in BPMN + DMN if p.name not in texto]
    assert not faltam, f"README de docs/processos nao cita: {faltam}"


# ---------------------------------------------------------------- DMN-4 x principio fail-closed
# A PSE nao tem valvula de excecao (pse/cli.py); a regra viva esta no consumidor
# (harness-authority::classificar, project::audit_governance). Aqui a trava e contra o PRINCIPIO:
# so "sim, sim, sim" passa, e emissor indevido sempre acusa.
def _esperado_dmn4(c):
    if not c["emissor_independente"]:
        return "trava e acusa"
    if not (c["excecao_no_prazo"] and c["autorizacao_valida"]):
        return "trava"
    return "passa"


def _divergencias_dmn4(regras, nomes):
    erros = []
    for valores in itertools.product((False, True), repeat=3):
        c = dict(zip(("excecao_no_prazo", "autorizacao_valida", "emissor_independente"), valores))
        for ins, outs in regras:
            if all(_casa(t, c[n]) for t, n in zip(ins, nomes)):
                obtido = outs[0].strip('"')
                break
        else:
            obtido = None
        if obtido != _esperado_dmn4(c):
            erros.append((c, obtido, _esperado_dmn4(c)))
    return erros


def test_dmn4_pode_passar_segue_o_principio_em_todas_as_combinacoes():
    nomes, regras = _regras(DIR / "DMN4_pode_passar.dmn")
    assert nomes == ["excecao_no_prazo", "autorizacao_valida", "emissor_independente"]
    assert _divergencias_dmn4(regras, nomes) == []


def test_dmn4_mutacao_e_detectada():
    """Liberar com autorizacao vencida tem de reprovar: some a regra 'autorizacao vencida -> trava' e a
    regra 'passa' deixa de exigir autorizacao valida."""
    nomes, regras = _regras(DIR / "DMN4_pode_passar.dmn")
    mutadas = [(ins, outs) for ins, outs in regras if ins != ["-", "false", "-"]]
    mutadas = [(["true", "-", "true"] if outs[0] == '"passa"' else ins, outs) for ins, outs in mutadas]
    assert len(mutadas) == len(regras) - 1
    erros = _divergencias_dmn4(mutadas, nomes)
    assert any(obtido == "passa" for _, obtido, _ in erros), "a trava da DMN-4 nao morde"


# ---------------------------------------------------------------- P3: vencida sem decisao, trava
def _p3():
    raiz = ET.parse(DIR / "P3_excecao.bpmn").getroot()
    proc = raiz.find(f"{B}process")
    nos = {e.get("id"): e for t in NOS for e in proc.iter(f"{B}{t}")}
    succ = {}
    for f in proc.iter(f"{B}sequenceFlow"):
        succ.setdefault(f.get("sourceRef"), []).append((f.get("targetRef"), f.get("name") or ""))
    raias = {r.get("name"): {x.text for x in r.findall(f"{B}flowNodeRef")} for r in proc.iter(f"{B}lane")}
    return nos, succ, raias


def test_p3_do_vencimento_nao_ha_fim_sem_redecisao():
    """Do evento de vencimento nenhum caminho chega a um fim sem passar pela redecisao escrita."""
    nos, succ, _ = _p3()
    timer = next(i for i, e in nos.items() if e.find(f"{B}timerEventDefinition") is not None)
    redecidir = next(i for i, e in nos.items() if "redecidir" in (e.get("name") or "").lower())
    vistos, fila = set(), [timer]
    while fila:
        n = fila.pop()
        if n in vistos or n == redecidir:
            continue
        vistos.add(n)
        assert nos[n].tag != f"{B}endEvent", f"do vencimento chega-se a {n} sem redecidir"
        fila += [t for t, _ in succ.get(n, [])]
    trava = [t for t, nome in succ[next(t for t, _ in succ[timer])] if nome == "não"]
    assert trava and "trava" in nos[trava[0]].get("name"), "sem decisao no vencimento, o P3 tem de travar"


def test_p3_autorizacao_so_na_raia_da_autoridade():
    """Quem pediu a excecao nao emite a autorizacao (segregacao de funcoes)."""
    nos, _, raias = _p3()
    emite = {i for i, e in nos.items() if "autoriza" in (e.get("name") or "").lower() and e.tag == f"{B}serviceTask"}
    autoridade = next(v for k, v in raias.items() if "Autoridade independente" in k)
    assert emite and emite <= autoridade, (emite, autoridade)
