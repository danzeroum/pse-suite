"""v0.4.0 PR2: ponte btv.data.catalog.v1 (P-04, P-05, S-22, S-04) e BTV-04.

Fixture sintetica aderente ao schema btv.data.catalog.v1 lido do contrato real.
Zero import de pilar btv-*: o leitor e JSON puro.
"""

import json
import re
from pathlib import Path

import pytest

from pse import data_catalog_bridge as ponte
from pse import extensoes, triage_expiry
from pse.cli import main
from pse.ext_base import parse_data
from pse.model import EntradaInvalida

NL = chr(10)
RAIZ = Path(__file__).resolve().parent.parent
HOJE = parse_data("2026-12-24")
REL = "docs/btv/data-catalog.json"


def catalogo():
    return {
        "schema_version": "btv.data.catalog.v1",
        "catalog_id": "exemplo.catalogo",
        "managed_schemas": ["app"],
        "datasets": [
            {
                "schema": "app",
                "table": "clientes",
                "storage_layer": "app_hot",
                "rls_classification": "tenant_scoped",
                "columns": [
                    {
                        "name": "id",
                        "sensitivity": "internal",
                        "semantics": "opaque_id",
                        "nullable": False,
                        "null_policy": "forbidden",
                    },
                    {
                        "name": "email",
                        "sensitivity": "pii",
                        "semantics": "text_sanitized",
                        "nullable": False,
                        "null_policy": "forbidden",
                        "purpose": "contato operacional",
                        "legal_basis": "contract_execution",
                        "legal_basis_justification": "necessario para executar o contrato",
                        "retention_ref": "retention.clientes_v1",
                    },
                    {
                        "name": "saude",
                        "sensitivity": "sensitive_pii",
                        "semantics": "text_sanitized",
                        "nullable": True,
                        "null_policy": "honest_null",
                        "purpose": "tutela da saude do titular",
                        "legal_basis": "health_protection",
                        "legal_basis_justification": (
                            "tutela da saude em procedimento realizado por profissional de saude"
                        ),
                        "retention_ref": "retention.saude_v1",
                        "safeguard": ["encryption_at_rest", "access_logging"],
                    },
                ],
            }
        ],
        "external_flows": [
            {
                "flow_id": "envio_exemplo",
                "partner_ref": "parceiro.exemplo",
                "direction": "outbound",
                "dataset": "app.clientes",
                "columns": ["email"],
                "carries_personal_data": True,
                "dpa_status": "signed",
            }
        ],
    }


def col(dados, nome):
    return next(c for c in dados["datasets"][0]["columns"] if c["name"] == nome)


def escrever(base, rel, texto):
    alvo = base / rel
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(texto, encoding="utf-8")
    return alvo


def gravar(base, dados, rel=REL):
    return escrever(base, rel, json.dumps(dados, indent=2))


def analisar(base, dados, aceites=None):
    caminho = gravar(base, dados)
    return ponte.analisar(base, caminho, REL, HOJE, aceites or {})


def pares(achados):
    return sorted((a.code, a.symbol) for a in achados)


def triagem_s04(data, ref="S-04", status="aceite_de_risco"):
    return NL.join(
        ["itens:", "  - check_id: " + ref, "    status: " + status, "    revisar_ate: " + data]
    )


def fluxo(dados, **campos):
    dados["external_flows"][0].update(campos)
    return dados


def test_catalogo_limpo_nao_tem_achados(tmp_path):
    assert analisar(tmp_path, catalogo()) == []


def test_p04_schema_version_diferente(tmp_path):
    dados = catalogo()
    dados["schema_version"] = "btv.data.catalog.v0"
    assert pares(analisar(tmp_path, dados)) == [("P-04", "schema_version_mismatch")]


def test_p04_datasets_ausente_ou_vazio(tmp_path):
    dados = catalogo()
    dados["datasets"] = []
    assert pares(analisar(tmp_path, dados)) == [("P-04", "datasets_missing")]


def test_p04_coluna_sem_classificacao(tmp_path):
    dados = catalogo()
    del col(dados, "id")["sensitivity"]
    assert pares(analisar(tmp_path, dados)) == [("P-04", "column_unclassified")]


