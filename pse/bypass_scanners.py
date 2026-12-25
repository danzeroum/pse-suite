"""BYP-01..05: detectores de bypass por AST Python e parser leve de SQL/Alembic.

  BYP-01 (critical) CREATE/ALTER POLICY com USING (true), em .sql e op.execute
                    (excecao AST: so o corpo literal de downgrade() de migracao
                    Alembic, que recria a policy antiga para rollback fiel)
  BYP-02 (high)     float/REAL/DOUBLE PRECISION em campo financeiro ou de cota
  BYP-03 (critical) credencial/sessao do banco operacional em rota publica
  BYP-04 (medium)   ArgumentParser/add_parser sem allow_abbrev=False
  BYP-05 (high)     log/print recebendo identificador sensivel

Never-Echo (Zero-PII): o relatorio leva so path, line, code, severity e
symbol (nome fixo do padrao). Nenhum literal, DSN ou valor de variavel do
alvo e copiado. Ignora tests/. Comentarios SQL (-- e bloco) nao contam.

Supressao auditavel: `pse-ignore: BYP-0X reason=<motivo>` na linha ou na
linha anterior, ou aceite vigente em triagem.yaml. Sem reason nao suprime e
vira achado (suppression_without_reason).
"""

import ast
import fnmatch
import re
from pathlib import Path

from pse.engine import scan
from pse.ext_base import AchadoExt

TAB = chr(9)
QUEBRA = chr(10)
CR = chr(13)
APOS = chr(39)
WS = "[ " + TAB + QUEBRA + CR + "]*"
WS1 = "[ " + TAB + QUEBRA + CR + "]+"
IDENT = "([a-z_][a-z0-9_]*)"
FIM = "(?![a-z0-9_])"
TIPO_REAL = "(real|double" + WS1 + "precision|float4|float8|float)"

_RX_POLICY = re.compile("(create|alter)" + WS1 + "policy", re.I)
_RX_USING_TRUE = re.compile("using" + WS + "[(]" + WS + "true" + WS + "[)]", re.I)
_RX_COLUNA = re.compile(IDENT + WS1 + TIPO_REAL + FIM, re.I)
_RX_ALTER_TIPO = re.compile(
    "column" + WS1 + IDENT + WS1 + "(set" + WS1 + "data" + WS1 + ")?type" + WS1 + TIPO_REAL + FIM,
    re.I,
)
_RX_IGNORE = re.compile("pse-ignore:[ ]*(BYP-0[1-5])(.*)")
_RX_REASON = re.compile("[ ]+reason=([^ ].*)")

