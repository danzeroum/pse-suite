"""Fase 2 (v0.21.0): exportador SARIF 2.1.0.

Positivo (valida no esquema vendorizado), negativo (entrada inválida não grava),
mutação (o invariante "o que não é achado não some" morde).
"""
import copy
import hashlib
import json
from pathlib import Path

import pytest

from pse import catalogo, sarif
from pse.cli import main as cli_main

REPO = Path(__file__).resolve().parent.parent
FIX = REPO / "tests" / "contract" / "fixtures"
VENDOR = REPO / "pse" / "schemas" / "vendor"


def _laudo():
    return {
        "schema": "laudo-pse-1.0",
        "artifact": {"suite": "pse-suite", "suite_version": "0.21.0",
                     "catalog_hash": "ab" * 32, "repo_commit": "c" * 40},
        "veredito": "violacao", "exit_code": 10,
        "checks_executados": ["P-01", "S-06"],
        "checks_pulados": [{"id": "E-00", "motivo": "pack de etica fora de escopo"}],
        "checks_indeterminados": [{"id": "S-18", "motivo": "sem manifesto de terceiros"}],
        "checks_nao_habilitados": [{"id": "P-05", "motivo": "Trabalho A nao habilitado"}],
        "packs_fora_de_escopo": [{"pack": "ethics", "motivo": "sem decisao automatizada"}],
        "alcance": {"lidos": [], "alcance_parcial": [{"linguagem": "Rust", "arquivos": 3}],
                    "fora_de_alcance": [{"linguagem": "Go", "arquivos": 7}]},
        "findings": [
            {"check_id": "P-01", "pack": "privacy", "severidade": "MEDIO", "titulo": "PII em log",
             "descricao": "log sem mascara", "recomendacao": "mascarar",
             "arquivo": "app/log.py", "linha": 10, "domain": ["backend"]},
            {"check_id": "S-06", "pack": "security", "severidade": "CRITICO", "titulo": "Credencial",
             "descricao": "chave no codigo", "recomendacao": "mover", "snippet": "k=AKIAIOSFODNN7EXAMPLE",
             "arquivo": "cfg.py", "linha": 3, "domain": ["backend"]},
            {"check_id": "P-14", "pack": "privacy", "severidade": "BAIXO", "titulo": "PII no storage",
             "descricao": "d", "recomendacao": "r", "arquivo": "a.ts", "linha": 1},
            {"check_id": "S-13", "pack": "security", "severidade": "ALTO", "titulo": "Pilha exposta",
             "descricao": "d", "recomendacao": "r", "arquivo": "api.py", "linha": 9},
            {"check_id": "P-24", "pack": "privacy", "severidade": "INFO", "titulo": "Metadado",
             "descricao": "d", "recomendacao": "r"},
        ],
    }


def _invariantes(doc, laudo):
    """O que NUNCA pode faltar no SARIF — usado também pela mutação."""
    run = doc["runs"][0]
    notifs = run["invocations"][0]["toolExecutionNotifications"]
    estados = {n["properties"]["estado"] for n in notifs}
    ids = {n.get("descriptor", {}).get("id") for n in notifs}
    assert "indeterminado" in estados and "S-18" in ids, "indeterminado sumiu"
    assert "fora_de_alcance" in estados, "fora de alcance sumiu"
    assert "auditado_parcial" in estados, "auditado parcial sumiu"
    assert "pulado" in estados and "nao_habilitado" in estados
    assert len(run["results"]) == len(laudo["findings"])


# ------------------------------------------------------------- positivo
def test_gera_sarif_valido_no_esquema_vendorizado():
    doc = sarif.converter(_laudo())
    sarif.validar(doc)
    assert doc["version"] == "2.1.0"
    assert doc["runs"][0]["tool"]["driver"]["name"] == "pse-suite"


def test_rule_id_e_properties_da_regua():
    doc = sarif.converter(_laudo())
    rules = {r["id"]: r for r in doc["runs"][0]["tool"]["driver"]["rules"]}
    assert set(rules) == set(catalogo.CATALOGO)  # 58 regras
    p = rules["P-01"]["properties"]
    assert p == {"pilar": "privacy", "dominio": ["backend"], "base_legal": "LGPD Art. 46",
                 "capability": "privacy.log-pii-masking"}
    assert {r["ruleId"] for r in doc["runs"][0]["results"]} <= set(rules)


