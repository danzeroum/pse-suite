"""v0.4.0 PR1: BTV-01..03, TRI-01..03, --as-of, --warn-days e allow_abbrev=False.

Fixtures 100% sinteticas (example.invalid, nomes genericos). Cada detector e
provado nos dois sentidos: morde no caso ruim e cala no caso bom. Tambem se
prova o Never-Echo: literais plantados no alvo nunca voltam no relatorio.
"""

import ast
import json
from pathlib import Path

import pytest

from pse import btv_manifest, extensoes, triage_expiry
from pse.cli import main
from pse.ext_base import DataInvalida, JsonInvalido, carregar_json_estrito, parse_data
from pse.model import EntradaInvalida

NL = chr(10)
ASPA = chr(34)
APOS = chr(39)
BARRA = chr(92)
RAIZ = Path(__file__).resolve().parent.parent
HOJE = parse_data("2026-12-24")


def manifesto(**extra):
    base = {
        "schema_version": "btv.host.manifest.v1",
        "host_id": "host.exemplo",
        "suite_version": "1.2.3",
        "adopted_pillars": ["btv-data"],
        "paths": {"data_catalog": "docs/btv/data-catalog.json"},
        "reading_modes": ["data_and_rls"],
        "metadata": {"owner": "time-exemplo"},
    }
    base.update(extra)
    return base


def escrever(repo, rel, texto):
    alvo = repo / rel
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text(texto, encoding="utf-8")
    return alvo


def repo_btv(tmp_path, dados=None):
    escrever(tmp_path, "btv.manifest.json", json.dumps(dados or manifesto(), indent=2))
    escrever(tmp_path, "docs/btv/data-catalog.json", "{}")
    return tmp_path


def simbolos(achados, code=None):
    return sorted(a.symbol for a in achados if code is None or a.code == code)


# ------------------------------------------------------------------ datas


@pytest.mark.parametrize(
    "texto", ["2026-12-24", "2024-02-29", "2026-12-24T10:00:00Z", "2026-12-24T10:00:00.123Z"]
)
def test_datas_validas(texto):
    assert parse_data(texto).year in (2024, 2026)


@pytest.mark.parametrize(
    "texto",
    [
        "2026-02-30",
        "2026-04-31",
        "2026-02-29",
        "2026-13-01",
        "2026-12-24T25:00:00Z",
        "2026-12-24T10:00:00+00:00",
        "24/12/2026",
        "",
        "0000-01-01",
    ],
)
def test_datas_impossiveis_ou_mal_formadas(texto):
    with pytest.raises(DataInvalida):
        parse_data(texto)


def test_data_nao_string_e_rejeitada():
    with pytest.raises(DataInvalida):
        parse_data(20261224)


@pytest.mark.parametrize(
    "texto",
    [
        "{" + ASPA + "a" + ASPA + ": 1.5}",
        "{" + ASPA + "a" + ASPA + ": 1e3}",
        "[NaN]",
        "[Infinity]",
        "{" + ASPA + "a" + ASPA + ": 1, " + ASPA + "a" + ASPA + ": 2}",
        "{",
    ],
)
def test_json_estrito_rejeita_float_constante_duplicata_e_lixo(texto):
    with pytest.raises(JsonInvalido):
        carregar_json_estrito(texto)


def test_json_estrito_aceita_inteiro_e_bool():
    assert carregar_json_estrito(
        "{" + ASPA + "a" + ASPA + ": 1, " + ASPA + "b" + ASPA + ": true}"
    ) == {"a": 1, "b": True}


# ----------------------------------------------------------------- BTV-01


def test_manifesto_limpo_nao_tem_achados(tmp_path):
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path))
    assert achados == []


def test_btv01_chave_desconhecida_na_raiz(tmp_path):
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path, manifesto(extra_chave="x")))
    assert simbolos(achados, "BTV-01") == ["unknown_root_key"]
    assert all(a.severity == "high" for a in achados)


def test_btv01_chave_obrigatoria_ausente(tmp_path):
    dados = manifesto()
    del dados["reading_modes"]
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path, dados))
    assert "missing_key_reading_modes" in simbolos(achados, "BTV-01")