def test_p04_sensibilidade_fora_do_enum(tmp_path):
    dados = catalogo()
    col(dados, "id")["sensitivity"] = "ultra"
    assert pares(analisar(tmp_path, dados)) == [("P-04", "column_unclassified")]


def test_p04_dataset_sem_colunas_so_se_nao_for_isento(tmp_path):
    dados = catalogo()
    dados["datasets"][0]["columns"] = []
    assert pares(analisar(tmp_path, dados)) == [("P-04", "dataset_without_columns")]
    dados["datasets"][0]["rls_classification"] = "explicitly_exempt"
    assert analisar(tmp_path, dados) == []


def test_p04_float_literal_e_rejeitado(tmp_path):
    dados = catalogo()
    col(dados, "id")["semantics"] = 1.5
    assert pares(analisar(tmp_path, dados)) == [("P-04", "catalog_json_invalid")]


def test_p04_linha_aponta_para_a_coluna(tmp_path):
    dados = catalogo()
    del col(dados, "id")["sensitivity"]
    caminho = gravar(tmp_path, dados)
    achado = ponte.analisar(tmp_path, caminho, REL, HOJE, {})[0]
    linhas = caminho.read_text(encoding="utf-8").splitlines()
    assert "id" in linhas[achado.line - 1]


@pytest.mark.parametrize("coluna", ["email", "saude"])
def test_p05_pii_sem_retention_ref(tmp_path, coluna):
    dados = catalogo()
    del col(dados, coluna)["retention_ref"]
    assert pares(analisar(tmp_path, dados)) == [("P-05", "retention_ref_missing")]


def test_p05_retention_ref_fora_do_formato_opaco(tmp_path):
    dados = catalogo()
    col(dados, "email")["retention_ref"] = "Retencao Invalida"
    assert pares(analisar(tmp_path, dados)) == [("P-05", "retention_ref_missing")]


def test_p05_coluna_nao_pessoal_dispensa_retention_ref(tmp_path):
    assert "retention_ref" not in col(catalogo(), "id")
    assert analisar(tmp_path, catalogo()) == []


def test_s22_sem_purpose(tmp_path):
    dados = catalogo()
    del col(dados, "email")["purpose"]
    assert pares(analisar(tmp_path, dados)) == [("S-22", "purpose_missing")]


def test_s22_sem_base_legal_ou_fora_do_enum(tmp_path):
    dados = catalogo()
    del col(dados, "email")["legal_basis"]
    assert pares(analisar(tmp_path, dados)) == [("S-22", "legal_basis_missing")]
    col(dados, "email")["legal_basis"] = "porque_sim"
    assert pares(analisar(tmp_path, dados)) == [("S-22", "legal_basis_missing")]


def test_s22_justificativa_curta(tmp_path):
    dados = catalogo()
    col(dados, "email")["legal_basis_justification"] = "curta"
    assert pares(analisar(tmp_path, dados)) == [("S-22", "legal_basis_justification_insufficient")]


def test_s22_sensivel_exige_justificativa_de_30_e_salvaguarda(tmp_path):
    dados = catalogo()
    col(dados, "saude")["legal_basis_justification"] = "x" * 20
    del col(dados, "saude")["safeguard"]
    assert pares(analisar(tmp_path, dados)) == [
        ("S-22", "legal_basis_justification_insufficient"),
        ("S-22", "safeguard_missing"),
    ]


def test_s22_salvaguarda_fora_do_enum_ou_duplicada(tmp_path):
    dados = catalogo()
    col(dados, "saude")["safeguard"] = ["magia"]
    assert pares(analisar(tmp_path, dados)) == [("S-22", "safeguard_missing")]
    col(dados, "saude")["safeguard"] = ["access_logging", "access_logging"]
    assert pares(analisar(tmp_path, dados)) == [("S-22", "safeguard_missing")]


def test_s22_pii_comum_nao_exige_salvaguarda(tmp_path):
    assert "safeguard" not in col(catalogo(), "email")
    assert analisar(tmp_path, catalogo()) == []


@pytest.mark.parametrize("status", ["pending", "not_applicable"])
def test_s04_fluxo_com_dado_pessoal_sem_dpa_assinado(tmp_path, status):
    achados = analisar(tmp_path, fluxo(catalogo(), dpa_status=status))
    assert pares(achados) == [("S-04", "dpa_not_signed")]
    assert achados[0].severity == "high"


