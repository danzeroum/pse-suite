"""Smoke do pacote INSTALADO (venv limpo, sem extras dev).

Confere que a versao instalada e a do pyproject (sem .dev), que nenhum pilar
btv-* foi importado e que a CLI real roda contra um fixture minimo e sintetico.
Nunca imprime conteudo do alvo.
"""

import json
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

import tomllib

RAIZ = Path(__file__).resolve().parent.parent


def _falha(motivo):
    print("smoke-install: FALHA " + motivo)
    return 1


def _fixture(base):
    (base / "docs" / "btv").mkdir(parents=True)
    (base / "app.py").write_text("def somar(a, b):\n    return a + b\n", encoding="utf-8")
    manifesto = {
        "schema_version": "btv.host.manifest.v1",
        "host_id": "host.exemplo",
        "suite_version": "1.2.3",
        "adopted_pillars": ["btv-data"],
        "paths": {"data_catalog": "docs/btv/data-catalog.json"},
        "reading_modes": ["data_and_rls"],
    }
    catalogo = {
        "schema_version": "btv.data.catalog.v1",
        "catalog_id": "exemplo.catalogo",
        "managed_schemas": ["app"],
        "datasets": [
            {
                "schema": "app",
                "table": "itens",
                "storage_layer": "app_hot",
                "rls_classification": "tenant_scoped",
                "columns": [
                    {
                        "name": "id",
                        "sensitivity": "internal",
                        "semantics": "opaque_id",
                        "nullable": False,
                        "null_policy": "forbidden",
                    }
                ],
            }
        ],
    }
    (base / "btv.manifest.json").write_text(json.dumps(manifesto), encoding="utf-8")
    (base / "docs" / "btv" / "data-catalog.json").write_text(json.dumps(catalogo), encoding="utf-8")
    triagem = (
        "itens:\n  - check_id: S-04\n    status: aceite_de_risco\n    revisar_ate: 2026-12-01\n"
    )
    (base / "triagem.yaml").write_text(triagem, encoding="utf-8")


def main():
    esperada = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    instalada = version("pse-suite")
    if instalada != esperada or ".dev" in instalada:
        return _falha("versao instalada diferente da do pyproject ou .dev")
    import pse.cli  # noqa: F401
    import pse.extensoes  # noqa: F401

    if [m for m in sys.modules if m.split(".")[0].startswith("btv")]:
        return _falha("import cruzado de pilar btv")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        alvo = base / "alvo"
        alvo.mkdir()
        _fixture(alvo)
        saida = base / "laudo.json"
        comando = [sys.executable, "-m", "pse.cli", "--path", str(alvo), "--pilar", "security"]
        comando += ["--as-of", "2026-12-24", "--output", str(saida)]
        proc = subprocess.run(comando, capture_output=True, text=True)
        if proc.returncode != 10 or not saida.is_file():
            return _falha("CLI nao devolveu o exit 10 esperado para aceite vencido")
        laudo = json.loads(saida.read_text(encoding="utf-8"))
        relatorio = laudo["relatorios"].get("extensoes_v040") or {}
        if relatorio.get("por_codigo") != {"TRI-02": 1}:
            return _falha("relatorio extensoes_v040 inesperado")
        if laudo["artifact"]["suite_version"] != instalada:
            return _falha("laudo declara versao diferente da instalada")
        ruim = subprocess.run(comando + ["--warn-days", "1.5"], capture_output=True, text=True)
        if ruim.returncode != 30:
            return _falha("--warn-days invalido deveria sair com 30")
        abrev = subprocess.run(comando[:5] + ["--as", "2026-12-24"], capture_output=True, text=True)
        if abrev.returncode != 2:
            return _falha("abreviacao de flag deveria ser recusada (exit 2)")
        proprio = subprocess.run(
            [sys.executable, "-m", "pse.cli", "--self-test"], capture_output=True
        )
        if proprio.returncode != 0:
            return _falha("--self-test do pacote instalado falhou")
    print("smoke-install: ok (versao " + instalada + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())
