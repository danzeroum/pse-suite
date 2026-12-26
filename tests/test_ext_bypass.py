"""v0.4.0 PR3: BYP-01..05 (AST Python + SQL/Alembic), supressao auditavel e Never-Echo.

Cada detector e provado nos dois sentidos: morde no caso real e cala no seguro.
Nos snippets, o acento grave vira apostrofo (evita escapes no corpus).
"""

import json

import pytest

from pse import bypass_scanners as byp
from pse import extensoes
from pse.cli import main
from pse.ext_base import parse_data

NL = chr(10)
APOS = chr(39)
HOJE = parse_data("2026-12-24")


def gravar(base, rel, linhas):
    alvo = base / rel
    alvo.parent.mkdir(parents=True, exist_ok=True)
    texto = NL.join(linhas) + NL if isinstance(linhas, list) else linhas
    alvo.write_text(texto.replace("`", APOS), encoding="utf-8")
    return alvo


def rodar(base, arquivos, **kw):
    for rel, linhas in arquivos.items():
        gravar(base, rel, linhas)
    achados, _ = byp.varrer(base, **kw)
    return achados


def pares(achados):
    return [(a.code, a.symbol) for a in achados]


# ----------------------------------------------------------------- BYP-01

SQL_RUIM = [
    ["CREATE POLICY p ON t FOR SELECT USING (true);"],
    ["ALTER POLICY p ON t", "  USING (", "    TRUE", "  );"],
    ["create policy p on t using ( true )"],
]

SQL_BOM = [
    ["-- CREATE POLICY p ON t USING (true);"],
    ["/* CREATE POLICY p ON t USING (true); */"],
    ["CREATE POLICY p ON t USING (tenant_id = current_setting(`app.tenant`));"],
    ["SELECT * FROM t WHERE (true);"],
    ["CREATE POLICY p ON t", "-- USING (true)", "USING (owner_id = 1);"],
]


@pytest.mark.parametrize("linhas", SQL_RUIM)
def test_byp01_sql_morde(tmp_path, linhas):
    achados = rodar(tmp_path, {"db/policies.sql": linhas})
    assert pares(achados) == [("BYP-01", "policy_using_true")]
    assert achados[0].severity == "critical"


def test_byp01_linha_e_a_do_using(tmp_path):
    achados = rodar(tmp_path, {"db/p.sql": SQL_RUIM[1]})
    assert achados[0].line == 2 and achados[0].path == "db/p.sql"


@pytest.mark.parametrize("linhas", SQL_BOM)
def test_byp01_sql_seguro_ou_comentado_nao_dispara(tmp_path, linhas):
    assert rodar(tmp_path, {"db/policies.sql": linhas}) == []


def test_byp01_alembic_op_execute(tmp_path):
    arquivos = {
        "migrations/versions/001.py": [
            "from alembic import op",
            "",
            "def upgrade():",
            "    op.execute(`CREATE POLICY p ON t USING (true)`)",
        ],
        "migrations/versions/002.py": [
            "from alembic import op",
            "import sqlalchemy as sa",
            "",
            "def upgrade():",
            "    op.execute(sa.text(`ALTER POLICY p ON t USING (true)`))",
        ],
    }
    achados = rodar(tmp_path, arquivos)
    assert [(a.path, a.line, a.symbol) for a in achados] == [
        ("migrations/versions/001.py", 4, "policy_using_true"),
        ("migrations/versions/002.py", 5, "policy_using_true"),
    ]


def test_byp01_alembic_seguro_e_tests_ignorados(tmp_path):
    arquivos = {
        "migrations/versions/003.py": [
            "from alembic import op",
            "op.execute(`CREATE POLICY p ON t USING (tenant_id = 1)`)",
            "op.execute(`-- USING (true)`)",
        ],
        "tests/test_policy.sql": ["CREATE POLICY p ON t USING (true);"],
    }
    assert rodar(tmp_path, arquivos) == []


MIGRACAO_UP_DOWN = [
    "from alembic import op",
    "revision = `001`",
    "down_revision = None",
    "",
    "def upgrade():",
    "    op.execute(`ALTER POLICY p ON t USING (tenant_id = current_setting(`app.tenant`))`)",
    "",
    "def downgrade():",
    "    op.execute(`ALTER POLICY p ON t USING (true)`)",
]


