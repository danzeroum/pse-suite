"""TRI-01..03: vencimento de aceite de risco em triagem.yaml.

  TRI-01 (high)     aceite sem data de revisao, malformada ou impossivel; e
                    status de aceite fora do vocabulario canonico
                    (review_status_unknown) — nao passa mudo.
  TRI-02 (critical) data de revisao vencida: o silenciamento e revogado.
  TRI-03 (warning)  vencimento dentro de --warn-days (informativo).

Leitura por nos do YAML (somente escalares crus): nenhuma data e construida
pelo PyYAML, entao 2026-02-30 vira achado em vez de excecao. O relatorio traz
apenas arquivo:linha, codigo e simbolo fixo, jamais o conteudo do item.
"""

import re

import yaml

from pse.ext_base import AchadoExt, DataInvalida, parse_data
from pse.model import EntradaInvalida

ARQUIVO_PADRAO = "triagem.yaml"
STATUS_ACEITE = ("aceite_de_risco", "risk_accepted")
# Um status que MENCIONA aceite/risco/excecao mas nao e o vocabulario canonico
# e um aceite nao monitorado: nao pode passar mudo. Um status operacional
# (aberto, corrigido, pendente) nao e aceite e segue ignorado.
PISTAS_ACEITE = (
    "aceite",
    "aceit",
    "risk_accepted",
    "risk_accept",
    "risco",
    "excecao",
    "exceção",
    "exception",
    "waiver",
    "dispensa",
)
CHAVES_STATUS = ("status", "estado")
CHAVES_DATA = ("revisar_ate", "review_due_at")
CHAVES_LISTA = ("itens", "items", "triagem", "findings")
CHAVES_REF = ("check_id", "check")
_RX_REF = re.compile("[A-Z]{1,3}-[0-9]{2}")


def _norm(valor):
    if not isinstance(valor, str):
        return ""
    return valor.strip().lower().replace("-", "_")


def _parece_aceite(status):
    return any(pista in status for pista in PISTAS_ACEITE)


def _itens(texto, rel):
    try:
        no = yaml.compose(texto, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        raise EntradaInvalida("triagem ilegivel: " + rel) from None
    if isinstance(no, yaml.MappingNode):
        lista = None
        for chave, valor in no.value:
            if (
                isinstance(chave, yaml.ScalarNode)
                and chave.value in CHAVES_LISTA
                and isinstance(valor, yaml.SequenceNode)
            ):
                lista = valor
                break
        no = lista
    if not isinstance(no, yaml.SequenceNode):
        return []
    saida = []
    for item in no.value:
        if not isinstance(item, yaml.MappingNode):
            continue
        campos = {}
        for chave, valor in item.value:
            if isinstance(chave, yaml.ScalarNode) and isinstance(valor, yaml.ScalarNode):
                campos[chave.value] = valor.value
        saida.append((item.start_mark.line + 1, campos))
    return saida


def avaliar(texto, rel, as_of, warn_days):
    """Devolve (achados, revogados). Revogado = aceite vencido (TRI-02).

    `revogados` e uma lista de {'ref', 'line'}; `ref` so e preenchido quando o
    item cita um ID de check no formato P-04, nunca texto livre.
    """
    achados = []
    revogados = []
    for linha, campos in _itens(texto, rel):
        status = ""
        for chave in CHAVES_STATUS:
            if chave in campos:
                status = _norm(campos[chave])
                break
        if status not in STATUS_ACEITE:
            if status and _parece_aceite(status):
                achados.append(AchadoExt(rel, linha, "TRI-01", "high", "review_status_unknown"))
            continue
        ref = ""
        for chave in CHAVES_REF:
            valor = campos.get(chave, "").strip()
            if _RX_REF.fullmatch(valor):
                ref = valor
                break
        bruto = None
        for chave in CHAVES_DATA:
            if campos.get(chave, "").strip():
                bruto = campos[chave].strip()
                break
        if bruto is None:
            achados.append(AchadoExt(rel, linha, "TRI-01", "high", "review_date_missing"))
            continue
        try:
            vence = parse_data(bruto)
        except DataInvalida:
            achados.append(AchadoExt(rel, linha, "TRI-01", "high", "review_date_invalid"))
            continue
        dias = (vence - as_of).days
        if dias < 0:
            achados.append(AchadoExt(rel, linha, "TRI-02", "critical", "review_date_expired"))
            revogados.append({"ref": ref, "line": linha})
        elif dias <= warn_days:
            achados.append(
                AchadoExt(rel, linha, "TRI-03", "warning", "review_date_within_warn_window")
            )
    return achados, revogados


def estado_aceites(texto, as_of):
    # ref de check -> 'vigente' | 'vencido' (vencido domina), so aceites com data valida
    estado = {}
    for _linha, campos in _itens(texto, ARQUIVO_PADRAO):
        status = ""
        for chave in CHAVES_STATUS:
            if chave in campos:
                status = _norm(campos[chave])
                break
        ref = ""
        for chave in CHAVES_REF:
            valor = campos.get(chave, "").strip()
            if _RX_REF.fullmatch(valor):
                ref = valor
                break
        if status not in STATUS_ACEITE or not ref:
            continue
        for chave in CHAVES_DATA:
            if campos.get(chave, "").strip():
                try:
                    vence = parse_data(campos[chave].strip())
                except DataInvalida:
                    break
                atual = "vencido" if vence < as_of else "vigente"
                if estado.get(ref) != "vencido":
                    estado[ref] = atual
                break
    return estado


def aceites_por_item(texto, as_of):
    # [(ref, caminho, estado)] de aceites com ref de check e data valida
    saida = []
    for _linha, campos in _itens(texto, ARQUIVO_PADRAO):
        status = ""
        for chave in CHAVES_STATUS:
            if chave in campos:
                status = _norm(campos[chave])
                break
        ref = ""
        for chave in CHAVES_REF:
            valor = campos.get(chave, "").strip()
            if _RX_REF.fullmatch(valor):
                ref = valor
                break
        if status not in STATUS_ACEITE or not ref:
            continue
        caminho = (campos.get("path") or campos.get("arquivo") or "").strip().replace(chr(92), "/")
        for chave in CHAVES_DATA:
            if campos.get(chave, "").strip():
                try:
                    vence = parse_data(campos[chave].strip())
                except DataInvalida:
                    break
                saida.append((ref, caminho, "vencido" if vence < as_of else "vigente"))
                break
    return saida