@pytest.mark.parametrize(
    "caminho",
    ["../fora.json", "/etc/exemplo.json", "docs" + BARRA + "x.json", "C:/x.json", "a/../b.json"],
)
def test_btv01_path_traversal(tmp_path, caminho):
    dados = manifesto(paths={"data_catalog": caminho})
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path, dados))
    assert "path_traversal" in simbolos(achados, "BTV-01")


def test_btv01_caminho_declarado_inexistente(tmp_path):
    repo = repo_btv(tmp_path)
    (repo / "docs/btv/data-catalog.json").unlink()
    achados, _ = btv_manifest.analisar(repo)
    assert simbolos(achados, "BTV-01") == ["path_missing"]


def test_btv01_pilar_adotado_sem_caminho_de_contrato(tmp_path):
    dados = manifesto(adopted_pillars=["btv-data", "btv-redact"])
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path, dados))
    assert simbolos(achados, "BTV-01") == ["pillar_without_contract_path"]


def test_btv01_caminho_sem_pilar_adotado(tmp_path):
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path, manifesto(adopted_pillars=[])))
    assert simbolos(achados, "BTV-01") == ["path_without_adopted_pillar"]


def test_btv01_pilar_fora_do_enum_e_duplicado(tmp_path):
    achados, _ = btv_manifest.analisar(
        repo_btv(tmp_path, manifesto(adopted_pillars=["btv-data", "btv-data"]))
    )
    assert "adopted_pillars_invalid" in simbolos(achados)
    achados, _ = btv_manifest.analisar(
        repo_btv(tmp_path, manifesto(adopted_pillars=["btv-inexistente"]))
    )
    assert "adopted_pillars_invalid" in simbolos(achados)


def test_btv01_float_literal_no_manifesto_e_rejeitado(tmp_path):
    repo = repo_btv(tmp_path)
    texto = json.dumps(manifesto()).replace(ASPA + "time-exemplo" + ASPA, "1.5")
    escrever(repo, "btv.manifest.json", texto)
    achados, dados = btv_manifest.analisar(repo)
    assert dados is None
    assert simbolos(achados, "BTV-01") == ["manifest_json_invalid"]


def test_btv01_metadata_com_subsystem_e_proibida(tmp_path):
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path, manifesto(metadata={"subsystem": "x"})))
    assert "metadata_key_invalid" in simbolos(achados, "BTV-01")


def test_btv01_linha_aponta_para_a_chave(tmp_path):
    repo = repo_btv(tmp_path, manifesto(adopted_pillars=[]))
    achados, _ = btv_manifest.analisar(repo)
    linhas = (repo / "btv.manifest.json").read_text(encoding="utf-8").splitlines()
    achado = [a for a in achados if a.symbol == "path_without_adopted_pillar"][0]
    assert "data_catalog" in linhas[achado.line - 1]


# ----------------------------------------------------------------- BTV-02


@pytest.mark.parametrize("versao", ["1.2.3.dev0", "main"])
def test_btv02_suite_version_nao_pinada(tmp_path, versao):
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path, manifesto(suite_version=versao)))
    assert "suite_version_unpinned" in simbolos(achados, "BTV-02")


@pytest.mark.parametrize("ref", ["main", "feature/x", "1.0.0.dev0", "latest"])
def test_btv02_ref_de_pilar_solta_em_metadata(tmp_path, ref):
    dados = manifesto(metadata={"btv_data_ref": ref})
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path, dados))
    assert simbolos(achados, "BTV-02") == ["pillar_ref_unpinned"]


@pytest.mark.parametrize("ref", ["v1.2.3", "1.2.3", "a" * 40])
def test_btv02_ref_pinada_nao_dispara(tmp_path, ref):
    dados = manifesto(metadata={"btv_data_ref": ref})
    achados, _ = btv_manifest.analisar(repo_btv(tmp_path, dados))
    assert simbolos(achados, "BTV-02") == []