def test_byp01_downgrade_de_migracao_alembic_nao_e_falso_positivo(tmp_path):
    """O rollback fiel recria a policy antiga: dentro de downgrade() nao morde."""
    assert rodar(tmp_path, {"migrations/versions/001.py": MIGRACAO_UP_DOWN}) == []


def test_byp01_upgrade_com_using_true_continua_critico(tmp_path):
    linhas = [
        "from alembic import op",
        "revision = `002`",
        "",
        "def upgrade():",
        "    op.execute(`CREATE POLICY p ON t USING (true)`)",
        "",
        "def downgrade():",
        "    op.execute(`DROP POLICY p ON t`)",
    ]
    achados = rodar(tmp_path, {"migrations/versions/002.py": linhas})
    assert [(a.line, a.code, a.severity) for a in achados] == [(5, "BYP-01", "critical")]


def test_byp01_funcao_auxiliar_chamada_de_downgrade_continua_critica(tmp_path):
    """A excecao cobre so o corpo literal de downgrade(), nunca auxiliar."""
    linhas = [
        "from alembic import op",
        "revision = `003`",
        "",
        "def upgrade():",
        "    pass",
        "",
        "def _recria_policy():",
        "    op.execute(`CREATE POLICY p ON t USING (true)`)",
        "",
        "def downgrade():",
        "    _recria_policy()",
    ]
    achados = rodar(tmp_path, {"migrations/versions/003.py": linhas})
    assert [(a.line, a.code, a.severity) for a in achados] == [(8, "BYP-01", "critical")]


def test_byp01_downgrade_generico_sem_alembic_continua_critico(tmp_path):
    """Par upgrade/downgrade sem ancora de Alembic nao compra a excecao."""
    linhas = [
        "def upgrade():",
        "    pass",
        "",
        "def downgrade():",
        "    op.execute(`CREATE POLICY p ON t USING (true)`)",
    ]
    achados = rodar(tmp_path, {"app/db.py": linhas})
    assert [(a.line, a.code) for a in achados] == [(5, "BYP-01")]


def test_byp01_downgrade_em_sql_puro_continua_critico(tmp_path):
    linhas = ["ALTER POLICY p ON t USING (true);"]
    achados = rodar(tmp_path, {"migrations/versions/004.sql": linhas})
    assert [(a.line, a.code) for a in achados] == [(1, "BYP-01")]


def test_byp01_downgrade_fora_do_modulo_alembic_no_nivel_de_modulo(tmp_path):
    """USING (true) no nivel de modulo continua critico mesmo com downgrade()."""
    linhas = [
        "from alembic import op",
        "revision = `005`",
        "op.execute(`CREATE POLICY p ON t USING (true)`)",
        "",
        "def upgrade():",
        "    pass",
        "",
        "def downgrade():",
        "    pass",
    ]
    achados = rodar(tmp_path, {"migrations/versions/005.py": linhas})
    assert [(a.line, a.code) for a in achados] == [(3, "BYP-01")]


# ----------------------------------------------------------------- BYP-02

PY_FLOAT_RUIM = [
    (["price: float = 0"], "float_annotation_financial"),
    (["amount = float(raw)"], "float_value_financial"),
    (["valor_total = 9.99"], "float_value_financial"),
    (["def f(preco: float):", "    return preco"], "float_annotation_financial"),
    (["x = Item(budget=1.5)"], "float_value_financial"),
    (["x = {`fee`: 0.5}"], "float_value_financial"),
    (["col = sa.Column(`cost`, sa.Float)"], "float_column_financial"),
    (["class A:", "    quota_limit: float | None = None"], "float_annotation_financial"),
]

PY_FLOAT_BOM = [
    ["price: int = 0"],
    ["amount = Decimal(raw)"],
    ["amount = Decimal(`9.99`)"],
    ["price_micros = 1500"],
    ["valor = int(x)"],
    ["score = float(raw)"],
    ["lat: float = 0.0"],
    ["lon = 1.5"],
    ["price_ratio = 0.5"],
    ["timeout = 1.5"],
    ["x = Item(score=1.5)"],
    ["col = sa.Column(`score`, sa.Float)"],
]


@pytest.mark.parametrize("linhas,simbolo", PY_FLOAT_RUIM)
def test_byp02_python_morde(tmp_path, linhas, simbolo):
    achados = rodar(tmp_path, {"app/dominio.py": linhas})
    assert pares(achados) == [("BYP-02", simbolo)]
    assert achados[0].severity == "high"


