"""BTV-01..03: contrato btv.host.manifest.v1 (JSON puro + stdlib + YAML de CI).

  BTV-01 (high)   estrutura, path traversal, existencia fisica e consistencia
                  entre pilares adotados e caminhos de contrato.
  BTV-02 (high)   pinagem: main, branch solta ou .dev nunca em ativo.
  BTV-03 (medium) job de regua/auditoria com skip silencioso quando falta
                  secret (falso verde de 0s).

Auto-ativado somente quando btv.manifest.json existe no alvo. Nenhum valor do
alvo e ecoado: so arquivo:linha, codigo e simbolo fixo.
"""

import re
from pathlib import Path

import yaml

from pse.ext_base import AchadoExt, JsonInvalido, carregar_json_estrito

ARQUIVO = "btv.manifest.json"
SCHEMA = "btv.host.manifest.v1"
PILARES = (
    "btv-data",
    "btv-rls-kit",
    "btv-retention",
    "btv-redact",
    "btv-guard",
    "btv-qr",
    "btv-sync",
    "btv-hitl",
    "btv-meter",
    "btv-ledger",
)
MODOS = ("data_and_rls", "boundary_and_redaction", "ux_and_delivery")
PILAR_DO_CAMINHO = {
    "data_catalog": "btv-data",
    "rls_manifest": "btv-rls-kit",
    "retention_policy": "btv-retention",
    "redact_policy": "btv-redact",
    "meter_policy": "btv-meter",
}
CHAVES_PATHS = tuple(sorted(PILAR_DO_CAMINHO)) + ("triage_file",)
CHAVES_RAIZ = (
    "schema_version",
    "host_id",
    "suite_version",
    "adopted_pillars",
    "paths",
    "reading_modes",
    "metadata",
)
OBRIGATORIAS = CHAVES_RAIZ[:-1]

BARRA = chr(92)
ASPA = chr(34)
APOSTROFO = chr(39)

_RX_HOST = re.compile("[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}")
_RX_SEMVER = re.compile("[0-9]+[.][0-9]+[.][0-9]+")
_RX_CAMINHO = re.compile("[A-Za-z0-9][A-Za-z0-9._/-]{0,199}")
_RX_META = re.compile("[a-z][a-z0-9_]{0,63}")
_RX_PIN = re.compile("v?[0-9]+[.][0-9]+[.][0-9]+")
_RX_SHA = re.compile("[0-9a-f]{40}")
REFS_SOLTAS = ("main", "master", "develop", "dev", "head", "latest", "trunk", "nightly")
SUFIXOS_PIN = ("_ref", "_pin", "_version", "_rev", "_tag", "_branch")
_RX_BTV_DEP = re.compile("btv[-_]", re.I)
_RX_REF_SOLTA = re.compile(
    "(@(main|master|develop)(?![A-Za-z0-9._-]))|([.]dev[0-9]*)|(branch[ ]*=)", re.I
)

_RX_AUDITORIA = re.compile("(btv|pse|audit|regua|compliance|guard|ruler)", re.I)
_RX_SEGREDO = re.compile("secrets[.][A-Za-z0-9_]+")
_RX_ENV_SEGREDO = re.compile("(env|vars)[.][A-Za-z0-9_]*(TOKEN|SECRET|KEY|PAT)[A-Za-z0-9_]*", re.I)
_RX_IGUAL_VAZIO = re.compile("==[ ]*" + APOSTROFO * 2)
_RX_TESTE_VAZIO = re.compile("(-z|-n)[ ]+.?[$][{]?[A-Za-z0-9_]*(TOKEN|SECRET|KEY|PAT)", re.I)


def _linha(texto, chave):
    alvo = ASPA + str(chave) + ASPA
    for i, linha in enumerate(texto.splitlines(), 1):
        if alvo in linha:
            return i
    return 1


def classificar_caminho(valor):
    """None se o caminho relativo e seguro; senao o simbolo do defeito."""
    if not isinstance(valor, str) or not valor:
        return "path_format_invalid"
    if ".." in valor or valor.startswith("/") or BARRA in valor:
        return "path_traversal"
    if len(valor) > 1 and valor[1] == ":":
        return "path_traversal"
    if not _RX_CAMINHO.fullmatch(valor):
        return "path_format_invalid"
    return None