FINANCEIROS = frozenset(
    [
        "price",
        "preco",
        "amount",
        "valor",
        "cost",
        "custo",
        "micros",
        "fee",
        "taxa",
        "quota",
        "budget",
    ]
)
NAO_FINANCEIROS = frozenset(["score", "ratio", "lat", "lon"])
SENSIVEIS = frozenset(
    [
        "phone",
        "telefone",
        "whatsapp",
        "cpf",
        "cnpj",
        "email",
        "password",
        "senha",
        "token",
        "secret",
        "dsn",
        "authorization",
        "totp",
    ]
)
OPACOS = ("id", "ref", "hash", "len", "count")
PREFIXOS_SEGUROS = ("redact_", "mask_", "sha256", "hash_")
NIVEIS_LOG = ("debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "log")
RECEPTORES_LOG = ("logger", "logging", "log", "_log", "_logger")
NOMES_OPS = ("DATABASE_OPS_URL", "ops_session", "get_ops_engine")
PUBLICOS_PADRAO = ("routes_public*", "api/public*", "webhooks*")
PERMITIDOS_PADRAO = ("cli.py", "workers/*", "routes_operador*")
TIPOS_FLOAT_SQLA = ("Float", "REAL", "DOUBLE_PRECISION", "FLOAT", "Double")


def _tokens(nome):
    separado = re.sub("([a-z0-9])([A-Z])", lambda m: m.group(1) + "_" + m.group(2), nome)
    return [t for t in re.split("[^a-z0-9]+", separado.lower()) if t]


def _financeiro(nome):
    partes = _tokens(nome)
    achou = any(p in FINANCEIROS or (p.endswith("s") and p[:-1] in FINANCEIROS) for p in partes)
    return achou and not any(p in NAO_FINANCEIROS for p in partes)


def _nome_sensivel(nome):
    partes = _tokens(nome)
    if not partes or partes[-1] in OPACOS:
        return False
    baixo = nome.lower()
    if "api_key" in baixo or "apikey" in baixo:
        return True
    return any(p in SENSIVEIS for p in partes)


def _nome_func(no):
    if isinstance(no, ast.Name):
        return no.id
    if isinstance(no, ast.Attribute):
        return no.attr
    return ""


def _linha(texto, posicao):
    return texto.count(QUEBRA, 0, posicao) + 1


def _sem_comentarios_sql(texto):
    saida = []
    i = 0
    n = len(texto)
    while i < n:
        par = texto[i : i + 2]
        if par == "--":
            while i < n and texto[i] != QUEBRA:
                saida.append(" ")
                i += 1
        elif par == "/*":
            j = texto.find("*/", i + 2)
            fim = n if j < 0 else j + 2
            saida.append("".join(QUEBRA if c == QUEBRA else " " for c in texto[i:fim]))
            i = fim
        elif texto[i] == APOS:
            j = i + 1
            while j < n:
                if texto[j] == APOS:
                    if texto[j + 1 : j + 2] == APOS:
                        j += 2
                        continue
                    break
                j += 1
            saida.append(texto[i : j + 1])
            i = j + 1
        else:
            saida.append(texto[i])
            i += 1
    return "".join(saida)


def _sql(texto):
    """BYP-01 e BYP-02 num texto SQL. Devolve (linha, code, severity, symbol)."""
    limpo = _sem_comentarios_sql(texto)
    saida = []
    inicio = 0
    for pedaco in limpo.split(";"):
        if _RX_POLICY.search(pedaco):
            achado = _RX_USING_TRUE.search(pedaco)
            if achado:
                linha = _linha(limpo, inicio + achado.start())
                saida.append((linha, "BYP-01", "critical", "policy_using_true"))
        for rx in (_RX_COLUNA, _RX_ALTER_TIPO):
            for achado in rx.finditer(pedaco):
                if _financeiro(achado.group(1)):
                    linha = _linha(limpo, inicio + achado.start())
                    saida.append((linha, "BYP-02", "high", "sql_float_column_financial"))
        inicio += len(pedaco) + 1
    return saida


def _texto_sql(no):
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return no.value
    if isinstance(no, ast.JoinedStr):
        return " ".join(
            p.value for p in no.values if isinstance(p, ast.Constant) and isinstance(p.value, str)
        )
    if isinstance(no, ast.BinOp) and isinstance(no.op, ast.Add):
        return _texto_sql(no.left) + _texto_sql(no.right)
    if isinstance(no, ast.Call) and _nome_func(no.func) == "text" and no.args:
        return _texto_sql(no.args[0])
    return ""


def _tem_variavel_modulo(arvore, nome):
    for no in arvore.body:
        if isinstance(no, ast.Assign):
            alvos = no.targets
        elif isinstance(no, ast.AnnAssign):
            alvos = [no.target]
        else:
            continue
        for alvo in alvos:
            if isinstance(alvo, ast.Name) and alvo.id == nome:
                return True
    return False


def _importa_alembic(arvore):
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            if any(a.name == "alembic" or a.name.startswith("alembic.") for a in no.names):
                return True
        elif isinstance(no, ast.ImportFrom) and (no.module or "").startswith("alembic"):
            return True
    return False


def _modulo_de_migracao_alembic(arvore):
    """Migracao Alembic: par de topo upgrade()+downgrade() e revisao/op.

    Exige as duas funcoes no nivel do modulo e pelo menos uma ancora de
    Alembic (`revision` ou `op` como variavel de modulo, ou import de
    `alembic`). Sem isso, um par upgrade/downgrade generico nao compra a
    excecao — a trava e estreita de proposito.
    """
    nomes = set()
    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            nomes.add(no.name)
    if not {"upgrade", "downgrade"} <= nomes:
        return False
    return (
        _tem_variavel_modulo(arvore, "revision")
        or _tem_variavel_modulo(arvore, "op")
        or _importa_alembic(arvore)
    )


def _escopo_downgrade_alembic(arvore, migracao):
    """Nos estritamente dentro de `def downgrade(...)` de uma migracao.

    Funcao auxiliar chamada de dentro de downgrade() fica FORA do conjunto:
    o `USING (true)` dela nao ganha excecao, porque a excecao cobre so o
    corpo que o rollback executa literalmente.
    """
    if not migracao:
        return set()
    escopo = set()
    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) and no.name == "downgrade":
            for sub in ast.walk(no):
                escopo.add(id(sub))
    return escopo


def _op_execute(arvore):
    migracao = _modulo_de_migracao_alembic(arvore)
    downgrade = _escopo_downgrade_alembic(arvore, migracao)
    for no in ast.walk(arvore):
        if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute)):
            continue
        if no.func.attr == "execute" and _nome_func(no.func.value) == "op" and no.args:
            rollback = id(no) in downgrade
            for linha, codigo, sev, simbolo in _sql(_texto_sql(no.args[0])):
                if rollback and codigo == "BYP-01":
                    continue
                yield (no.lineno + linha - 1, codigo, sev, simbolo)