@pytest.mark.parametrize("linhas", PY_FLOAT_BOM)
def test_byp02_python_seguro_nao_dispara(tmp_path, linhas):
    assert rodar(tmp_path, {"app/dominio.py": linhas}) == []


def test_byp02_sql_real_e_double_precision(tmp_path):
    sql = ["CREATE TABLE t (", "  price REAL,", "  amount DOUBLE PRECISION,", "  id BIGINT", ");"]
    achados = rodar(tmp_path, {"db/schema.sql": sql})
    assert [(a.symbol, a.line) for a in achados] == [
        ("sql_float_column_financial", 2),
        ("sql_float_column_financial", 3),
    ]


def test_byp02_colunas_na_mesma_linha_colapsam_em_um_achado(tmp_path):
    sql = ["CREATE TABLE t (price REAL, amount DOUBLE PRECISION);"]
    assert pares(rodar(tmp_path, {"db/schema.sql": sql})) == [
        ("BYP-02", "sql_float_column_financial")
    ]


def test_byp02_sql_alter_type_e_alembic(tmp_path):
    arquivos = {
        "db/alter.sql": ["ALTER TABLE t ALTER COLUMN price SET DATA TYPE REAL;"],
        "migrations/versions/010.py": [
            "from alembic import op",
            "op.execute(`ALTER TABLE t ADD COLUMN preco DOUBLE PRECISION`)",
        ],
    }
    achados = rodar(tmp_path, arquivos)
    assert [(a.path, a.symbol) for a in achados] == [
        ("db/alter.sql", "sql_float_column_financial"),
        ("migrations/versions/010.py", "sql_float_column_financial"),
    ]


def test_byp02_sql_seguro_e_tests_ignorados(tmp_path):
    arquivos = {
        "db/ok.sql": ["CREATE TABLE t (score REAL, lat DOUBLE PRECISION, price BIGINT);"],
        "tests/test_preco.py": ["price = 9.99"],
    }
    assert rodar(tmp_path, arquivos) == []


# ----------------------------------------------------------------- BYP-03


@pytest.mark.parametrize(
    "rel,linhas,simbolo",
    [
        ("app/routes_public.py", ["from db import ops_session"], "ops_reference_ops_session"),
        (
            "app/routes_public_v2.py",
            ["import os", "url = os.environ[`DATABASE_OPS_URL`]"],
            "ops_reference_DATABASE_OPS_URL",
        ),
        ("app/api/public/pedidos.py", ["e = get_ops_engine()"], "ops_reference_get_ops_engine"),
        ("webhooks/stripe.py", ["s = db.ops_session"], "ops_reference_ops_session"),
    ],
)
def test_byp03_morde_em_rota_publica(tmp_path, rel, linhas, simbolo):
    achados = rodar(tmp_path, {rel: linhas})
    assert pares(achados) == [("BYP-03", simbolo)]
    assert achados[0].severity == "critical"


@pytest.mark.parametrize(
    "rel",
    [
        "app/models.py",
        "app/cli.py",
        "app/api/public/cli.py",
        "app/workers/job.py",
        "app/routes_operador_admin.py",
        "tests/routes_public_test.py",
    ],
)
def test_byp03_permitidos_e_fora_do_padrao_nao_disparam(tmp_path, rel):
    assert rodar(tmp_path, {rel: ["s = ops_session()"]}) == []


def test_byp03_padrao_publico_e_configuravel(tmp_path):
    arquivos = {"custom/handler.py": ["s = ops_session()"]}
    assert rodar(tmp_path, arquivos) == []
    achados = rodar(tmp_path, arquivos, publicos=("custom/*",))
    assert pares(achados) == [("BYP-03", "ops_reference_ops_session")]


# ----------------------------------------------------------------- BYP-04


@pytest.mark.parametrize(
    "linhas,simbolo",
    [
        (
            ["import argparse", "p = argparse.ArgumentParser(prog=`x`)"],
            "argparse_allow_abbrev_missing",
        ),
        (["p = ArgumentParser()"], "argparse_allow_abbrev_missing"),
        (["p = ArgumentParser(allow_abbrev=True)"], "argparse_allow_abbrev_true"),
        (["p = ArgumentParser(allow_abbrev=flag)"], "argparse_allow_abbrev_not_literal_false"),
        (["sub = s.add_parser(`a`)"], "argparse_allow_abbrev_missing"),
    ],
)
def test_byp04_morde(tmp_path, linhas, simbolo):
    achados = rodar(tmp_path, {"app/cli_x.py": linhas})
    assert pares(achados) == [("BYP-04", simbolo)]
    assert achados[0].severity == "medium"