def _estrutura(dados, texto, saida):
    def add(chave, simbolo):
        saida.append(AchadoExt(ARQUIVO, _linha(texto, chave), "BTV-01", "high", simbolo))

    if not isinstance(dados, dict):
        saida.append(AchadoExt(ARQUIVO, 1, "BTV-01", "high", "root_not_object"))
        return
    for chave in sorted(dados, key=str):
        if chave not in CHAVES_RAIZ:
            add(chave, "unknown_root_key")
    for chave in OBRIGATORIAS:
        if chave not in dados:
            saida.append(AchadoExt(ARQUIVO, 1, "BTV-01", "high", "missing_key_" + chave))
    if "schema_version" in dados and dados["schema_version"] != SCHEMA:
        add("schema_version", "schema_version_mismatch")
    host = dados.get("host_id")
    if "host_id" in dados and not (isinstance(host, str) and _RX_HOST.fullmatch(host)):
        add("host_id", "host_id_invalid")
    suite = dados.get("suite_version")
    if "suite_version" in dados and not (isinstance(suite, str) and _RX_SEMVER.fullmatch(suite)):
        add("suite_version", "suite_version_invalid")
    pilares = dados.get("adopted_pillars")
    if "adopted_pillars" in dados:
        ok = isinstance(pilares, list) and len(pilares) <= len(PILARES)
        ok = ok and all(isinstance(p, str) and p in PILARES for p in pilares)
        ok = ok and len(set(pilares)) == len(pilares)
        if not ok:
            add("adopted_pillars", "adopted_pillars_invalid")
    modos = dados.get("reading_modes")
    if "reading_modes" in dados:
        ok = isinstance(modos, list) and len(modos) <= len(MODOS)
        ok = ok and all(isinstance(m, str) and m in MODOS for m in modos)
        ok = ok and len(set(modos)) == len(modos)
        if not ok:
            add("reading_modes", "reading_modes_invalid")
    caminhos = dados.get("paths")
    if "paths" in dados:
        if not isinstance(caminhos, dict) or len(caminhos) > 6:
            add("paths", "paths_invalid")
        else:
            for chave in sorted(caminhos, key=str):
                if chave not in CHAVES_PATHS:
                    add(chave, "unknown_paths_key")
    meta = dados.get("metadata")
    if "metadata" in dados:
        if not isinstance(meta, dict) or len(meta) > 31:
            add("metadata", "metadata_invalid")
        else:
            for chave in sorted(meta, key=str):
                valor = meta[chave]
                chave_ok = isinstance(chave, str) and _RX_META.fullmatch(chave)
                if not chave_ok or chave == "subsystem":
                    add("metadata", "metadata_key_invalid")
                elif isinstance(valor, str):
                    if len(valor) > 256:
                        add(chave, "metadata_value_invalid")
                elif not isinstance(valor, int):
                    add(chave, "metadata_value_invalid")


def _caminhos(dados, repo, texto, saida):
    caminhos = dados.get("paths")
    if not isinstance(caminhos, dict):
        return
    base = repo.resolve()
    for chave in sorted(caminhos, key=str):
        if chave not in CHAVES_PATHS:
            continue
        valor = caminhos[chave]
        linha = _linha(texto, chave)
        defeito = classificar_caminho(valor)
        if defeito:
            saida.append(AchadoExt(ARQUIVO, linha, "BTV-01", "high", defeito))
            continue
        alvo = (repo / valor).resolve()
        if alvo != base and base not in alvo.parents:
            saida.append(AchadoExt(ARQUIVO, linha, "BTV-01", "high", "path_outside_repo"))
        elif not alvo.exists():
            saida.append(AchadoExt(ARQUIVO, linha, "BTV-01", "high", "path_missing"))


def _consistencia(dados, texto, saida):
    pilares = dados.get("adopted_pillars")
    caminhos = dados.get("paths")
    if not isinstance(pilares, list) or not isinstance(caminhos, dict):
        return
    for chave in sorted(PILAR_DO_CAMINHO):
        adotado = PILAR_DO_CAMINHO[chave] in pilares
        declarado = chave in caminhos
        if adotado and not declarado:
            saida.append(
                AchadoExt(
                    ARQUIVO,
                    _linha(texto, "adopted_pillars"),
                    "BTV-01",
                    "high",
                    "pillar_without_contract_path",
                )
            )
        elif declarado and not adotado:
            saida.append(
                AchadoExt(
                    ARQUIVO,
                    _linha(texto, chave),
                    "BTV-01",
                    "high",
                    "path_without_adopted_pillar",
                )
            )


def _pin_ruim(valor):
    texto = valor.strip().lower()
    if texto in REFS_SOLTAS or ".dev" in texto:
        return True
    return not (_RX_PIN.fullmatch(texto) or _RX_SHA.fullmatch(texto))


def _pins(dados, texto, saida):
    suite = dados.get("suite_version")
    if isinstance(suite, str) and (suite.strip().lower() in REFS_SOLTAS or ".dev" in suite.lower()):
        saida.append(
            AchadoExt(
                ARQUIVO, _linha(texto, "suite_version"), "BTV-02", "high", "suite_version_unpinned"
            )
        )
    meta = dados.get("metadata")
    if not isinstance(meta, dict):
        return
    for chave in sorted(meta, key=str):
        valor = meta[chave]
        if isinstance(chave, str) and chave.endswith(SUFIXOS_PIN) and isinstance(valor, str):
            if _pin_ruim(valor):
                saida.append(
                    AchadoExt(
                        ARQUIVO, _linha(texto, chave), "BTV-02", "high", "pillar_ref_unpinned"
                    )
                )