def _alvo_financeiro(alvo):
    if isinstance(alvo, ast.Name):
        return _financeiro(alvo.id)
    if isinstance(alvo, ast.Attribute):
        return _financeiro(alvo.attr)
    if isinstance(alvo, (ast.Tuple, ast.List)):
        return any(_alvo_financeiro(x) for x in alvo.elts)
    if isinstance(alvo, ast.Subscript) and isinstance(alvo.slice, ast.Constant):
        return isinstance(alvo.slice.value, str) and _financeiro(alvo.slice.value)
    return False


def _float_em(no):
    if isinstance(no, ast.Constant):
        return isinstance(no.value, float)
    if isinstance(no, ast.Call):
        nome = _nome_func(no.func)
        if nome == "float":
            return True
        if nome in ("Decimal", "int"):
            return False
    return any(_float_em(filho) for filho in ast.iter_child_nodes(no))


def _anotacao_float(no):
    for sub in ast.walk(no):
        if isinstance(sub, ast.Name) and sub.id == "float":
            return True
        if isinstance(sub, ast.Constant) and sub.value == "float":
            return True
    return False


def _tipo_float_sqla(no):
    for sub in ast.walk(no):
        if _nome_func(sub) in TIPOS_FLOAT_SQLA:
            return True
    return False


def _byp02_python(arvore):
    for no in ast.walk(arvore):
        if isinstance(no, (ast.Assign, ast.AugAssign)):
            alvos = no.targets if isinstance(no, ast.Assign) else [no.target]
            if any(_alvo_financeiro(a) for a in alvos) and _float_em(no.value):
                yield (no.lineno, "BYP-02", "high", "float_value_financial")
        elif isinstance(no, ast.AnnAssign):
            if _alvo_financeiro(no.target):
                if _anotacao_float(no.annotation):
                    yield (no.lineno, "BYP-02", "high", "float_annotation_financial")
                elif no.value is not None and _float_em(no.value):
                    yield (no.lineno, "BYP-02", "high", "float_value_financial")
        elif isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            todos = no.args.posonlyargs + no.args.args + no.args.kwonlyargs
            for arg in todos:
                if arg.annotation is not None and _financeiro(arg.arg):
                    if _anotacao_float(arg.annotation):
                        yield (arg.lineno, "BYP-02", "high", "float_annotation_financial")
        elif isinstance(no, ast.Call):
            for kw in no.keywords:
                if kw.arg and _financeiro(kw.arg) and _float_em(kw.value):
                    yield (kw.value.lineno, "BYP-02", "high", "float_value_financial")
            if _nome_func(no.func) == "Column" and no.args:
                primeiro = no.args[0]
                if isinstance(primeiro, ast.Constant) and isinstance(primeiro.value, str):
                    if _financeiro(primeiro.value) and any(
                        _tipo_float_sqla(a) for a in no.args[1:]
                    ):
                        yield (no.lineno, "BYP-02", "high", "float_column_financial")
        elif isinstance(no, ast.Dict):
            for chave, valor in zip(no.keys, no.values):
                if isinstance(chave, ast.Constant) and isinstance(chave.value, str):
                    if _financeiro(chave.value) and _float_em(valor):
                        yield (valor.lineno, "BYP-02", "high", "float_value_financial")


def _casa(rel, padrao):
    return fnmatch.fnmatch(rel, padrao) or fnmatch.fnmatch(rel, "*/" + padrao)


def _byp03(arvore, rel, publicos, permitidos):
    if not any(_casa(rel, p) for p in publicos):
        return
    if any(_casa(rel, p) for p in permitidos):
        return
    for no in ast.walk(arvore):
        nome = None
        if isinstance(no, ast.Name) and no.id in NOMES_OPS:
            nome = no.id
        elif isinstance(no, ast.Attribute) and no.attr in NOMES_OPS:
            nome = no.attr
        elif isinstance(no, ast.Constant) and isinstance(no.value, str) and no.value in NOMES_OPS:
            nome = no.value
        elif isinstance(no, ast.ImportFrom):
            for alias in no.names:
                if alias.name in NOMES_OPS:
                    yield (no.lineno, "BYP-03", "critical", "ops_reference_" + alias.name)
        if nome is not None:
            yield (no.lineno, "BYP-03", "critical", "ops_reference_" + nome)


def _byp04(arvore):
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        if _nome_func(no.func) not in ("ArgumentParser", "add_parser"):
            continue
        if any(kw.arg is None for kw in no.keywords):
            continue
        valor = {kw.arg: kw.value for kw in no.keywords}.get("allow_abbrev")
        if valor is None:
            yield (no.lineno, "BYP-04", "medium", "argparse_allow_abbrev_missing")
        elif isinstance(valor, ast.Constant) and valor.value is False:
            continue
        elif isinstance(valor, ast.Constant) and valor.value is True:
            yield (no.lineno, "BYP-04", "medium", "argparse_allow_abbrev_true")
        else:
            yield (no.lineno, "BYP-04", "medium", "argparse_allow_abbrev_not_literal_false")