@pytest.mark.parametrize(
    "rel,linhas",
    [
        ("app/cli_x.py", ["p = ArgumentParser(prog=`x`, allow_abbrev=False)"]),
        ("app/cli_x.py", ["sub = s.add_parser(`a`, allow_abbrev=False)"]),
        ("app/cli_x.py", ["p = ArgumentParser(**opcoes)"]),
        ("tests/test_cli.py", ["p = ArgumentParser()"]),
    ],
)
def test_byp04_seguro_e_tests_nao_disparam(tmp_path, rel, linhas):
    assert rodar(tmp_path, {rel: linhas}) == []


# ----------------------------------------------------------------- BYP-05

LOG_RUIM = [
    ("logger.info(f`login {phone}`)", "log_interpolates_sensitive"),
    ("logging.error(`falha %s` % cpf)", "log_interpolates_sensitive"),
    ("print(`token {}`.format(token))", "log_interpolates_sensitive"),
    ("logger.debug(`ok`, email)", "log_argument_sensitive"),
    ("log.warning(user.password)", "log_argument_sensitive"),
    ("logger.info(headers[`authorization`])", "log_argument_sensitive"),
    ("self.logger.error(f`{cnpj}`)", "log_interpolates_sensitive"),
    ("logger.info(f`{api_key}`)", "log_interpolates_sensitive"),
    ("logger.info(f`{conn.dsn}`)", "log_interpolates_sensitive"),
    ("logger.info(`x`, extra={`senha`: valor})", "log_argument_sensitive"),
    ("print(telefone, whatsapp)", "log_argument_sensitive"),
]

LOG_BOM = [
    "logger.info(f`ok {user_id}`)",
    "logger.info(redact_text(phone))",
    "logger.info(f`{mask_email(email)}`)",
    "logger.info(phone_hash)",
    "logger.info(f`{token_len}`)",
    "logger.info(`password reset sent`)",
    "logger.info(sha256_hex(cpf))",
    "logger.info(f`{email_count}`)",
    "logger.info(len(phone))",
    "logger.info(f`{customer_ref}`)",
    "logger.info(hash_value(secret))",
    "outro.info(phone)",
    "resultado = formatar(phone)",
]


@pytest.mark.parametrize("linha,simbolo", LOG_RUIM)
def test_byp05_morde(tmp_path, linha, simbolo):
    achados = rodar(tmp_path, {"app/svc.py": [linha]})
    assert pares(achados) == [("BYP-05", simbolo)]
    assert achados[0].severity == "high"


@pytest.mark.parametrize("linha", LOG_BOM)
def test_byp05_seguro_nao_dispara(tmp_path, linha):
    assert rodar(tmp_path, {"app/svc.py": [linha]}) == []


def test_byp05_ignora_tests(tmp_path):
    assert rodar(tmp_path, {"tests/test_log.py": ["logger.info(phone)"]}) == []


# ------------------------------------------------------ supressao auditavel


def test_supressao_valida_na_mesma_linha_e_na_anterior(tmp_path):
    arquivos = {
        "app/a.py": ["p = ArgumentParser()  # pse-ignore: BYP-04 reason=cli interno legado"],
        "app/b.py": ["# pse-ignore: BYP-04 reason=cli interno legado", "p = ArgumentParser()"],
        "db/c.sql": [
            "-- pse-ignore: BYP-01 reason=politica publica de referencia",
            "CREATE POLICY p ON t USING (true);",
        ],
    }
    assert rodar(tmp_path, arquivos) == []


@pytest.mark.parametrize(
    "comentario",
    ["# pse-ignore: BYP-04", "# pse-ignore: BYP-04 reason=", "# pse-ignore: BYP-04 reason=   "],
)
def test_supressao_sem_reason_nao_suprime_e_vira_achado(tmp_path, comentario):
    achados = rodar(tmp_path, {"app/a.py": [comentario, "p = ArgumentParser()"]})
    assert pares(achados) == [
        ("BYP-04", "suppression_without_reason"),
        ("BYP-04", "argparse_allow_abbrev_missing"),
    ]
    assert achados[0].line == 1


