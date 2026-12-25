"""Exportador laudo-pse-1.0 -> SARIF 2.1.0.

    pse sarif --input laudo.json --output pse.sarif

Para quem desenvolve: os achados aparecem no code scanning (GitHub) e em
qualquer leitor SARIF. Princípios:

  * `ruleId` = ID do check (P-01...). A régua (capability, pilar, domínio,
    base legal) viaja em `rule.properties`; a suíte NÃO cita ISO/NIST.
  * Só achado vira `result`. **Ausência de result não é conformidade**:
    indeterminado, pulado, não habilitado, pack fora de escopo e linguagem
    fora de alcance vão em `invocations[].toolExecutionNotifications` — não
    somem. O estado "AUDITADO PARCIAL" (alcance parcial) idem.
  * Sanitizado: o localizador é arquivo:linha. `snippet` NUNCA é exportado e
    todo texto passa por `pse.sanitize`.
  * Limite de 5.000 results por upload do GitHub: acima disso o export
    mantém os 5.000 mais severos, AVISA (stderr + notificação + propriedade
    `truncated`) — nunca trunca em silêncio.
  * O documento é validado contra o esquema SARIF 2.1.0 vendorizado
    (pse/schemas/vendor); sem rede. Inválido => nada é gravado.

Códigos de saída: 0 ok · 30 entrada inválida · 2 erro de E/S.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import jsonschema

from pse import catalogo
from pse.sanitize import sanitizar

SARIF_SPEC = "2.1.0"
SARIF_SCHEMA_URI = "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json"
INFORMATION_URI = "https://github.com/danzeroum/pse-suite"
LIMITE_GITHUB = 5000
FINGERPRINT_KEY = "pseFinding/v1"

NIVEL = {"CRITICO": "error", "ALTO": "error", "MEDIO": "warning",
         "BAIXO": "note", "INFO": "note"}
_ORDEM = {"CRITICO": 0, "ALTO": 1, "MEDIO": 2, "BAIXO": 3, "INFO": 4}

_SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "vendor" / "sarif-schema-2.1.0.json"


class SarifError(Exception):
    """Entrada inválida ou saída que não valida: nada é gravado."""


def _schema() -> dict:
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def validar(doc: dict) -> None:
    """Valida contra o SARIF 2.1.0 vendorizado (draft-04)."""
    v = jsonschema.Draft4Validator(_schema())
    erros = sorted(v.iter_errors(doc), key=lambda e: list(e.absolute_path))
    if erros:
        e = erros[0]
        raise SarifError(f"SARIF inválido em {'/'.join(map(str, e.absolute_path))}: {e.message}")


def _regra(cid: str) -> dict:
    m = catalogo.meta(cid)
    props = {
        "pilar": m.get("pack"),
        "dominio": catalogo.dominios(cid),
        "base_legal": m.get("base_legal"),
        "capability": m.get("capability"),
    }
    return {
        "id": cid,
        "name": cid,
        "shortDescription": {"text": sanitizar(m.get("titulo") or cid)},
        "properties": props,
    }


def _fingerprint(cid: str, arquivo, titulo, ordinal: int) -> str:
    """Estável entre execuções e entre deslocamentos de linha: NÃO usa a linha.

    O ordinal desempata ocorrências idênticas (mesma regra, arquivo e título).
    """
    base = "|".join([cid, arquivo or "", titulo or "", str(ordinal)])
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:32] + ":1"


def finding_fingerprints(findings: list) -> list:
    """[(índice do finding, fingerprint `pseFinding/v1`)], na ordem de severidade usada pelo SARIF.

    Fonte ÚNICA do identificador de achado: o SARIF (`partialFingerprints`) e o log de eventos (`case_id`)
    chamam esta função; se divergissem, o caso do process mining deixaria de bater com o alerta do PR.
    """
    ordem = sorted(range(len(findings)), key=lambda i: (_ORDEM.get(str(findings[i].get("severidade")).upper(), 9), i))
    ordinais: dict = {}
    out = []
    for i in ordem:
        f = findings[i]
        chave = (f.get("check_id"), f.get("arquivo"), f.get("titulo"))
        ordinais[chave] = ordinais.get(chave, 0) + 1
        out.append((i, _fingerprint(f.get("check_id"), f.get("arquivo"), f.get("titulo"), ordinais[chave])))
    return out


def _notif(nivel: str, regra, texto: str, **props) -> dict:
    n = {"level": nivel, "message": {"text": sanitizar(texto)}}
    if regra:
        n["descriptor"] = {"id": regra}
    if props:
        n["properties"] = props
    return n


def _notificacoes(laudo: dict) -> list:
    """Tudo o que NÃO é achado mas não pode sumir. `estado` preserva a distinção."""
    ns = []
    for it in laudo.get("checks_indeterminados") or []:
        ns.append(_notif("error", it.get("id"),
                         f"INDETERMINADO — não foi possível decidir: {it.get('motivo', '')}",
                         estado="indeterminado"))
    for it in laudo.get("checks_pulados") or []:
        ns.append(_notif("note", it.get("id"),
                         f"PULADO (não aplicável): {it.get('motivo', '')}", estado="pulado"))
    for it in laudo.get("checks_nao_habilitados") or []:
        ns.append(_notif("note", it.get("id"),
                         f"NÃO HABILITADO: {it.get('motivo', '')}", estado="nao_habilitado"))
    for it in laudo.get("packs_fora_de_escopo") or []:
        ns.append(_notif("note", None,
                         f"PACK FORA DE ESCOPO ({it.get('pack')}): {it.get('motivo', '')}",
                         estado="fora_de_escopo", pack=it.get("pack")))
    for it in laudo.get("packs_desabilitados") or []:
        ns.append(_notif("note", None,
                         f"PACK DESABILITADO ({it.get('pack')}): {it.get('motivo', '')}",
                         estado="pack_desabilitado", pack=it.get("pack")))
    al = laudo.get("alcance") or {}
    for it in al.get("alcance_parcial") or []:
        ns.append(_notif("warning", None,
                         f"AUDITADO PARCIAL — linguagem {it.get('linguagem')}: "
                         f"{it.get('arquivos')} arquivo(s) lidos só em alguns vetores",
                         estado="auditado_parcial", linguagem=it.get("linguagem")))
    for it in al.get("fora_de_alcance") or []:
        ns.append(_notif("warning", None,
                         f"FORA DE ALCANCE — linguagem {it.get('linguagem')}: "
                         f"{it.get('arquivos')} arquivo(s) NÃO lidos; 'nenhum achado' ali não significa conformidade",
                         estado="fora_de_alcance", linguagem=it.get("linguagem")))
    return ns


def converter(laudo: dict, limite: int = LIMITE_GITHUB) -> dict:
    """laudo-pse-1.0 (dict) -> documento SARIF 2.1.0 (dict), já validado."""
    if not isinstance(laudo, dict) or laudo.get("schema") != "laudo-pse-1.0":
        raise SarifError("laudo inválido: schema deve ser 'laudo-pse-1.0'")
    art = laudo.get("artifact")
    if not isinstance(art, dict) or not art.get("suite_version"):
        raise SarifError("laudo sem artifact.suite_version — proveniência ausente")
    if not isinstance(laudo.get("findings"), list):
        raise SarifError("laudo sem lista de findings")

    fps = finding_fingerprints(laudo["findings"])
    results = []
    for i, fingerprint in fps:
        f = laudo["findings"][i]
        cid = f.get("check_id")
        if not catalogo.existe(cid):
            raise SarifError(f"finding de check fora do catálogo: {cid!r}")
        sev = str(f.get("severidade", "")).upper()
        if sev not in NIVEL:
            raise SarifError(f"severidade desconhecida em {cid}: {f.get('severidade')!r}")
        arq, linha = f.get("arquivo"), f.get("linha")
        texto = sanitizar(f"{f.get('titulo', '')} — {f.get('descricao', '')}")
        r = {
            "ruleId": cid,
            "level": NIVEL[sev],
            "message": {"text": texto},
            "partialFingerprints": {FINGERPRINT_KEY: fingerprint},
            "properties": {"severidade_pse": sev, "pilar": f.get("pack"),
                           "dominio": f.get("domain")},
        }
        if arq:
            loc = {"artifactLocation": {"uri": str(arq).replace("\\", "/"), "uriBaseId": "%SRCROOT%"}}
            if isinstance(linha, int) and linha >= 1:
                loc["region"] = {"startLine": linha}
            r["locations"] = [{"physicalLocation": loc}]
        if f.get("recomendacao"):
            r["properties"]["recomendacao"] = sanitizar(f["recomendacao"])
        results.append(r)

    total = len(results)
    truncado = total > limite
    omitidos = max(0, total - limite)
    results = results[:limite]

    notificacoes = _notificacoes(laudo)
    if truncado:
        notificacoes.append(_notif(
            "warning", None,
            f"TRUNCADO — {total} achados; o GitHub aceita {limite} results por upload. "
            f"Mantidos os {limite} mais severos; {omitidos} omitidos deste SARIF (todos seguem no laudo).",
            estado="truncado", total=total, omitidos=omitidos))

    run = {
        "tool": {"driver": {
            "name": "pse-suite",
            "version": art.get("suite_version"),
            "semanticVersion": art.get("suite_version"),
            "informationUri": INFORMATION_URI,
            "rules": [_regra(c) for c in sorted(catalogo.CATALOGO)],
        }},
        "results": results,
        "invocations": [{
            "executionSuccessful": True,
            "exitCode": laudo.get("exit_code", 0),
            "toolExecutionNotifications": notificacoes,
        }],
        "properties": {
            "veredito": laudo.get("veredito"),
            "catalog_hash": art.get("catalog_hash"),
            "repo_commit": art.get("repo_commit"),
            "checks_executados": laudo.get("checks_executados", []),
            "aviso": ("Ausência de result NÃO é conformidade: veja "
                      "invocations[].toolExecutionNotifications (indeterminado, pulado, "
                      "fora de alcance, auditado parcial)."),
            "truncated": truncado,
            "total_findings": total,
        },
    }
    doc = {"$schema": SARIF_SCHEMA_URI, "version": SARIF_SPEC, "runs": [run]}
    validar(doc)
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(allow_abbrev=False, prog="pse sarif",
                                 description="laudo-pse-1.0 -> SARIF 2.1.0")
    ap.add_argument("--input", required=True, help="laudo JSON")
    ap.add_argument("--output", required=True, help="arquivo .sarif de saída")
    ap.add_argument("--max-results", type=int, default=LIMITE_GITHUB,
                    help=f"teto de results (default {LIMITE_GITHUB}, limite do GitHub)")
    args = ap.parse_args(argv)
    try:
        laudo = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"ENTRADA INVALIDA: não consegui ler o laudo: {e}", file=sys.stderr)
        return 30
    try:
        doc = converter(laudo, args.max_results)
    except SarifError as e:
        print(f"ENTRADA INVALIDA: {e}", file=sys.stderr)
        return 30
    run = doc["runs"][0]
    if run["properties"]["truncated"]:
        print(f"AVISO: {run['properties']['total_findings']} achados excedem "
              f"{args.max_results}; SARIF truncado (veja notifications).", file=sys.stderr)
    try:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        print(f"erro de E/S: {e}", file=sys.stderr)
        return 2
    print(f"sarif: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