def _dependencias(repo, saida):
    arquivos = sorted(repo.glob("requirements*.txt")) + [repo / "pyproject.toml"]
    for arq in arquivos:
        if not arq.is_file():
            continue
        rel = arq.relative_to(repo).as_posix()
        texto = arq.read_text(encoding="utf-8", errors="replace")
        for i, linha in enumerate(texto.splitlines(), 1):
            if linha.lstrip().startswith("#"):
                continue
            if _RX_BTV_DEP.search(linha) and _RX_REF_SOLTA.search(linha):
                saida.append(AchadoExt(rel, i, "BTV-02", "high", "dependency_ref_unpinned"))


def _valor(mapa, chave):
    if not isinstance(mapa, yaml.MappingNode):
        return None
    for k, v in mapa.value:
        if isinstance(k, yaml.ScalarNode) and k.value == chave:
            return v
    return None


def _skip_por_segredo(expr):
    if not (_RX_SEGREDO.search(expr) or _RX_ENV_SEGREDO.search(expr)):
        return False
    return not _RX_IGUAL_VAZIO.search(expr)


def _job(rel, no_job):
    saida = []
    cond = _valor(no_job, "if")
    if isinstance(cond, yaml.ScalarNode) and _skip_por_segredo(cond.value):
        saida.append(
            AchadoExt(
                rel, cond.start_mark.line + 1, "BTV-03", "medium", "job_skipped_when_secret_missing"
            )
        )
    passos = _valor(no_job, "steps")
    if not isinstance(passos, yaml.SequenceNode):
        return saida
    for passo in passos.value:
        cond = _valor(passo, "if")
        if isinstance(cond, yaml.ScalarNode) and _skip_por_segredo(cond.value):
            saida.append(
                AchadoExt(
                    rel,
                    cond.start_mark.line + 1,
                    "BTV-03",
                    "medium",
                    "step_skipped_when_secret_missing",
                )
            )
        run = _valor(passo, "run")
        if isinstance(run, yaml.ScalarNode):
            if _RX_TESTE_VAZIO.search(run.value) and "exit 0" in run.value:
                saida.append(
                    AchadoExt(
                        rel,
                        run.start_mark.line + 1,
                        "BTV-03",
                        "medium",
                        "run_exit_zero_when_secret_missing",
                    )
                )
    return saida


def _workflows(repo):
    saida = []
    pasta = repo / ".github" / "workflows"
    if not pasta.is_dir():
        return saida
    arquivos = sorted(list(pasta.glob("*.yml")) + list(pasta.glob("*.yaml")))
    for arq in arquivos:
        rel = arq.relative_to(repo).as_posix()
        texto = arq.read_text(encoding="utf-8", errors="replace")
        try:
            raiz = yaml.compose(texto, Loader=yaml.SafeLoader)
        except yaml.YAMLError:
            saida.append(AchadoExt(rel, 1, "BTV-03", "medium", "workflow_unreadable"))
            continue
        jobs = _valor(raiz, "jobs")
        if not isinstance(jobs, yaml.MappingNode):
            continue
        for chave, no_job in jobs.value:
            if not isinstance(no_job, yaml.MappingNode):
                continue
            corpo = texto[chave.start_mark.index : no_job.end_mark.index]
            if _RX_AUDITORIA.search(corpo):
                saida.extend(_job(rel, no_job))
    return saida


def caminho_declarado(dados, chave):
    """Caminho relativo seguro declarado em paths.<chave>, ou None."""
    if not isinstance(dados, dict) or not isinstance(dados.get("paths"), dict):
        return None
    valor = dados["paths"].get(chave)
    if classificar_caminho(valor) is None:
        return valor
    return None


def analisar(repo):
    """Devolve (achados, dados). So deve ser chamado com btv.manifest.json presente."""
    repo = Path(repo)
    saida = []
    dados = None
    texto = (repo / ARQUIVO).read_text(encoding="utf-8", errors="replace")
    try:
        dados = carregar_json_estrito(texto)
    except JsonInvalido:
        saida.append(AchadoExt(ARQUIVO, 1, "BTV-01", "high", "manifest_json_invalid"))
    else:
        _estrutura(dados, texto, saida)
        if isinstance(dados, dict):
            _caminhos(dados, repo, texto, saida)
            _consistencia(dados, texto, saida)
            _pins(dados, texto, saida)
        _dependencias(repo, saida)
    saida.extend(_workflows(repo))
    return saida, dados