def test_supressao_de_outro_codigo_nao_vale(tmp_path):
    linhas = ["p = ArgumentParser()  # pse-ignore: BYP-05 reason=motivo qualquer"]
    assert pares(rodar(tmp_path, {"app/a.py": linhas})) == [
        ("BYP-04", "argparse_allow_abbrev_missing")
    ]


def test_ignore_sem_codigo_nao_suprime(tmp_path):
    linhas = ["p = ArgumentParser()  # pse-ignore reason=motivo"]
    assert pares(rodar(tmp_path, {"app/a.py": linhas})) == [
        ("BYP-04", "argparse_allow_abbrev_missing")
    ]


@pytest.mark.parametrize(
    "aceites,esperado",
    [
        ([("BYP-04", "", "vigente")], []),
        ([("BYP-04", "app/a.py", "vigente")], []),
        ([("BYP-04", "app/outro.py", "vigente")], [("BYP-04", "argparse_allow_abbrev_missing")]),
        ([("BYP-04", "", "vencido")], [("BYP-04", "argparse_allow_abbrev_missing")]),
        ([("BYP-05", "", "vigente")], [("BYP-04", "argparse_allow_abbrev_missing")]),
    ],
)
def test_aceite_datado_na_triagem(tmp_path, aceites, esperado):
    achados = rodar(tmp_path, {"app/a.py": ["p = ArgumentParser()"]}, aceites=aceites)
    assert pares(achados) == esperado


def triagem(data, ref="BYP-04"):
    return NL.join(
        [
            "itens:",
            "  - check_id: " + ref,
            "    status: aceite_de_risco",
            "    path: app/a.py",
            "    revisar_ate: " + data,
        ]
    )


def test_triagem_yaml_vigente_suprime_e_vencida_reativa(tmp_path):
    gravar(tmp_path, "app/a.py", ["p = ArgumentParser()"])
    gravar(tmp_path, "triagem.yaml", triagem("2027-03-01"))
    relatorio = extensoes.executar(tmp_path, HOJE, 14, scan_bypass=True)
    assert relatorio["achados"] == []
    gravar(tmp_path, "triagem.yaml", triagem("2026-12-01"))
    relatorio = extensoes.executar(tmp_path, HOJE, 14, scan_bypass=True)
    assert sorted((a["code"], a["symbol"]) for a in relatorio["achados"]) == [
        ("BYP-04", "argparse_allow_abbrev_missing"),
        ("TRI-02", "review_date_expired"),
    ]


# --------------------------------------------------- arquivos e ativacao


def test_arquivo_ilegivel_e_contado_nao_ignorado_em_silencio(tmp_path):
    gravar(tmp_path, "app/quebrado.py", ["def (:"])
    gravar(tmp_path, "app/ok.py", ["x = 1"])
    _, resumo = byp.varrer(tmp_path)
    assert resumo == {"arquivos_analisados": 1, "arquivos_ilegiveis": 1}


def test_sem_manifesto_e_sem_flag_o_scan_nao_roda(tmp_path):
    gravar(tmp_path, "app/routes_public.py", ["s = ops_session()"])
    assert extensoes.executar(tmp_path, HOJE, 14) is None


def test_flag_ativa_o_scan_e_o_manifesto_tambem(tmp_path):
    gravar(tmp_path, "app/routes_public.py", ["s = ops_session()"])
    relatorio = extensoes.executar(tmp_path, HOJE, 14, scan_bypass=True)
    assert relatorio["por_codigo"] == {"BYP-03": 1}
    assert relatorio["bypass_scan"]["arquivos_analisados"] == 1
    gravar(tmp_path, "btv.manifest.json", ["{}"])
    relatorio = extensoes.executar(tmp_path, HOJE, 14)
    assert relatorio["por_codigo"].get("BYP-03") == 1


def rodar_cli(tmp_path, *args):
    saida = tmp_path / "laudo.json"
    rc = main(
        ["--path", str(tmp_path / "alvo"), "--pilar", "security", "--output", str(saida), *args]
    )
    return rc, json.loads(saida.read_text(encoding="utf-8"))


@pytest.fixture
def alvo(tmp_path):
    gravar(tmp_path / "alvo", "app/routes_public.py", ["s = ops_session()"])
    return tmp_path / "alvo"


