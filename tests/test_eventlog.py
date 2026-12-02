"""Item 4: `pse eventlog` — log de eventos para process mining (caso = achado, ator = papel, sem dado pessoal)."""
import copy
import json
from pathlib import Path

import jsonschema
import pytest

from pse import eventlog, sarif
from pse.cli import main as cli_main

RAIZ = Path(__file__).resolve().parent.parent
HEX = "a" * 40


def laudo(commit=HEX, ts="2026-12-01T10:00:00Z", linha=10, extra=None):
    f = [{"check_id": "S-06", "pack": "security", "severidade": "CRITICO", "titulo": "API key / token de parceiro em texto claro",
          "descricao": "chave no codigo", "recomendacao": "mover", "arquivo": "app/cfg.py", "linha": linha, "domain": ["backend"]},
         {"check_id": "P-01", "pack": "privacy", "severidade": "ALTO", "titulo": "PII em log", "descricao": "d",
          "recomendacao": "r", "arquivo": "app/log.py", "linha": 3}]
    return {"schema": "laudo-pse-1.0", "findings": f + (extra or []),
            "artifact": {"suite": "pse-suite", "suite_version": "0.22.1", "catalog_hash": "c" * 64, "repo_commit": commit, "timestamp_utc": ts}}


def triagem(*regs):
    return eventlog.load_triagem([json.dumps(r) for r in regs])


def cid_s06(l):
    return next(c["case_id"] for c in eventlog.case_ids(l) if c["check_id"] == "S-06")


# ------------------------------------------------------------ esquema
def test_copia_do_esquema_e_identica_a_de_docs():
    a = (RAIZ / "docs/processos/event-log.schema.json").read_text(encoding="utf-8")
    b = (RAIZ / "pse/schemas/event-log-1.0.json").read_text(encoding="utf-8")
    assert a == b


def test_saida_so_do_laudo_e_valida_no_esquema():
    ev = eventlog.build([laudo()])
    assert len(ev) == 2 and {e["activity"] for e in ev} == {"detectado"}
    schema = eventlog._schema()
    for e in ev:
        jsonschema.Draft202012Validator(schema).validate(e)
        assert e["actor"] == "pse-suite" and e["suite_version"] == "0.22.1" and e["commit"] == HEX


def test_case_id_e_o_fingerprint_do_sarif():
    l = laudo()
    doc = sarif.converter(l)
    fps = {r["ruleId"]: r["partialFingerprints"]["pseFinding/v1"] for r in doc["runs"][0]["results"]}
    assert {e["check_id"]: e["case_id"] for e in eventlog.build([l])} == fps


# ------------------------------------------------------------ mesmo achado, dois commits
def test_mesmo_achado_em_dois_commits_e_o_mesmo_caso():
    a, b = laudo(commit="a" * 40, linha=10), laudo(commit="b" * 40, ts="2026-12-02T10:00:00Z", linha=55)  # código andou
    assert cid_s06(a) == cid_s06(b)
    ev = eventlog.build([a, b])
    det = [e for e in ev if e["activity"] == "detectado"]
    assert len(det) == 2 and {e["commit"] for e in det} == {"a" * 40}  # só o 1º laudo detecta; o 2º é o mesmo caso aberto


def test_achado_resolvido_que_volta_vira_reaberto_no_segundo_commit():
    a, b = laudo(commit="a" * 40), laudo(commit="b" * 40, ts="2026-12-05T10:00:00Z")
    c = cid_s06(a)
    tri = triagem({"case_id": c, "activity": "resolvido", "timestamp": "2026-12-03T09:00:00Z", "actor": "responsavel"})
    ev = [e for e in eventlog.build([a, b], tri) if e["case_id"] == c]
    assert [e["activity"] for e in ev] == ["detectado", "resolvido", "reaberto"]
    assert ev[-1]["commit"] == "b" * 40 and ev[-1]["actor"] == "pse-suite"


def test_mutacao_fingerprint_com_a_linha_quebraria_o_mesmo_caso(monkeypatch):
    """Guarda: se o fingerprint passasse a depender da linha, o caso mudaria entre commits."""
    orig = sarif._fingerprint
    monkeypatch.setattr(sarif, "_fingerprint", lambda cid, arq, tit, ordn: orig(cid, f"{arq}", tit, ordn) + "L")
    a = laudo(linha=10)
    assert cid_s06(a) != orig("S-06", "app/cfg.py", "API key / token de parceiro em texto claro", 1)  # a guarda enxerga a deriva


# ------------------------------------------------------------ triagem
def test_triagem_completa_gera_eventos_ordenados_e_validos():
    l = laudo()
    c = cid_s06(l)
    tri = triagem(
        {"case_id": c, "activity": "triado", "timestamp": "2026-12-01T12:00:00Z", "actor": "revisor", "state": "Confirmado no escopo", "pre_class": "VIOLACAO-PROVAVEL"},
        {"case_id": c, "activity": "escalonado", "timestamp": "2026-12-08T12:00:00Z", "actor": "esteira"},
        {"case_id": c, "activity": "excecao-registrada", "timestamp": "2026-12-09T12:00:00Z", "actor": "aprovador", "exception_expiry": "2027-03-01"},
        {"case_id": c, "activity": "corrigido", "timestamp": "2026-12-10T12:00:00Z", "actor": "responsavel", "commit": "c" * 40})
    ev = [e for e in eventlog.build([l], tri) if e["case_id"] == c]
    assert [e["activity"] for e in ev] == ["detectado", "triado", "escalonado", "excecao-registrada", "corrigido"]
    assert ev[1]["state"] == "Confirmado no escopo" and ev[3]["exception_expiry"] == "2027-03-01" and ev[4]["commit"] == "c" * 40
    assert [e["timestamp"] for e in ev] == sorted(e["timestamp"] for e in ev)


