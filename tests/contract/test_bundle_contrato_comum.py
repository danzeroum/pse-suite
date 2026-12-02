"""O bundle da pse-suite tem de ser aceito pelo verificador do common-controls (ADR-002).

Dois defeitos que nenhum teste isolado pegava, achados pela validação entre repositórios:
  1. o hash canônico usava outra serialização -> "hash canônico não confere";
  2. `producer.suite_commit` vinha de `artifact.repo_commit`, que é o commit do ALVO auditado.
Sem rede e sem importar o common-controls: o vetor dourado foi calculado lá (ADR-002) e congelado aqui.
"""
import copy
import hashlib
import json
from pathlib import Path

import pytest

from pse.adapters.evidence_bundle_v1 import AdapterError, adapt, canonical_hash

FIX = Path(__file__).resolve().parent / "fixtures"
# calculado por common-controls/ci/canonical_evidence.py (compute_canonical_hash) sobre DOC
DOC = {"evidence_bundle": {"schema_version": "evidence-bundle/v1-draft", "a": "é",
                           "z": [1, {"b": 2, "a": 1}], "integrity": {}}}
GOLDEN = "sha256:40b721eadf1639208e8d79db8a92ff6e2ed778159bedb353e96e9a1fda218d73"
SUITE = "a" * 40


def _laudo():
    return json.loads((FIX / "laudo-conforme.json").read_text(encoding="utf-8"))


def _ctx(**extra):
    c = json.loads((FIX / "context-strict.json").read_text(encoding="utf-8"))
    c.update(extra)
    return c


def test_hash_canonico_bate_com_o_vetor_do_adr_002():
    assert canonical_hash(DOC) == GOLDEN


def test_hash_ignora_so_o_canonical_hash_e_muda_com_qualquer_campo():
    d = copy.deepcopy(DOC)
    d["evidence_bundle"]["integrity"]["canonical_hash"] = "sha256:" + "0" * 64
    assert canonical_hash(d) == GOLDEN
    d["evidence_bundle"]["a"] = "e"
    assert canonical_hash(d) != GOLDEN  # mutação: adulterar o conteúdo muda o hash


def test_bundle_emitido_se_autoverifica_pelo_algoritmo_do_adr():
    doc = adapt(_laudo(), _ctx())
    assert doc["evidence_bundle"]["integrity"]["canonical_hash"] == canonical_hash(doc)
    payload = json.dumps({"evidence_bundle": {**doc["evidence_bundle"], "integrity": {}}}, sort_keys=True,
                         separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    assert doc["evidence_bundle"]["integrity"]["canonical_hash"] == "sha256:" + hashlib.sha256(payload).hexdigest()


def test_adulterar_o_bundle_invalida_o_hash():
    doc = adapt(_laudo(), _ctx())
    doc["evidence_bundle"]["assertions"][0]["status"] = "failed"
    assert doc["evidence_bundle"]["integrity"]["canonical_hash"] != canonical_hash(doc)


def test_suite_commit_vem_do_contexto_nao_do_alvo():
    laudo = _laudo()
    laudo["artifact"]["repo_commit"] = "b" * 40  # commit do ALVO
    assert adapt(laudo, _ctx(suite_commit=SUITE))["evidence_bundle"]["producer"]["suite_commit"] == SUITE


def test_laudo_sem_repo_commit_funciona_com_suite_commit_no_contexto():
    laudo = _laudo()
    laudo["artifact"]["repo_commit"] = None  # alvo fora de git
    assert adapt(laudo, _ctx(suite_commit=SUITE))["evidence_bundle"]["producer"]["suite_commit"] == SUITE


def test_sem_nenhum_commit_da_suite_recusa():
    laudo = _laudo()
    laudo["artifact"]["repo_commit"] = None
    with pytest.raises(AdapterError, match="commit da suíte"):
        adapt(laudo, _ctx())
