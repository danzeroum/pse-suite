"""Ponte btv.data.catalog.v1 -> controles da regua (P-04, P-05, S-22, S-04) e BTV-04.

Leitor JSON puro + stdlib: nenhum import de pilar btv-*. Float literal e
rejeitado no parse. A traducao e em memoria e vai para
relatorios.extensoes_v040; os checks legados nao sao alterados.

  P-04   datasets[] presente, colunas classificadas (sensitivity do enum)
  P-05   coluna pii/sensitive_pii exige retention_ref preenchido
  S-22   pii/sensitive_pii exige purpose, legal_basis, justificativa e,
         se sensitive_pii, salvaguarda
  S-04   external_flows com dado pessoal e dpa_status diferente de signed,
         cruzado com triagem.yaml (aceite vigente silencia; vencido reativa)
  BTV-04 catalog.yaml legado e btv.data.catalog.v1 coexistindo

Never-Echo: so arquivo:linha, codigo, severidade e simbolo fixo.
"""

import re
from pathlib import Path

import yaml

from pse.engine import yamlloc
from pse.ext_base import AchadoExt, DataInvalida, JsonInvalido, carregar_json_estrito, parse_data

SCHEMA = "btv.data.catalog.v1"
PADRAO = "docs/btv/data-catalog.json"
LEGADO = ("tests/qa/catalog.yaml", "catalog.yaml")
MANIFESTO_TERCEIROS = ".privacy/third-party-manifest.yml"
SENSIBILIDADES = ("public", "internal", "restricted", "pii", "sensitive_pii", "secret")
PESSOAIS = ("pii", "sensitive_pii")
BASES = (
    "consent",
    "legal_obligation",
    "contract_execution",
    "legitimate_interest",
    "credit_protection",
    "health_protection",
    "public_policy",
)
SALVAGUARDAS = (
    "encryption_at_rest",
    "segregated_access",
    "strict_minimization",
    "pseudonymization",
    "access_logging",
)
_RX_REF = re.compile("[a-z][a-z0-9_.:/-]{0,95}")
ASPA = chr(34)
QUEBRA = chr(10)


def _linhas(texto, chave):
    rx = re.compile(ASPA + chave + ASPA + "[ ]*:")
    return [texto.count(QUEBRA, 0, m.start()) + 1 for m in rx.finditer(texto)]


def _primeira(texto, chave):
    achadas = _linhas(texto, chave)
    return achadas[0] if achadas else 1


def _texto_ok(valor, minimo, maximo):
    return isinstance(valor, str) and minimo <= len(valor.strip()) and len(valor) <= maximo


def _coluna(col, tabela, linha, rel, saida, mapa):
    def add(codigo, simbolo):
        saida.append(AchadoExt(rel, linha, codigo, "high", simbolo))

    sens = col.get("sensitivity")
    if not (isinstance(sens, str) and sens in SENSIBILIDADES):
        add("P-04", "column_unclassified")
        return
    nome = col.get("name")
    if isinstance(tabela, str) and isinstance(nome, str):
        mapa[(tabela, nome)] = sens
    if sens not in PESSOAIS:
        return
    ref = col.get("retention_ref")
    if not (isinstance(ref, str) and _RX_REF.fullmatch(ref)):
        add("P-05", "retention_ref_missing")
    if not _texto_ok(col.get("purpose"), 3, 200):
        add("S-22", "purpose_missing")
    base = col.get("legal_basis")
    if not (isinstance(base, str) and base in BASES):
        add("S-22", "legal_basis_missing")
    minimo = 30 if sens == "sensitive_pii" else 10
    if not _texto_ok(col.get("legal_basis_justification"), minimo, 500):
        add("S-22", "legal_basis_justification_insufficient")
    if sens == "sensitive_pii":
        guardas = col.get("safeguard")
        ok = isinstance(guardas, list) and len(guardas) > 0
        ok = ok and all(isinstance(g, str) and g in SALVAGUARDAS for g in guardas)
        ok = ok and len(set(guardas)) == len(guardas)
        if not ok:
            add("S-22", "safeguard_missing")


def _datasets(dados, texto, rel, saida):
    mapa = {}
    datasets = dados.get("datasets")
    if not isinstance(datasets, list) or not datasets:
        saida.append(
            AchadoExt(rel, _primeira(texto, "datasets"), "P-04", "high", "datasets_missing")
        )
        return mapa
    linhas_ds = _linhas(texto, "table")
    linhas_col = _linhas(texto, "name")
    k = 0
    for i, ds in enumerate(datasets):
        linha_ds = linhas_ds[i] if i < len(linhas_ds) else 1
        if not isinstance(ds, dict):
            saida.append(AchadoExt(rel, linha_ds, "P-04", "high", "dataset_structure_invalid"))
            continue
        colunas = ds.get("columns")
        isento = ds.get("rls_classification") == "explicitly_exempt"
        if not isinstance(colunas, list) or not colunas:
            if not isento:
                saida.append(AchadoExt(rel, linha_ds, "P-04", "high", "dataset_without_columns"))
            continue
        for col in colunas:
            linha = linhas_col[k] if k < len(linhas_col) else linha_ds
            k += 1
            if not isinstance(col, dict):
                saida.append(AchadoExt(rel, linha, "P-04", "high", "column_structure_invalid"))
                continue
            _coluna(col, ds.get("table"), linha, rel, saida, mapa)
    return mapa


