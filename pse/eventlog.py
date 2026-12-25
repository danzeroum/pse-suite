"""Log de eventos para process mining — `pse eventlog`.

    pse eventlog --input laudo1.json [--input laudo2.json ...] [--triagem triagem.jsonl] --output eventos.jsonl

Um evento por linha (JSON Lines), no esquema `pse/schemas/event-log-1.0.json` (cópia idêntica de
`docs/processos/event-log.schema.json`, guardada por teste). Caso = achado.

  * `case_id` = `partialFingerprints["pseFinding/v1"]` do SARIF (mesma função: `pse.sarif.finding_fingerprints`).
    Não usa a linha: o mesmo achado em dois commits é o MESMO caso.
  * `detectado` vem do laudo (ator `pse-suite`, `timestamp` = o do laudo). Só o PRIMEIRO laudo em que o caso aparece emite
    `detectado`; se um laudo posterior o traz de novo depois de um `resolvido`, emite `reaberto`.
  * As demais atividades vêm do REGISTRO DE TRIAGEM (JSON Lines). Cada linha só aceita campos de uma lista fechada
    (`case_id`, `activity`, `timestamp`, `actor`, `state`, `pre_class`, `exception_expiry`, `commit`): campo extra é
    recusado — não há onde entrar nome, e-mail ou texto livre.
  * `actor` é sempre PAPEL (enum do esquema). Nome de pessoa não valida.
  * Nada do conteúdo do achado (arquivo, linha, snippet, descrição) vai para o log: só check_id, severidade, versão, hash e commit.

Códigos de saída: 0 ok · 30 entrada inválida · 2 erro de E/S.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from importlib import resources
from pathlib import Path

import jsonschema

from pse import catalogo, sarif

CAMPOS_TRIAGEM = {"case_id", "activity", "timestamp", "actor", "state", "pre_class", "exception_expiry", "commit"}
_ORDEM_ATIV = {"detectado": 0, "triado": 1, "escalonado": 2, "corrigido": 3, "excecao-registrada": 4,
               "excecao-vencida": 5, "resolvido": 6, "reaberto": 7}


class EventLogError(Exception):
    """Entrada inválida: nenhum log é produzido."""


def _schema() -> dict:
    return json.loads(resources.files("pse").joinpath("schemas/event-log-1.0.json").read_text(encoding="utf-8"))


def _ts(valor, onde: str) -> datetime:
    try:
        d = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
    except ValueError:
        raise EventLogError(f"{onde}: timestamp inválido {valor!r}")
    if d.tzinfo is None:
        raise EventLogError(f"{onde}: timestamp sem fuso {valor!r}")
    return d


def _commit_curto(c) -> str:
    return str(c)[:40]


def case_ids(laudo: dict) -> list[dict]:
    """[{case_id, check_id, severity}] de um laudo, na ordem do SARIF."""
    out = []
    for i, fp in sarif.finding_fingerprints(laudo.get("findings") or []):
        f = laudo["findings"][i]
        if not catalogo.existe(f.get("check_id")):
            raise EventLogError(f"finding de check fora do catálogo: {f.get('check_id')!r}")
        sev = str(f.get("severidade", "")).upper()
        out.append({"case_id": fp, "check_id": f["check_id"], "severity": sev if sev in sarif.NIVEL else None})
    return out


def load_triagem(linhas: list[str]) -> list[dict]:
    regs = []
    for n, l in enumerate(linhas, 1):
        if not l.strip():
            continue
        try:
            r = json.loads(l)
        except ValueError:
            raise EventLogError(f"triagem linha {n}: JSON inválido")
        extra = set(r) - CAMPOS_TRIAGEM
        if extra:
            raise EventLogError(f"triagem linha {n}: campos não permitidos {sorted(extra)} (só papéis e estados; nada de texto livre ou nome)")
        if r.get("activity") == "detectado":
            raise EventLogError(f"triagem linha {n}: `detectado` vem do laudo, não do registro de triagem")
        regs.append((n, r))
    return regs


def build(laudos: list[dict], triagem: list | None = None, commit_override: str | None = None) -> list[dict]:
    """Eventos (já validados no esquema), ordenados por timestamp."""
    schema = _schema()
    validador = jsonschema.Draft202012Validator(schema)
    eventos: list[dict] = []
    casos: dict[str, dict] = {}      # case_id -> dados do caso (último laudo que o trouxe)
    ordenados = []
    for ld in laudos:
        if not isinstance(ld, dict) or ld.get("schema") != "laudo-pse-1.0":
            raise EventLogError("laudo inválido: schema deve ser 'laudo-pse-1.0'")
        art = ld.get("artifact") or {}
        commit = commit_override or art.get("repo_commit")
        if not commit:
            raise EventLogError("laudo sem artifact.repo_commit (alvo fora de git): informe --commit")
        ordenados.append((_ts(art.get("timestamp_utc"), "laudo"), ld, commit))
    ordenados.sort(key=lambda t: t[0])
    regs = list(triagem or [])
    tri_por_caso: dict[str, list] = {}
    for n, r in regs:
        for k in ("case_id", "activity", "timestamp", "actor"):
            if k not in r:
                raise EventLogError(f"triagem linha {n}: falta `{k}`")
        _ts(r["timestamp"], f"triagem linha {n}")
        tri_por_caso.setdefault(r["case_id"], []).append((n, r))

    def estado_resolvido(cid: str, ate: datetime) -> bool:
        """O último evento de triagem do caso até `ate` é `resolvido`?"""
        ev = sorted([(_ts(r["timestamp"], ""), _ORDEM_ATIV.get(r["activity"], 9), r["activity"]) for _, r in tri_por_caso.get(cid, [])
                     if _ts(r["timestamp"], "") <= ate])
        return bool(ev) and ev[-1][2] == "resolvido"

    for ts, ld, commit in ordenados:
        art = ld["artifact"]
        base = {"commit": _commit_curto(commit), "suite_version": str(art.get("suite_version")), "catalog_hash": str(art.get("catalog_hash"))}
        for c in case_ids(ld):
            cid = c["case_id"]
            novo = cid not in casos
            if novo:
                act = "detectado"
            elif estado_resolvido(cid, ts):
                act = "reaberto"
            else:
                act = None
            casos[cid] = {**base, "check_id": c["check_id"], "severity": c["severity"]}
            if act:
                ev = {"case_id": cid, "activity": act, "timestamp": ts.isoformat().replace("+00:00", "Z"),
                      "actor": "pse-suite", **base, "check_id": c["check_id"]}
                if c["severity"]:
                    ev["severity"] = c["severity"]
                eventos.append(ev)

    for cid, lst in tri_por_caso.items():
        if cid not in casos:
            raise EventLogError(f"triagem referencia um caso desconhecido (nenhum laudo o contém): {cid[:12]}…")
        for n, r in lst:
            caso = casos[cid]
            ev = {"case_id": cid, "activity": r["activity"], "timestamp": r["timestamp"], "actor": r["actor"],
                  "commit": r.get("commit") or caso["commit"], "suite_version": caso["suite_version"],
                  "catalog_hash": caso["catalog_hash"], "check_id": caso["check_id"]}
            if caso["severity"]:
                ev["severity"] = caso["severity"]
            for k in ("state", "pre_class", "exception_expiry"):
                if k in r:
                    ev[k] = r[k]
            if r["activity"] != "triado" and "state" in ev:
                raise EventLogError(f"triagem linha {n}: `state` só vale em `triado`")
            if r["activity"] != "excecao-registrada" and "exception_expiry" in ev:
                raise EventLogError(f"triagem linha {n}: `exception_expiry` só vale em `excecao-registrada`")
            eventos.append(ev)

    for ev in eventos:
        erros = list(validador.iter_errors(ev))
        if erros:
            raise EventLogError(f"evento fora do esquema ({ev.get('activity')}): {erros[0].message[:140]}")
    eventos.sort(key=lambda e: (_ts(e["timestamp"], "").timestamp(), _ORDEM_ATIV[e["activity"]], e["case_id"]))
    return eventos


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(allow_abbrev=False, prog="pse eventlog", description="laudos (+ registro de triagem) -> log de eventos JSON Lines")
    ap.add_argument("--input", action="append", required=True, help="laudo JSON (repetível; um por commit)")
    ap.add_argument("--triagem", help="registro de triagem JSON Lines (opcional)")
    ap.add_argument("--commit", help="commit do alvo, se o laudo não o traz")
    ap.add_argument("--output", required=True)
    a = ap.parse_args(argv)
    try:
        laudos = [json.loads(Path(p).read_text(encoding="utf-8")) for p in a.input]
        tri = load_triagem(Path(a.triagem).read_text(encoding="utf-8").splitlines()) if a.triagem else []
        eventos = build(laudos, tri, a.commit)
    except (OSError, ValueError) as e:
        print(f"ENTRADA INVALIDA: não consegui ler: {e}", file=sys.stderr)
        return 30
    except EventLogError as e:
        print(f"ENTRADA INVALIDA: {e}", file=sys.stderr)
        return 30
    try:
        out = Path(a.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("".join(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in eventos), encoding="utf-8")
    except OSError as e:
        print(f"erro de E/S: {e}", file=sys.stderr)
        return 2
    print(f"eventlog: {len(eventos)} evento(s) → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