def test_s04_fluxo_sem_dado_pessoal_nao_dispara(tmp_path):
    dados = fluxo(catalogo(), dpa_status="pending", carries_personal_data=False)
    assert analisar(tmp_path, dados) == []


def test_s04_estrutura_invalida_do_fluxo(tmp_path):
    dados = fluxo(catalogo(), carries_personal_data="sim")
    assert pares(analisar(tmp_path, dados)) == [("S-04", "flow_structure_invalid")]


def test_s04_risk_accepted_vigente_fica_silenciado(tmp_path):
    dados = fluxo(catalogo(), dpa_status="risk_accepted", review_due_at="2027-03-01T00:00:00Z")
    assert analisar(tmp_path, dados) == []


def test_s04_risk_accepted_vencido_reativa_como_critico(tmp_path):
    dados = fluxo(catalogo(), dpa_status="risk_accepted", review_due_at="2026-12-01T00:00:00Z")
    achados = analisar(tmp_path, dados)
    assert pares(achados) == [("S-04", "dpa_risk_acceptance_expired")]
    assert achados[0].severity == "critical"


def test_s04_risk_accepted_com_data_impossivel(tmp_path):
    dados = fluxo(catalogo(), dpa_status="risk_accepted", review_due_at="2026-02-30T00:00:00Z")
    assert pares(analisar(tmp_path, dados)) == [("S-04", "dpa_review_date_invalid")]


def test_s04_risk_accepted_sem_data_de_revisao(tmp_path):
    dados = fluxo(catalogo(), dpa_status="risk_accepted")
    assert pares(analisar(tmp_path, dados)) == [("S-04", "dpa_review_date_invalid")]


def test_s04_aceite_vigente_na_triagem_silencia_o_fluxo_pendente(tmp_path):
    dados = fluxo(catalogo(), dpa_status="pending")
    assert analisar(tmp_path, dados, {"S-04": "vigente"}) == []


def test_s04_aceite_vencido_na_triagem_reativa_o_fluxo_pendente(tmp_path):
    dados = fluxo(catalogo(), dpa_status="pending")
    achados = analisar(tmp_path, dados, {"S-04": "vencido"})
    assert pares(achados) == [("S-04", "dpa_not_signed_acceptance_expired")]
    assert achados[0].severity == "critical"


def test_s04_aceite_vencido_na_triagem_revoga_o_risk_accepted_do_fluxo(tmp_path):
    dados = fluxo(catalogo(), dpa_status="risk_accepted", review_due_at="2027-03-01T00:00:00Z")
    achados = analisar(tmp_path, dados, {"S-04": "vencido"})
    assert pares(achados) == [("S-04", "dpa_risk_acceptance_revoked_by_triage")]


def test_estado_aceites_vigente_vencido_e_dominancia():
    texto = NL.join(
        [
            "itens:",
            "  - check_id: S-04",
            "    status: aceite_de_risco",
            "    revisar_ate: 2027-03-01",
            "  - check_id: S-04",
            "    status: aceite_de_risco",
            "    revisar_ate: 2026-12-01",
            "  - check_id: P-04",
            "    status: risk_accepted",
            "    review_due_at: 2027-03-01",
        ]
    )
    assert triage_expiry.estado_aceites(texto, HOJE) == {"S-04": "vencido", "P-04": "vigente"}


def test_estado_aceites_ignora_data_invalida_item_sem_ref_e_outros_status():
    texto = NL.join(
        [
            "itens:",
            "  - check_id: S-04",
            "    status: aceite_de_risco",
            "    revisar_ate: 2026-02-30",
            "  - status: aceite_de_risco",
            "    revisar_ate: 2027-03-01",
            "  - check_id: P-04",
            "    status: aberto",
            "    revisar_ate: 2027-03-01",
        ]
    )
    assert triage_expiry.estado_aceites(texto, HOJE) == {}


def preparar(base, dados, triagem=None):
    gravar(base, dados)
    if triagem is not None:
        escrever(base, "triagem.yaml", triagem)
    return base


def codigos(relatorio):
    return sorted((a["code"], a["symbol"]) for a in relatorio["achados"])