def test_btv02_dependencia_btv_em_main_ou_dev0(tmp_path):
    repo = repo_btv(tmp_path)
    escrever(
        repo,
        "requirements.txt",
        "btv-data @ git+https://example.invalid/btv-data.git@main" + NL + "requests==2.0.0" + NL,
    )
    escrever(
        repo,
        "pyproject.toml",
        "dependencies = [" + ASPA + "btv-guard==0.1.0.dev0" + ASPA + "]" + NL,
    )
    achados, _ = btv_manifest.analisar(repo)
    achados02 = [a for a in achados if a.code == "BTV-02"]
    assert sorted(a.path for a in achados02) == ["pyproject.toml", "requirements.txt"]
    assert {a.symbol for a in achados02} == {"dependency_ref_unpinned"}


def test_btv02_dependencia_pinada_nao_dispara(tmp_path):
    repo = repo_btv(tmp_path)
    escrever(repo, "requirements.txt", "btv-data==1.2.3" + NL)
    achados, _ = btv_manifest.analisar(repo)
    assert simbolos(achados, "BTV-02") == []


# ----------------------------------------------------------------- BTV-03


def workflow(*linhas_job):
    return NL.join(["name: regua", "on:", "  pull_request: {}", "jobs:"] + list(linhas_job)) + NL


JOB_SKIP = [
    "  btv-audit:",
    "    runs-on: ubuntu-latest",
    "    if: secrets.AUDIT_TOKEN != " + APOS + APOS,
    "    steps:",
    "      - run: echo auditar",
]

JOB_EXIT0 = [
    "  btv-audit:",
    "    runs-on: ubuntu-latest",
    "    steps:",
    "      - run: |",
    "          if [ -z " + ASPA + "$AUDIT_TOKEN" + ASPA + " ]; then",
    "            echo sem token",
    "            exit 0",
    "          fi",
]

JOB_LIMPO = [
    "  btv-audit:",
    "    runs-on: ubuntu-latest",
    "    steps:",
    "      - run: echo auditar",
]

JOB_OUTRO = [
    "  publicar:",
    "    runs-on: ubuntu-latest",
    "    if: secrets.DEPLOY_TOKEN != " + APOS + APOS,
    "    steps:",
    "      - run: echo publicar",
]


def test_btv03_job_de_auditoria_com_skip_silencioso(tmp_path):
    repo = repo_btv(tmp_path)
    escrever(repo, ".github/workflows/regua.yml", workflow(*JOB_SKIP))
    achados, _ = btv_manifest.analisar(repo)
    achado = [a for a in achados if a.code == "BTV-03"][0]
    assert (achado.symbol, achado.severity, achado.line) == (
        "job_skipped_when_secret_missing",
        "medium",
        7,
    )


def test_btv03_run_com_exit_zero_quando_token_vazio(tmp_path):
    repo = repo_btv(tmp_path)
    escrever(repo, ".github/workflows/regua.yml", workflow(*JOB_EXIT0))
    achados, _ = btv_manifest.analisar(repo)
    assert simbolos(achados, "BTV-03") == ["run_exit_zero_when_secret_missing"]


def test_btv03_job_limpo_e_job_que_nao_e_de_auditoria_nao_disparam(tmp_path):
    repo = repo_btv(tmp_path)
    escrever(repo, ".github/workflows/regua.yml", workflow(*(JOB_LIMPO + JOB_OUTRO)))
    achados, _ = btv_manifest.analisar(repo)
    assert simbolos(achados, "BTV-03") == []


def test_btv03_workflow_ilegivel_vira_achado(tmp_path):
    repo = repo_btv(tmp_path)
    escrever(repo, ".github/workflows/quebrado.yml", "jobs: [" + NL + "  - :")
    achados, _ = btv_manifest.analisar(repo)
    assert simbolos(achados, "BTV-03") == ["workflow_unreadable"]


# --------------------------------------------------- no-op sem manifesto


def test_sem_manifesto_e_sem_triagem_e_no_op_limpo(tmp_path):
    escrever(tmp_path, ".github/workflows/regua.yml", workflow(*JOB_SKIP))
    assert extensoes.executar(tmp_path, HOJE, 14) is None


# ----------------------------------------------------------------- TRI-*


def triagem(*itens):
    return NL.join(["itens:"] + list(itens)) + NL