def _funcao_segura(no):
    nome = _nome_func(no.func).lower()
    return nome == "len" or nome.startswith(PREFIXOS_SEGUROS)


def _sensivel_em(no):
    if isinstance(no, ast.Call) and _funcao_segura(no):
        return False
    if isinstance(no, ast.Name) and _nome_sensivel(no.id):
        return True
    if isinstance(no, ast.Attribute) and _nome_sensivel(no.attr):
        return True
    if isinstance(no, ast.Subscript) and isinstance(no.slice, ast.Constant):
        if isinstance(no.slice.value, str) and _nome_sensivel(no.slice.value):
            return True
    if isinstance(no, ast.Dict):
        for chave, valor in zip(no.keys, no.values):
            if isinstance(chave, ast.Constant) and isinstance(chave.value, str):
                seguro = isinstance(valor, ast.Call) and _funcao_segura(valor)
                if _nome_sensivel(chave.value) and not seguro:
                    return True
    return any(_sensivel_em(filho) for filho in ast.iter_child_nodes(no))


def _interpola(no):
    if isinstance(no, ast.JoinedStr):
        return True
    if isinstance(no, ast.BinOp) and isinstance(no.op, ast.Mod):
        return True
    return isinstance(no, ast.Call) and _nome_func(no.func) == "format"


def _chamada_de_log(no):
    if _nome_func(no.func) == "print" and isinstance(no.func, ast.Name):
        return True
    if not (isinstance(no.func, ast.Attribute) and no.func.attr in NIVEIS_LOG):
        return False
    receptor = _nome_func(no.func.value).lower()
    return receptor in RECEPTORES_LOG or receptor.endswith("logger")


def _byp05(arvore):
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call) or not _chamada_de_log(no):
            continue
        valores = list(no.args) + [kw.value for kw in no.keywords]
        for valor in valores:
            if _sensivel_em(valor):
                simbolo = (
                    "log_interpolates_sensitive" if _interpola(valor) else "log_argument_sensitive"
                )
                yield (no.lineno, "BYP-05", "high", simbolo)
                break


def _ignores(texto):
    validos = {}
    invalidos = []
    for i, linha in enumerate(texto.splitlines(), 1):
        achado = _RX_IGNORE.search(linha)
        if not achado:
            continue
        motivo = _RX_REASON.match(achado.group(2))
        if motivo and motivo.group(1).strip():
            validos.setdefault(i, set()).add(achado.group(1))
        else:
            invalidos.append((i, achado.group(1)))
    return validos, invalidos


def _aceito(aceites, codigo, rel):
    for ref, caminho, estado in aceites:
        if ref == codigo and estado == "vigente" and (not caminho or caminho == rel):
            return True
    return False


def varrer(repo, publicos=PUBLICOS_PADRAO, permitidos=PERMITIDOS_PADRAO, aceites=()):
    """Devolve (achados ordenados, resumo). `aceites`: [(ref, caminho, estado)]."""
    repo = Path(repo)
    achados = set()
    analisados = 0
    ilegiveis = 0
    for arq in scan.arquivos(repo, {".py", ".sql"}):
        rel = arq.relative_to(repo).as_posix()
        if "tests" in rel.split("/")[:-1]:
            continue
        texto = arq.read_text(encoding="utf-8", errors="replace")
        bruto = []
        if arq.suffix == ".sql":
            bruto.extend(_sql(texto))
        else:
            try:
                arvore = ast.parse(texto)
            except (SyntaxError, ValueError):
                ilegiveis += 1
                continue
            bruto.extend(_op_execute(arvore))
            bruto.extend(_byp02_python(arvore))
            bruto.extend(_byp03(arvore, rel, publicos, permitidos))
            bruto.extend(_byp04(arvore))
            bruto.extend(_byp05(arvore))
        analisados += 1
        validos, invalidos = _ignores(texto)
        for linha, codigo, severidade, simbolo in bruto:
            if codigo in validos.get(linha, ()) or codigo in validos.get(linha - 1, ()):
                continue
            if _aceito(aceites, codigo, rel):
                continue
            achados.add(AchadoExt(rel, linha, codigo, severidade, simbolo))
        for linha, codigo in invalidos:
            achados.add(AchadoExt(rel, linha, codigo, "high", "suppression_without_reason"))
    ordenados = sorted(achados, key=lambda a: (a.path, a.line, a.code, a.symbol))
    return ordenados, {"arquivos_analisados": analisados, "arquivos_ilegiveis": ilegiveis}