def test_cli_scan_bypass_critico_leva_a_exit_10(tmp_path, alvo):
    rc, laudo = rodar_cli(tmp_path, "--scan-bypass")
    assert rc == 10 and laudo["exit_code"] == 10
    assert laudo["relatorios"][extensoes.CHAVE_RELATORIO]["por_codigo"] == {"BYP-03": 1}


def test_cli_sem_flag_laudo_nao_muda(tmp_path, alvo):
    _, laudo = rodar_cli(tmp_path)
    assert extensoes.CHAVE_RELATORIO not in laudo["relatorios"]


def test_cli_recusa_abreviacao_de_scan_bypass(tmp_path, alvo):
    with pytest.raises(SystemExit) as erro:
        main(["--path", str(alvo), "--scan", "--pilar", "security"])
    assert erro.value.code == 2


# ------------------------------------------------------------ Never-Echo


def test_never_echo_relatorio_e_saidas(tmp_path, alvo, capsys):
    gravar(
        alvo,
        "app/svc.py",
        [
            "password = `SEGREDO-LITERAL-999`",
            "logger.info(f`dsn {dsn} postgres://u:SEGREDO-DSN-111@h`)",
            "price = 9.99",
            "apelido = `SEGREDO-APELIDO-222`",
        ],
    )
    _, laudo = rodar_cli(tmp_path, "--scan-bypass")
    relatorio = laudo["relatorios"][extensoes.CHAVE_RELATORIO]
    bruto = json.dumps(relatorio)
    saidas = capsys.readouterr()
    for literal in (
        "SEGREDO-LITERAL-999",
        "SEGREDO-DSN-111",
        "SEGREDO-APELIDO-222",
        "9.99",
        "postgres",
    ):
        assert literal not in bruto
        assert literal not in saidas.out and literal not in saidas.err
    chaves = {frozenset(a) for a in relatorio["achados"]}
    assert chaves == {frozenset({"path", "line", "code", "severity", "symbol"})}
    achados = {(a["path"], a["line"], a["code"]) for a in relatorio["achados"]}
    assert ("app/svc.py", 2, "BYP-05") in achados and ("app/svc.py", 3, "BYP-02") in achados


def test_never_echo_ate_na_supressao_sem_motivo(tmp_path):
    linhas = ["p = ArgumentParser()  # pse-ignore: BYP-04 reason=", "chave = `SEGREDO-CHAVE-333`"]
    achados = rodar(tmp_path, {"app/a.py": linhas})
    assert "SEGREDO-CHAVE-333" not in json.dumps([a.to_dict() for a in achados])


# ------------------------------------------------- paridade com o catalogo
def _byp_declarados():
    from pathlib import Path

    import yaml

    from pse import catalogo

    texto = Path(catalogo._ARQUIVO).read_text(encoding="utf-8")
    return yaml.safe_load(texto).get("bypass_checks", {})


def _byp_implementados():
    import ast
    import re
    from pathlib import Path

    fonte = Path(byp.__file__).read_text(encoding="utf-8")
    codigos = set()
    for no in ast.walk(ast.parse(fonte)):
        if isinstance(no, ast.Constant) and isinstance(no.value, str):
            if re.fullmatch(r"BYP-[0-9]{2}", no.value):
                codigos.add(no.value)
    return codigos


def test_byp_paridade_codigo_e_catalogo():
    implementados = _byp_implementados()
    declarados = set(_byp_declarados())
    assert implementados == {f"BYP-0{i}" for i in range(1, 6)}
    assert implementados - declarados == set(), "BYP sem entrada no catalogo"
    assert declarados - implementados == set(), "BYP no catalogo sem detector"


def test_byp_entradas_seguem_o_padrao_do_catalogo():
    from pse import catalogo

    campos = {"pack", "domain", "titulo", "capability", "base_legal", "modo", "status"}
    caps = set()
    for cid, m in _byp_declarados().items():
        assert set(m) == campos, cid
        assert m["status"] == catalogo.IMPLEMENTADO, cid
        assert m["pack"] in catalogo.PREFIXO_DO_PILAR, cid
        assert m["capability"].split(".")[0] == m["pack"], cid
        assert set(m["domain"]) <= set(catalogo.DOMINIOS), cid
        caps.add(m["capability"])
    assert len(caps) == len(_byp_declarados()), "capability duplicada"
    assert not caps & set(catalogo.capabilities().values())
    assert not [c for c in catalogo.CATALOGO if c.startswith("BYP-")]