def item(status="aceite_de_risco", data=None, ref="S-04", chave_data="revisar_ate"):
    linhas = ["  - check_id: " + ref, "    status: " + status]
    if data is not None:
        linhas.append("    " + chave_data + ": " + data)
    return NL.join(linhas)


def tri(texto, as_of=HOJE, warn=14):
    return triage_expiry.avaliar(texto, "triagem.yaml", as_of, warn)


def codigos(achados):
    return [(a.code, a.severity, a.symbol) for a in achados]


def test_tri01_aceite_sem_data(tmp_path):
    achados, _ = tri(triagem(item()))
    assert codigos(achados) == [("TRI-01", "high", "review_date_missing")]
    assert achados[0].line == 2


@pytest.mark.parametrize(
    "data", ["2026-02-30", "2026-04-31", "2026-02-29", "ontem", "~", ASPA + "2026-02-30" + ASPA]
)
def test_tri01_data_malformada_ou_impossivel(data):
    achados, _ = tri(triagem(item(data=data)))
    assert codigos(achados) == [("TRI-01", "high", "review_date_invalid")]


def test_tri01_chaves_em_ingles_e_status_com_hifen():
    achados, _ = tri(
        triagem(item(status="risk-accepted", data="2026-02-30", chave_data="review_due_at"))
    )
    assert codigos(achados) == [("TRI-01", "high", "review_date_invalid")]


def test_status_diferente_de_aceite_e_ignorado():
    achados, revogados = tri(
        triagem(item(status="aberto"), item(status="corrigido", data="2000-01-01"))
    )
    assert achados == [] and revogados == []


@pytest.mark.parametrize(
    "status",
    [
        "aceite_formal_com_prazo",
        "aceite-de-risco-com-prazo",
        "risk_accepted_pendente",
        "excecao_temporaria",
        "dispensa_de_risco",
        "waiver",
    ],
)
def test_tri01_status_de_aceite_fora_do_vocabulario_nao_passa_mudo(status):
    achados, revogados = tri(triagem(item(status=status, data="2030-01-01")))
    assert codigos(achados) == [("TRI-01", "high", "review_status_unknown")]
    assert revogados == []


def test_tri01_aceite_fora_do_vocabulario_sem_data_tambem_e_apontado():
    achados, _ = tri(triagem(item(status="aceite_formal_com_prazo")))
    assert codigos(achados) == [("TRI-01", "high", "review_status_unknown")]


def test_tri01_status_operacional_nao_vira_falso_positivo():
    achados, revogados = tri(
        triagem(
            item(status="pendente"),
            item(status="em_analise"),
            item(status="corrigido", data="2000-01-01"),
        )
    )
    assert achados == [] and revogados == []


def test_tri01_status_fora_do_vocabulario_nao_silencia_aceite():
    """O status nao reconhecido tambem nao liga o silenciamento (estado/aceites)."""
    texto = triagem(item(status="aceite_formal_com_prazo", data="2030-01-01"))
    assert triage_expiry.estado_aceites(texto, HOJE) == {}
    assert triage_expiry.aceites_por_item(texto, HOJE) == []


def test_tri01_status_fora_do_vocabulario_never_echo():
    """So arquivo:linha, codigo e simbolo; o texto do status jamais ecoa."""
    valor = "aceite_formal_SEGREDO-CLIENTE-777"
    achados, _ = tri(triagem(item(status=valor, data="2030-01-01")))
    bruto = json.dumps([a.to_dict() for a in achados])
    assert "SEGREDO-CLIENTE-777" not in bruto
    assert "aceite_formal" not in bruto


def test_tri02_vencido_revoga_o_silenciamento():
    achados, revogados = tri(triagem(item(data="2026-12-23")))
    assert codigos(achados) == [("TRI-02", "critical", "review_date_expired")]
    assert revogados == [{"ref": "S-04", "line": 2}]


def test_tri02_vence_no_proprio_dia_ainda_nao_esta_vencido():
    achados, revogados = tri(triagem(item(data="2026-12-24")))
    assert codigos(achados) == [("TRI-03", "warning", "review_date_within_warn_window")]
    assert revogados == []


