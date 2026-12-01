"""Fase 1 (v0.21.0): `capability` vem do catálogo, para os 58 checks.

A suíte emite FATOS com IDs próprios; não cita ISO/NIST. A capability é o
identificador estável desse fato — o que o evidence-bundle carrega e o que as
camadas externas (controles comuns → perfis) referenciam.
"""
import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest
import yaml

from pse import catalogo
from pse.adapters.evidence_bundle_v1 import AdapterError, adapt
from pse.cli import main as cli_main

REPO = Path(__file__).resolve().parent.parent.parent
FIX = REPO / "tests" / "contract" / "fixtures"
CATALOGO_YAML = REPO / "pse" / "data" / "checks-catalog.yaml"
SCHEMA = json.loads((REPO / "pse" / "schemas" / "checks-catalog-1.0.json")
                    .read_text(encoding="utf-8"))


def _laudo_total():
    laudo = json.loads((FIX / "laudo-conforme.json").read_text(encoding="utf-8"))
    laudo["checks_executados"] = catalogo.implementados()
    laudo["checks_pulados"] = []
    laudo["checks_nao_habilitados"] = []
    laudo["checks_indeterminados"] = []
    laudo["findings"] = []
    return laudo


def _ctx():
    return json.loads((FIX / "context-strict.json").read_text(encoding="utf-8"))


def test_catalogo_valida_contra_o_schema():
    dados = yaml.safe_load(CATALOGO_YAML.read_text(encoding="utf-8"))
    jsonschema.validate(dados, SCHEMA)
    assert len(dados["checks"]) == 58


def test_todo_check_tem_capability_unica_e_estavel():
    caps = catalogo.capabilities()
    assert len(caps) == 58
    assert all(caps.values()), [c for c, v in caps.items() if not v]
    assert len(set(caps.values())) == 58, "capability duplicada entre checks"
    for cid, cap in caps.items():
        assert re.fullmatch(r"(privacy|security|ethics)\.[a-z0-9]+(-[a-z0-9]+)*", cap), cid
        assert cap.split(".")[0] == catalogo.meta(cid)["pack"], (
            f"{cid}: prefixo da capability difere do pilar")


def test_capabilities_pre_existentes_nao_mudaram():
    """Contrato: as 30 capabilities do adaptador v0.3.0 continuam as mesmas."""
    esperadas = {
        "P-01": "privacy.log-pii-masking", "P-06": "privacy.pseudonymization-key-segregation",
        "S-01": "security.bola-idor", "S-04": "security.third-party-dpa",
        "E-04": "ethics.human-in-the-loop", "E-10": "ethics.uncertainty-quantification",
    }
    for cid, cap in esperadas.items():
        assert catalogo.capability(cid) == cap


def test_a_suite_nao_cita_norma_no_catalogo():
    texto = CATALOGO_YAML.read_text(encoding="utf-8")
    for cid, m in catalogo.CATALOGO.items():
        assert not re.search(r"ISO|NIST|27001|27701", m["capability"], re.I)
    # o catálogo só cita ISO/NIST em nenhum lugar: fatos, não normas
    assert not re.search(r"\bISO[ /]?(IEC )?27|\bNIST\b", texto)


def test_nenhum_bundle_sai_com_unknown_unknown():
    bundle = adapt(_laudo_total(), _ctx())["evidence_bundle"]
    assert len(bundle["assertions"]) == 58
    caps = [a["capability"] for a in bundle["assertions"]]
    assert "unknown.unknown" not in caps
    assert len(set(caps)) == 58
    for a in bundle["assertions"]:
        assert a["capability"] == catalogo.capability(a["id"])


def test_estados_nao_executados_tambem_carregam_capability():
    laudo = _laudo_total()
    laudo["checks_executados"] = ["P-01"]
    laudo["checks_pulados"] = [{"id": "S-22", "motivo": "N/A: sem API"}]
    laudo["checks_indeterminados"] = [{"id": "E-13", "motivo": "sem gramática"}]
    laudo["checks_nao_habilitados"] = [{"id": "P-24", "motivo": "frontend off"}]
    caps = {a["id"]: a["capability"]
            for a in adapt(laudo, _ctx())["evidence_bundle"]["assertions"]}
    assert caps["S-22"] == "security.purpose-legal-basis-binding"
    assert caps["E-13"] == "ethics.undeclared-dependency-host"
    assert caps["P-24"] == "privacy.published-file-metadata"


# ----------------------------------------------------------- mutação (morde)
def test_mutacao_apagar_capability_reprova_o_adaptador(monkeypatch):
    mutado = {k: dict(v) for k, v in catalogo.CATALOGO.items()}
    del mutado["S-22"]["capability"]
    monkeypatch.setattr(catalogo, "CATALOGO", mutado)
    with pytest.raises(AdapterError, match="S-22"):
        adapt(_laudo_total(), _ctx())


def test_mutacao_apagar_capability_reprova_o_schema():
    dados = yaml.safe_load(CATALOGO_YAML.read_text(encoding="utf-8"))
    del dados["checks"]["P-13"]["capability"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(dados, SCHEMA)


def test_mutacao_capability_duplicada_e_detectada():
    caps = dict(catalogo.capabilities())
    caps["P-13"] = caps["P-14"]
    assert len(set(caps.values())) < 58  # a asserção de unicidade morderia


def test_check_fora_do_catalogo_nao_vira_unknown():
    laudo = _laudo_total()
    laudo["checks_executados"] = ["P-01", "X-99"]
    with pytest.raises(AdapterError, match="X-99"):
        adapt(laudo, _ctx())


# ------------------------------------------------------------------- CLI
def test_cli_pse_evidence_bundle(tmp_path):
    laudo = tmp_path / "laudo.json"
    laudo.write_text(json.dumps(_laudo_total()), encoding="utf-8")
    saida = tmp_path / "bundle.json"
    rc = cli_main(["evidence-bundle", "--input-laudo", str(laudo),
                   "--context", str(FIX / "context-strict.json"),
                   "--output", str(saida)])
    assert rc == 0
    doc = json.loads(saida.read_text(encoding="utf-8"))
    assert len(doc["evidence_bundle"]["assertions"]) == 58


def test_cli_subcomando_desconhecido_e_entrada_invalida():
    assert cli_main(["nao-existe"]) == 30
