"""Item 5 (ADR-008): `scope_coverage` opcional no evidence-bundle — AUDITADO PARCIAL / FORA DE ALCANCE no contrato."""
import copy
import json
import re
from pathlib import Path

import jsonschema
import pytest

from pse.adapters.evidence_bundle_v1 import adapt, canonical_hash, scope_coverage
from pse.cli import main as cli_main

FIX = Path(__file__).resolve().parent / "fixtures"
SUITE = "a" * 40
# Cópia do subesquema de common-controls/schemas/evidence-bundle-v1-draft.schema.json (ADR-008). Se o contrato
# mudar lá, esta cópia e `scope_coverage()` mudam juntas — e o teste de fixture congelada abaixo denuncia a deriva.
SUB = {"type": "object", "required": ["version", "partial", "out_of_scope"], "additionalProperties": False,
       "properties": {"version": {"const": "1"},
                      "partial": {"type": "array", "items": {"$ref": "#/$defs/s"}},
                      "out_of_scope": {"type": "array", "items": {"$ref": "#/$defs/s"}}},
       "$defs": {"s": {"type": "object", "required": ["kind", "name", "files"], "additionalProperties": False,
                       "properties": {"kind": {"enum": ["language"]},
                                      "name": {"type": "string", "pattern": r"^[A-Za-z0-9+#.\- ]{1,40}$"},
                                      "files": {"type": "integer", "minimum": 1}}}}}
ALCANCE = {"lidos": [{"linguagem": "Python", "arquivos": 4, "ferramenta": "ast"}],
           "alcance_parcial": [{"linguagem": "Rust", "arquivos": 3, "tecnica": "regex", "checks": ["P-01"], "nota": "texto longo /home/x/proj"}],
           "fora_de_alcance": [{"linguagem": "Go", "arquivos": 5}, {"linguagem": ".toml (linguagem nao reconhecida)", "arquivos": 2},
                               {"linguagem": ".yml (linguagem nao reconhecida)", "arquivos": 1}, {"linguagem": "Go", "arquivos": 2}],
           "arquivos_fora_de_alcance": 10, "arquivos_em_alcance_parcial": 3, "nota": "n"}


def laudo(alcance=ALCANCE):
    l = json.loads((FIX / "laudo-conforme.json").read_text(encoding="utf-8"))
    if alcance is not None:
        l["alcance"] = copy.deepcopy(alcance)
    return l


def ctx(**kw):
    c = json.loads((FIX / "context-strict.json").read_text(encoding="utf-8"))
    c.update(suite_commit=SUITE, **kw)
    return c


def valida(sc):
    jsonschema.validate(sc, SUB)


def test_padrao_nao_emite_o_campo_novo_compat_com_consumidor_antigo():
    assert "scope_coverage" not in adapt(laudo(), ctx())["evidence_bundle"]


def test_opt_in_emite_o_alcance_e_valida_no_contrato():
    b = adapt(laudo(), ctx(include_scope_coverage=True))["evidence_bundle"]
    sc = b["scope_coverage"]
    valida(sc)
    assert sc["partial"] == [{"kind": "language", "name": "Rust", "files": 3}]
    assert sc["out_of_scope"] == [{"kind": "language", "name": ".toml", "files": 2}, {"kind": "language", "name": ".yml", "files": 1},
                                  {"kind": "language", "name": "Go", "files": 7}]  # nomes normalizados, Go agregado
    assert b["integrity"]["canonical_hash"] == canonical_hash({"evidence_bundle": b})


def test_so_linguagem_e_contagem_nunca_caminho_nota_ou_ferramenta():
    txt = json.dumps(adapt(laudo(), ctx(include_scope_coverage=True))["evidence_bundle"]["scope_coverage"])
    for proibido in ("/home", "texto longo", "regex", "tecnica", "ferramenta", "P-01", "ast"):
        assert proibido not in txt, proibido


def test_laudo_sem_alcance_nao_declara_nada_mesmo_com_opt_in():
    assert scope_coverage(laudo(alcance=None)) is None
    assert "scope_coverage" not in adapt(laudo(alcance=None), ctx(include_scope_coverage=True))["evidence_bundle"]


def test_alcance_vazio_e_declarado_vazio():
    sc = adapt(laudo({"alcance_parcial": [], "fora_de_alcance": []}), ctx(include_scope_coverage=True))["evidence_bundle"]["scope_coverage"]
    assert sc == {"version": "1", "partial": [], "out_of_scope": []}


def test_o_alcance_esta_no_hash_adulterar_invalida():
    doc = adapt(laudo(), ctx(include_scope_coverage=True))
    doc["evidence_bundle"]["scope_coverage"]["out_of_scope"] = []
    assert doc["evidence_bundle"]["integrity"]["canonical_hash"] != canonical_hash(doc)


def test_mutacao_nome_sem_normalizar_violaria_o_contrato():
    bruto = {"kind": "language", "name": ".toml (linguagem nao reconhecida)", "files": 2}
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"version": "1", "partial": [], "out_of_scope": [bruto]}, SUB)


def test_fixture_congelada_do_common_controls_tem_a_mesma_forma():
    f = FIX / "scope-coverage-reference.json"
    sc = json.loads(f.read_text(encoding="utf-8"))
    valida(sc)
    assert set(sc) == {"version", "partial", "out_of_scope"}
    assert set(adapt(laudo(), ctx(include_scope_coverage=True))["evidence_bundle"]["scope_coverage"]) == set(sc)


def test_cli_flag_include_scope_coverage(tmp_path):
    (tmp_path / "l.json").write_text(json.dumps(laudo()), encoding="utf-8")
    (tmp_path / "c.json").write_text(json.dumps(ctx()), encoding="utf-8")
    base = ["evidence-bundle", "--input-laudo", str(tmp_path / "l.json"), "--context", str(tmp_path / "c.json")]
    assert cli_main(base + ["--output", str(tmp_path / "a.json")]) == 0
    assert cli_main(base + ["--output", str(tmp_path / "b.json"), "--include-scope-coverage"]) == 0
    assert "scope_coverage" not in json.loads((tmp_path / "a.json").read_text())["evidence_bundle"]
    assert "scope_coverage" in json.loads((tmp_path / "b.json").read_text())["evidence_bundle"]