@pytest.mark.parametrize(
    "data,warn,esperado",
    [
        ("2027-01-07", 14, ["TRI-03"]),
        ("2027-01-08", 14, []),
        ("2026-12-24", 0, ["TRI-03"]),
        ("2026-12-25", 0, []),
        ("2026-12-25T10:00:00Z", 5, ["TRI-03"]),
        ("2030-01-01", 14, []),
    ],
)
def test_tri03_janela_de_aviso(data, warn, esperado):
    achados, _ = tri(triagem(item(data=data)), warn=warn)
    assert [a.code for a in achados] == esperado


def test_tri_as_of_torna_a_avaliacao_deterministica():
    texto = triagem(item(data="2026-12-24"))
    assert [a.code for a in tri(texto, as_of=parse_data("2026-12-25"))[0]] == ["TRI-02"]
    assert [a.code for a in tri(texto, as_of=parse_data("2026-12-24"))[0]] == ["TRI-03"]


def test_triagem_como_lista_na_raiz_e_aceita():
    texto = (
        NL.join(["- check_id: P-04", "  status: aceite_de_risco", "  revisar_ate: 2020-01-01"]) + NL
    )
    achados, revogados = tri(texto)
    assert [a.code for a in achados] == ["TRI-02"] and revogados[0]["ref"] == "P-04"


def test_triagem_yaml_quebrado_e_entrada_invalida():
    with pytest.raises(EntradaInvalida):
        tri("itens: [" + NL + "  - :")


# ------------------------------------------------------------------- CLI


def rodar(tmp_path, *args):
    alvo = tmp_path / "alvo"
    saida = tmp_path / "laudo.json"
    rc = main(["--path", str(alvo), "--pilar", "security", "--output", str(saida), *args])
    return rc, (json.loads(saida.read_text(encoding="utf-8")) if saida.exists() else None)


@pytest.fixture
def alvo(tmp_path):
    base = tmp_path / "alvo"
    escrever(base, "app.py", "def somar(a, b):" + NL + "    return a + b" + NL)
    return base


def test_cli_sem_arquivos_do_btv_o_laudo_nao_muda(tmp_path, alvo):
    _, laudo = rodar(tmp_path)
    assert extensoes.CHAVE_RELATORIO not in laudo["relatorios"]


def test_cli_tri02_vencido_bloqueia_com_exit_10(tmp_path, alvo):
    escrever(alvo, "triagem.yaml", triagem(item(data="2026-12-23")))
    rc, laudo = rodar(tmp_path, "--as-of", "2026-12-24")
    assert rc == 10 and laudo["exit_code"] == 10 and laudo["veredito"] == "violacao"
    assert laudo["relatorios"][extensoes.CHAVE_RELATORIO]["por_codigo"] == {"TRI-02": 1}


def test_cli_as_of_decide_o_vencimento(tmp_path, alvo):
    escrever(alvo, "triagem.yaml", triagem(item(data="2026-12-24")))
    rc_hoje, _ = rodar(tmp_path, "--as-of", "2026-12-24")
    rc_depois, _ = rodar(tmp_path, "--as-of", "2026-12-25")
    assert rc_depois == 10 and rc_hoje != 10


def test_cli_tri03_nao_bloqueia(tmp_path, alvo):
    base_rc, _ = rodar(tmp_path)
    escrever(alvo, "triagem.yaml", triagem(item(data="2026-12-30")))
    rc, laudo = rodar(tmp_path, "--as-of", "2026-12-24")
    assert laudo["relatorios"][extensoes.CHAVE_RELATORIO]["por_codigo"] == {"TRI-03": 1}
    assert rc == base_rc


def test_cli_warn_days_controla_a_janela(tmp_path, alvo):
    escrever(alvo, "triagem.yaml", triagem(item(data="2026-12-30")))
    _, curto = rodar(tmp_path, "--as-of", "2026-12-24", "--warn-days", "5")
    _, longo = rodar(tmp_path, "--as-of", "2026-12-24", "--warn-days", "6")
    assert curto["relatorios"][extensoes.CHAVE_RELATORIO]["por_codigo"] == {}
    assert longo["relatorios"][extensoes.CHAVE_RELATORIO]["por_codigo"] == {"TRI-03": 1}