def _fluxos(dados, texto, rel, as_of, aceites, saida):
    fluxos = dados.get("external_flows")
    if not isinstance(fluxos, list):
        return
    linhas = _linhas(texto, "flow_id")
    for i, fluxo in enumerate(fluxos):
        linha = linhas[i] if i < len(linhas) else 1

        def add(severidade, simbolo, linha=linha):
            saida.append(AchadoExt(rel, linha, "S-04", severidade, simbolo))

        if not isinstance(fluxo, dict) or not isinstance(fluxo.get("carries_personal_data"), bool):
            add("high", "flow_structure_invalid")
            continue
        if fluxo["carries_personal_data"] is not True:
            continue
        status = fluxo.get("dpa_status")
        if status == "signed":
            continue
        triagem = aceites.get("S-04")
        if status == "risk_accepted":
            try:
                vence = parse_data(fluxo.get("review_due_at"))
            except DataInvalida:
                add("high", "dpa_review_date_invalid")
                continue
            if vence < as_of:
                add("critical", "dpa_risk_acceptance_expired")
            elif triagem == "vencido":
                add("critical", "dpa_risk_acceptance_revoked_by_triage")
            continue
        if triagem == "vigente":
            continue
        if triagem == "vencido":
            add("critical", "dpa_not_signed_acceptance_expired")
        else:
            add("high", "dpa_not_signed")


def _yaml(caminho):
    try:
        dado = yaml.safe_load(Path(caminho).read_text(encoding="utf-8", errors="replace"))
    except yaml.YAMLError:
        return None
    return dado if isinstance(dado, dict) else None


def _linha_yaml(caminho, *chave):
    return yamlloc.localizar_em(caminho, list(chave)) or 1


def _conflito_legado(repo, rel, dados, colunas):
    legados = [p for p in LEGADO if (repo / p).is_file()]
    if not legados:
        return []
    saida = [AchadoExt(rel, 1, "BTV-04", "warning", "dual_catalog_consolidate")]
    for relativo in legados:
        legado = _yaml(repo / relativo)
        tabelas = legado.get("tables") if legado else None
        if not isinstance(tabelas, dict):
            continue
        for tabela in sorted(tabelas, key=str):
            campos = (
                (tabelas[tabela] or {}).get("fields") if isinstance(tabelas[tabela], dict) else None
            )
            if not isinstance(campos, dict):
                continue
            for campo in sorted(campos, key=str):
                sens = colunas.get((tabela, campo))
                props = campos[campo] if isinstance(campos[campo], dict) else {}
                if sens is None:
                    continue
                legado_sensivel = props.get("class") == "sensitive"
                if legado_sensivel != (sens == "sensitive_pii"):
                    linha = _linha_yaml(repo / relativo, "tables", tabela, "fields", campo)
                    saida.append(
                        AchadoExt(relativo, linha, "BTV-04", "high", "sensitive_pii_divergence")
                    )
    terceiros = repo / MANIFESTO_TERCEIROS
    manifesto = _yaml(terceiros) if terceiros.is_file() else None
    integracoes = manifesto.get("integrations") if manifesto else None
    fluxos = dados.get("external_flows")
    if isinstance(integracoes, list) and isinstance(fluxos, list):
        assinado = {}
        for item in integracoes:
            if isinstance(item, dict) and isinstance(item.get("name"), str):
                assinado[item["name"].strip().lower()] = item.get("dpa_signed") is True
        for fluxo in fluxos:
            if not isinstance(fluxo, dict) or not isinstance(fluxo.get("partner_ref"), str):
                continue
            nome = fluxo["partner_ref"]
            if nome in assinado and assinado[nome] != (fluxo.get("dpa_status") == "signed"):
                original = [
                    i["name"]
                    for i in integracoes
                    if isinstance(i, dict) and str(i.get("name")).strip().lower() == nome
                ][0]
                linha = yamlloc.localizar_valor_em(terceiros, "name", original) or 1
                saida.append(
                    AchadoExt(MANIFESTO_TERCEIROS, linha, "BTV-04", "high", "dpa_status_divergence")
                )
    return saida


def analisar(repo, caminho, rel, as_of, aceites):
    """Achados da ponte para um btv.data.catalog.v1. `aceites`: ref -> vigente|vencido."""
    repo = Path(repo)
    texto = Path(caminho).read_text(encoding="utf-8", errors="replace")
    try:
        dados = carregar_json_estrito(texto)
    except JsonInvalido:
        return [AchadoExt(rel, 1, "P-04", "high", "catalog_json_invalid")]
    if not isinstance(dados, dict) or dados.get("schema_version") != SCHEMA:
        return [AchadoExt(rel, 1, "P-04", "high", "schema_version_mismatch")]
    saida = []
    colunas = _datasets(dados, texto, rel, saida)
    _fluxos(dados, texto, rel, as_of, aceites, saida)
    saida.extend(_conflito_legado(repo, rel, dados, colunas))
    return saida