def test_aceite_vencido_na_triagem_reativa_o_s04_junto_com_tri02(tmp_path):
    base = preparar(tmp_path, fluxo(catalogo(), dpa_status="pending"), triagem_s04("2026-12-01"))
    relatorio = extensoes.executar(base, HOJE, 14)
    assert codigos(relatorio) == [
        ("S-04", "dpa_not_signed_acceptance_expired"),
        ("TRI-02", "review_date_expired"),
    ]


def test_aceite_vigente_na_triagem_silencia_o_s04(tmp_path):
    base = preparar(tmp_path, fluxo(catalogo(), dpa_status="pending"), triagem_s04("2027-03-01"))
    assert extensoes.executar(base, HOJE, 14)["achados"] == []


def test_as_of_muda_o_destino_do_fluxo(tmp_path):
    base = preparar(tmp_path, fluxo(catalogo(), dpa_status="pending"), triagem_s04("2026-12-30"))
    antes = extensoes.executar(base, HOJE, 0)
    depois = extensoes.executar(base, parse_data("2027-01-02"), 0)
    assert antes["achados"] == []
    assert ("S-04", "dpa_not_signed_acceptance_expired") in codigos(depois)


def test_descoberta_padrao_manifesto_e_flag(tmp_path):
    assert extensoes.executar(tmp_path, HOJE, 14) is None
    gravar(tmp_path, catalogo())
    assert extensoes.executar(tmp_path, HOJE, 14)["achados"] == []

    outro = tmp_path / "outro"
    gravar(outro, fluxo(catalogo(), dpa_status="pending"), "dados/catalogo.json")
    escrever(
        outro,
        "btv.manifest.json",
        json.dumps(
            {
                "schema_version": "btv.host.manifest.v1",
                "host_id": "host.exemplo",
                "suite_version": "1.2.3",
                "adopted_pillars": ["btv-data"],
                "paths": {"data_catalog": "dados/catalogo.json"},
                "reading_modes": ["data_and_rls"],
            }
        ),
    )
    assert codigos(extensoes.executar(outro, HOJE, 14)) == [("S-04", "dpa_not_signed")]

    relatorio = extensoes.executar(tmp_path, HOJE, 14, str(outro / "dados/catalogo.json"))
    assert codigos(relatorio) == [("S-04", "dpa_not_signed")]


def test_flag_data_catalog_inexistente_e_entrada_invalida(tmp_path):
    with pytest.raises(EntradaInvalida):
        extensoes.executar(tmp_path, HOJE, 14, str(tmp_path / "nao-existe.json"))


LEGADO_COERENTE = NL.join(
    [
        "tables:",
        "  clientes:",
        "    fields:",
        "      saude:",
        "        class: sensitive",
        "      email:",
        "        class: personal",
    ]
)


def test_btv04_aviso_quando_os_dois_catalogos_coexistem(tmp_path):
    gravar(tmp_path, catalogo())
    escrever(tmp_path, "tests/qa/catalog.yaml", LEGADO_COERENTE)
    achados = ponte.analisar(tmp_path, tmp_path / REL, REL, HOJE, {})
    assert pares(achados) == [("BTV-04", "dual_catalog_consolidate")]
    assert achados[0].severity == "warning"


def test_btv04_sem_catalogo_legado_nao_ha_aviso(tmp_path):
    assert analisar(tmp_path, catalogo()) == []


def test_btv04_divergencia_critica_em_sensitive_pii(tmp_path):
    gravar(tmp_path, catalogo())
    escrever(tmp_path, "tests/qa/catalog.yaml", LEGADO_COERENTE.replace("sensitive", "personal"))
    achados = ponte.analisar(tmp_path, tmp_path / REL, REL, HOJE, {})
    erros = [a for a in achados if a.symbol == "sensitive_pii_divergence"]
    assert len(erros) == 1 and erros[0].severity == "high" and erros[0].line >= 1


def test_btv04_divergencia_critica_em_dpa_status(tmp_path):
    gravar(tmp_path, catalogo())
    escrever(tmp_path, "tests/qa/catalog.yaml", LEGADO_COERENTE)
    manifesto = NL.join(["integrations:", "  - name: parceiro.exemplo", "    dpa_signed: false"])
    escrever(tmp_path, ".privacy/third-party-manifest.yml", manifesto)
    achados = ponte.analisar(tmp_path, tmp_path / REL, REL, HOJE, {})
    assert ("BTV-04", "dpa_status_divergence") in pares(achados)