def test_nivel_por_severidade():
    doc = sarif.converter(_laudo())
    nivel = {r["ruleId"]: r["level"] for r in doc["runs"][0]["results"]}
    assert nivel == {"S-06": "error", "S-13": "error", "P-01": "warning",
                     "P-14": "note", "P-24": "note"}


def test_resultados_ordenados_por_severidade():
    ids = [r["ruleId"] for r in sarif.converter(_laudo())["runs"][0]["results"]]
    assert ids[:2] == ["S-06", "S-13"]


def test_nao_achado_nao_some():
    laudo = _laudo()
    _invariantes(sarif.converter(laudo), laudo)


def test_localizador_arquivo_linha():
    r = next(r for r in sarif.converter(_laudo())["runs"][0]["results"] if r["ruleId"] == "P-01")
    loc = r["locations"][0]["physicalLocation"]
    assert loc["artifactLocation"]["uri"] == "app/log.py"
    assert loc["region"]["startLine"] == 10


def test_fingerprints_estaveis_e_independentes_da_linha():
    a = sarif.converter(_laudo())["runs"][0]["results"]
    laudo2 = _laudo()
    for f in laudo2["findings"]:
        if f.get("linha"):
            f["linha"] += 40  # o código andou
    b = sarif.converter(laudo2)["runs"][0]["results"]
    fa = [r["partialFingerprints"]["pseFinding/v1"] for r in a]
    fb = [r["partialFingerprints"]["pseFinding/v1"] for r in b]
    assert fa == fb
    assert len(set(fa)) == len(fa)


def test_ocorrencias_identicas_desempatam():
    laudo = _laudo()
    laudo["findings"].append(copy.deepcopy(laudo["findings"][0]))
    fps = [r["partialFingerprints"]["pseFinding/v1"]
           for r in sarif.converter(laudo)["runs"][0]["results"]]
    assert len(set(fps)) == len(fps)


# ---------------------------------------------------------- sanitização
def test_nunca_exporta_snippet_nem_literal():
    laudo = json.loads((FIX / "laudo-violacao.json").read_text(encoding="utf-8"))
    laudo["findings"][0]["descricao"] = 'api_key = "AKIAIOSFODNN7EXAMPLE" em config.py:42; cpf 123.456.789-09'
    texto = json.dumps(sarif.converter(laudo), ensure_ascii=False)
    assert "AKIAIOSFODNN7EXAMPLE" not in texto
    assert "123.456.789-09" not in texto
    assert "snippet" not in texto


# --------------------------------------------------------------- limite
def test_limite_de_5000_trunca_com_aviso_e_mantem_os_mais_severos():
    laudo = _laudo()
    base = laudo["findings"][0]
    laudo["findings"] = [dict(base, linha=i + 1, titulo=f"t{i}") for i in range(5000)]
    laudo["findings"].append(dict(_laudo()["findings"][1], titulo="crit"))  # CRITICO no fim
    doc = sarif.converter(laudo)
    run = doc["runs"][0]
    assert len(run["results"]) == 5000
    assert run["results"][0]["level"] == "error"  # o CRITICO sobreviveu ao corte
    assert run["properties"]["truncated"] is True
    assert run["properties"]["total_findings"] == 5001
    notifs = run["invocations"][0]["toolExecutionNotifications"]
    assert any(n["properties"].get("estado") == "truncado" and n["properties"]["omitidos"] == 1
               for n in notifs)


def test_sem_truncamento_abaixo_do_limite():
    run = sarif.converter(_laudo())["runs"][0]
    assert run["properties"]["truncated"] is False