@pytest.mark.parametrize("registro,trecho", [
    ({"activity": "triado", "timestamp": "2026-12-01T12:00:00Z", "actor": "Maria Silva", "state": "Confirmado no escopo"}, "fora do esquema"),
    ({"activity": "triado", "timestamp": "2026-12-01T12:00:00Z", "actor": "revisor", "nota": "falei com joao@empresa.com"}, "campos não permitidos"),
    ({"activity": "triado", "timestamp": "2026-12-01T12:00:00Z", "actor": "revisor", "revisor_nome": "Maria"}, "campos não permitidos"),
    ({"activity": "detectado", "timestamp": "2026-12-01T12:00:00Z", "actor": "revisor"}, "vem do laudo"),
    ({"activity": "triado", "timestamp": "ontem", "actor": "revisor"}, "timestamp inválido"),
    ({"activity": "triado", "timestamp": "2026-12-01T12:00:00Z", "actor": "revisor", "state": "talvez"}, "fora do esquema"),
    ({"activity": "corrigido", "timestamp": "2026-12-01T12:00:00Z", "actor": "responsavel", "state": "Confirmado no escopo"}, "só vale em `triado`"),
    ({"activity": "corrigido", "timestamp": "2026-12-01T12:00:00Z", "actor": "responsavel", "exception_expiry": "2027-01-01"}, "só vale em `excecao-registrada`"),
    ({"activity": "inventada", "timestamp": "2026-12-01T12:00:00Z", "actor": "revisor"}, "fora do esquema"),
])
def test_triagem_invalida_e_recusada(registro, trecho):
    l = laudo()
    reg = {"case_id": cid_s06(l), **registro}
    with pytest.raises(eventlog.EventLogError, match=trecho):
        eventlog.build([l], triagem(reg))


def test_triagem_de_caso_desconhecido_e_recusada():
    with pytest.raises(eventlog.EventLogError, match="caso desconhecido"):
        eventlog.build([laudo()], triagem({"case_id": "0" * 32 + ":1", "activity": "triado", "timestamp": "2026-12-01T12:00:00Z", "actor": "revisor"}))


def test_laudo_invalido_ou_sem_commit_e_recusado():
    with pytest.raises(eventlog.EventLogError):
        eventlog.build([{"schema": "x"}])
    with pytest.raises(eventlog.EventLogError, match="--commit"):
        eventlog.build([laudo(commit=None)])
    assert eventlog.build([laudo(commit=None)], commit_override="d" * 40)[0]["commit"] == "d" * 40


# ------------------------------------------------------------ sem dado pessoal
def test_nenhum_dado_do_achado_nem_pessoal_vai_para_o_log():
    segredos = ["123.456.789-09", "pessoa@empresa-ficticia.com.br", "/home/usuario/projeto/app.py"]
    extra = [{"check_id": "P-01", "pack": "privacy", "severidade": "ALTO", "titulo": "PII em log", "descricao": f"cpf {segredos[0]} email {segredos[1]}",
              "recomendacao": "r", "arquivo": segredos[2], "linha": 7, "snippet": segredos[0]}]
    texto = "".join(json.dumps(e) for e in eventlog.build([laudo(extra=extra)]))
    for s in segredos + ["cfg.py", "log.py", "chave no codigo", "snippet", "descricao", "arquivo"]:
        assert s not in texto, s
    assert set(json.loads(json.dumps(eventlog.build([laudo()])[0]))) <= set(eventlog._schema()["properties"])


# ------------------------------------------------------------ CLI
def test_cli_pse_eventlog(tmp_path):
    l = laudo()
    (tmp_path / "l.json").write_text(json.dumps(l), encoding="utf-8")
    (tmp_path / "t.jsonl").write_text(json.dumps({"case_id": cid_s06(l), "activity": "triado", "timestamp": "2026-12-01T12:00:00Z", "actor": "revisor",
                                                  "state": "Possível falso positivo"}) + "\n", encoding="utf-8")
    out = tmp_path / "ev.jsonl"
    assert cli_main(["eventlog", "--input", str(tmp_path / "l.json"), "--triagem", str(tmp_path / "t.jsonl"), "--output", str(out)]) == 0
    linhas = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert len(linhas) == 3 and linhas[-1]["state"] == "Possível falso positivo"


def test_cli_entrada_invalida_nao_grava(tmp_path):
    (tmp_path / "l.json").write_text('{"schema": "x"}', encoding="utf-8")
    out = tmp_path / "ev.jsonl"
    assert cli_main(["eventlog", "--input", str(tmp_path / "l.json"), "--output", str(out)]) == 30 and not out.exists()
    assert cli_main(["eventlog", "--input", str(tmp_path / "nao.json"), "--output", str(out)]) == 30