def test_cli_tri01_e_btv01_sao_high_e_bloqueiam(tmp_path, alvo):
    escrever(alvo, "triagem.yaml", triagem(item()))
    rc, laudo = rodar(tmp_path)
    assert rc != 0 and laudo["relatorios"][extensoes.CHAVE_RELATORIO]["por_codigo"] == {"TRI-01": 1}


@pytest.mark.parametrize(
    "flag,valor",
    [
        ("--as-of", "2026-02-30"),
        ("--as-of", "hoje"),
        ("--warn-days", "-1"),
        ("--warn-days", "1.5"),
        ("--warn-days", "abc"),
    ],
)
def test_cli_flags_invalidas_sao_entrada_invalida(tmp_path, alvo, flag, valor):
    rc, _ = rodar(tmp_path, flag, valor)
    assert rc == 30


def test_cli_manifesto_do_alvo_entra_no_relatorio(tmp_path, alvo):
    repo_btv(alvo, manifesto(adopted_pillars=[]))
    _, laudo = rodar(tmp_path)
    assert laudo["relatorios"][extensoes.CHAVE_RELATORIO]["por_codigo"]["BTV-01"] == 1


# ------------------------------------------------------------ Never-Echo


def test_never_echo_no_relatorio_e_nas_saidas(tmp_path, alvo, capsys):
    escrever(
        alvo,
        "triagem.yaml",
        NL.join(
            [
                "itens:",
                "  - check_id: S-04",
                "    status: aceite_de_risco",
                "    revisar_ate: SEGREDO-DATA-456",
                "    nota: SEGREDO-NOTA-123",
            ]
        )
        + NL,
    )
    escrever(
        alvo,
        "btv.manifest.json",
        json.dumps(manifesto(host_id="SEGREDO-HOST-789!", extra_x="SEGREDO-EXTRA-000")),
    )
    _, laudo = rodar(tmp_path)
    bruto = json.dumps(laudo["relatorios"][extensoes.CHAVE_RELATORIO])
    saidas = capsys.readouterr()
    for literal in (
        "SEGREDO-DATA-456",
        "SEGREDO-NOTA-123",
        "SEGREDO-HOST-789",
        "SEGREDO-EXTRA-000",
    ):
        assert literal not in bruto and literal not in saidas.out and literal not in saidas.err
    chaves = {frozenset(a) for a in laudo["relatorios"][extensoes.CHAVE_RELATORIO]["achados"]}
    assert chaves == {frozenset({"path", "line", "code", "severity", "symbol"})}


# ------------------------------------------------------- allow_abbrev=False


def test_cli_principal_recusa_abreviacao(tmp_path, alvo):
    with pytest.raises(SystemExit) as erro:
        main(["--pat", str(alvo)])
    assert erro.value.code == 2
    with pytest.raises(SystemExit):
        main(["--path", str(alvo), "--warn", "5"])


@pytest.mark.parametrize("sub", ["sarif", "eventlog", "evidence-bundle"])
def test_subcomandos_recusam_abreviacao(sub):
    with pytest.raises(SystemExit) as erro:
        main([sub, "--inp", "x.json"])
    assert erro.value.code == 2


def _chamadas(nome):
    for arq in sorted((RAIZ / "pse").rglob("*.py")):
        arvore = ast.parse(arq.read_text(encoding="utf-8"))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Call):
                func = no.func
                alvo_nome = (
                    func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
                )
                if alvo_nome == nome:
                    yield arq, no


@pytest.mark.parametrize("nome", ["ArgumentParser", "add_parser"])
def test_todo_parser_do_pacote_declara_allow_abbrev_false(nome):
    chamadas = list(_chamadas(nome))
    if nome == "ArgumentParser":
        assert len(chamadas) >= 4
    for arq, no in chamadas:
        kws = {k.arg: k.value for k in no.keywords}
        assert "allow_abbrev" in kws, arq.name
        assert (
            isinstance(kws["allow_abbrev"], ast.Constant) and kws["allow_abbrev"].value is False
        ), arq.name