def test_cli_avisa_no_stderr_ao_truncar(tmp_path, capsys):
    laudo = _laudo()
    laudo["findings"] = laudo["findings"][:3]
    (tmp_path / "l.json").write_text(json.dumps(laudo), encoding="utf-8")
    rc = cli_main(["sarif", "--input", str(tmp_path / "l.json"),
                   "--output", str(tmp_path / "o.sarif"), "--max-results", "2"])
    assert rc == 0
    assert "AVISO" in capsys.readouterr().err
    assert len(json.loads((tmp_path / "o.sarif").read_text())["runs"][0]["results"]) == 2


# -------------------------------------------------------------- negativo
@pytest.mark.parametrize("mut", [
    lambda l: l.update(schema="outro"),
    lambda l: l["artifact"].pop("suite_version"),
    lambda l: l.update(findings="nao-e-lista"),
    lambda l: l["findings"][0].update(check_id="X-99"),
    lambda l: l["findings"][0].update(severidade="GRAVISSIMO"),
])
def test_entrada_invalida_e_recusada(mut):
    laudo = _laudo()
    mut(laudo)
    with pytest.raises(sarif.SarifError):
        sarif.converter(laudo)


def test_cli_entrada_invalida_nao_grava(tmp_path):
    (tmp_path / "l.json").write_text('{"schema": "x"}', encoding="utf-8")
    rc = cli_main(["sarif", "--input", str(tmp_path / "l.json"), "--output", str(tmp_path / "o.sarif")])
    assert rc == 30 and not (tmp_path / "o.sarif").exists()
    assert cli_main(["sarif", "--input", str(tmp_path / "nao.json"), "--output", str(tmp_path / "o")]) == 30


def test_cli_ponta_a_ponta(tmp_path):
    (tmp_path / "l.json").write_text(json.dumps(_laudo()), encoding="utf-8")
    assert cli_main(["sarif", "--input", str(tmp_path / "l.json"), "--output", str(tmp_path / "pse.sarif")]) == 0
    sarif.validar(json.loads((tmp_path / "pse.sarif").read_text(encoding="utf-8")))


# -------------------------------------------------------------- mutação
def test_mutacao_documento_invalido_e_reprovado_pelo_esquema():
    doc = sarif.converter(_laudo())
    for mut in (lambda d: d.pop("version"),
                lambda d: d["runs"][0]["results"][0].update(level="critico"),
                lambda d: d["runs"][0]["results"][0].pop("message"),
                lambda d: d["runs"][0]["tool"]["driver"].pop("name")):
        m = copy.deepcopy(doc)
        mut(m)
        with pytest.raises(sarif.SarifError):
            sarif.validar(m)


def test_mutacao_perder_notificacao_e_detectada(monkeypatch):
    laudo = _laudo()
    monkeypatch.setattr(sarif, "_notificacoes", lambda l: [])
    with pytest.raises(AssertionError):
        _invariantes(sarif.converter(laudo), laudo)


def test_mutacao_perder_indeterminado_e_detectada():
    laudo = _laudo()
    laudo["checks_indeterminados"] = []
    with pytest.raises(AssertionError):
        _invariantes(sarif.converter(laudo), _laudo())


def _sem_literal(doc):
    texto = json.dumps(doc, ensure_ascii=False)
    assert "AKIAIOSFODNN7EXAMPLE" not in texto, "literal vazou no SARIF"


def test_mutacao_snippet_vazando_e_detectada():
    """Se o exportador passasse a copiar o snippet, a trava de literal reprova."""
    laudo = _laudo()
    _sem_literal(sarif.converter(laudo))  # estado correto: passa
    doc = sarif.converter(laudo)
    doc["runs"][0]["results"][1]["properties"]["snippet"] = laudo["findings"][1]["snippet"]
    with pytest.raises(AssertionError):
        _sem_literal(doc)


# ------------------------------------------------------------- vendor
def test_esquema_vendorizado_integro_e_sem_rede():
    esperado, nome = (VENDOR / "SHA256SUMS").read_text().split()
    assert nome == "sarif-schema-2.1.0.json"
    real = hashlib.sha256((VENDOR / nome).read_bytes()).hexdigest()
    assert real == esperado, "esquema SARIF vendorizado foi alterado"
    assert "2.1.0" in json.loads((VENDOR / nome).read_text())["title"]