def test_btv04_dpa_coerente_nao_diverge(tmp_path):
    gravar(tmp_path, catalogo())
    escrever(tmp_path, "tests/qa/catalog.yaml", LEGADO_COERENTE)
    manifesto = NL.join(["integrations:", "  - name: parceiro.exemplo", "    dpa_signed: true"])
    escrever(tmp_path, ".privacy/third-party-manifest.yml", manifesto)
    achados = ponte.analisar(tmp_path, tmp_path / REL, REL, HOJE, {})
    assert pares(achados) == [("BTV-04", "dual_catalog_consolidate")]


def rodar(tmp_path, *args):
    saida = tmp_path / "laudo.json"
    rc = main(
        ["--path", str(tmp_path / "alvo"), "--pilar", "security", "--output", str(saida), *args]
    )
    return rc, json.loads(saida.read_text(encoding="utf-8"))


@pytest.fixture
def alvo(tmp_path):
    base = tmp_path / "alvo"
    escrever(base, "app.py", "def somar(a, b):" + NL + "    return a + b" + NL)
    return base


def test_cli_flag_data_catalog_e_exit_code(tmp_path, alvo):
    caminho = gravar(tmp_path, fluxo(catalogo(), dpa_status="pending"), "externo/catalogo.json")
    rc, laudo = rodar(tmp_path, "--as-of", "2026-12-24", "--data-catalog", str(caminho))
    relatorio = laudo["relatorios"][extensoes.CHAVE_RELATORIO]
    assert codigos(relatorio) == [("S-04", "dpa_not_signed")]
    assert rc in (11, 20) and rc == laudo["exit_code"]


def test_cli_aceite_vencido_na_triagem_leva_a_exit_10(tmp_path, alvo):
    gravar(alvo, fluxo(catalogo(), dpa_status="pending"))
    escrever(alvo, "triagem.yaml", triagem_s04("2026-12-01"))
    rc, laudo = rodar(tmp_path, "--as-of", "2026-12-24")
    assert rc == 10 and laudo["veredito"] == "violacao"


def test_cli_data_catalog_inexistente_e_entrada_invalida(tmp_path, alvo):
    rc = main(["--path", str(alvo), "--data-catalog", str(tmp_path / "nao-existe.json")])
    assert rc == 30


def test_cli_recusa_abreviacao_de_data_catalog(tmp_path, alvo):
    with pytest.raises(SystemExit) as erro:
        main(["--path", str(alvo), "--data-cat", "x.json"])
    assert erro.value.code == 2


def test_never_echo_da_ponte(tmp_path, alvo, capsys):
    dados = catalogo()
    col(dados, "email")["retention_ref"] = "SEGREDO-REF-456!"
    col(dados, "email")["purpose"] = "x"
    col(dados, "email")["legal_basis_justification"] = "SEGREDO-JUST"
    fluxo(dados, partner_ref="segredo.parceiro.123", dpa_status="pending")
    gravar(alvo, dados)
    _, laudo = rodar(tmp_path)
    relatorio = laudo["relatorios"][extensoes.CHAVE_RELATORIO]
    bruto = json.dumps(relatorio)
    saidas = capsys.readouterr()
    for literal in (
        "SEGREDO-REF-456",
        "SEGREDO-JUST",
        "segredo.parceiro.123",
        "contato operacional",
    ):
        assert literal not in bruto and literal not in saidas.out and literal not in saidas.err
    esperado = {frozenset({"path", "line", "code", "severity", "symbol"})}
    assert {frozenset(a) for a in relatorio["achados"]} == esperado


def test_nenhum_modulo_ou_teste_importa_o_pilar_de_dados():
    pilar = "btv" + "_data"
    rx = re.compile("^[ ]*(import|from)[ ]+" + pilar, re.M)
    alvos = sorted((RAIZ / "pse").rglob("*.py")) + sorted((RAIZ / "tests").glob("*.py"))
    ofensores = [p.name for p in alvos if rx.search(p.read_text(encoding="utf-8"))]
    assert ofensores == []


def test_pyproject_nao_depende_de_pilar_btv():
    texto = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
    dependencias = texto.split("dependencies = [")[1].split("]")[0]
    assert "btv" not in dependencias.lower()
