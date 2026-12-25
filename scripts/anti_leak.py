"""Anti-leak: o repositorio e PUBLICO.

Dois niveis, ambos sem jamais imprimir o trecho encontrado (so arquivo:linha e
o nome da regra):

  1. segredos reais em qualquer arquivo versionado (exceto corpus de teste e
     fixtures, que plantam valores falsos de proposito);
  2. nos arquivos da v0.4.0: IPs, URLs fora da lista de dominios permitidos e
     e-mails que nao sejam do dominio reservado example.invalid.

Saida 0 = 0 problemas. Qualquer problema sai com 1.
"""

import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

MARCA_CHAVE = "-----BEGIN " + "PRIVATE KEY"
SEGREDOS = {
    "chave_privada": re.compile(MARCA_CHAVE),
    "token_github": re.compile("(ghp|gho|ghs)_[A-Za-z0-9]{36}"),
    "token_github_fino": re.compile("github_pat_[A-Za-z0-9_]{40,}"),
    "chave_aws": re.compile("AKIA[0-9A-Z]{16}"),
    "token_slack": re.compile("xox[abp]-[A-Za-z0-9-]{10,}"),
    "chave_sk": re.compile("sk-[A-Za-z0-9]{32,}"),
}
IGNORADOS_SEGREDOS = ("tests/", "pse/fixtures/", "docs/reconhecimento/")
EXEMPLOS_DOCUMENTADOS = ("AKIA" + "IOSFODNN7EXAMPLE",)

ESCOPO_V040 = (
    "pse/ext_base.py",
    "pse/btv_manifest.py",
    "pse/triage_expiry.py",
    "pse/data_catalog_bridge.py",
    "pse/bypass_scanners.py",
    "pse/extensoes.py",
    "scripts/anti_leak.py",
    "scripts/smoke_install.py",
    "tests/test_ext_manifesto_triagem.py",
    "tests/test_ext_data_catalog.py",
    "tests/test_ext_bypass.py",
    "CHANGELOG.md",
)
IPV4 = re.compile("[0-9]{1,3}[.][0-9]{1,3}[.][0-9]{1,3}[.][0-9]{1,3}")
IPS_PERMITIDOS = ("127.0.0.1", "0.0.0.0")
URL = re.compile("https?://([A-Za-z0-9.-]+)")
DOMINIOS_PERMITIDOS = ("example.invalid", "json-schema.org", "github.com")
EMAIL = re.compile("[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+[.][A-Za-z0-9.-]+)")


def _versionados():
    saida = subprocess.run(
        ["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True, check=True
    ).stdout
    return [linha for linha in saida.splitlines() if linha]


def _linhas(rel):
    try:
        texto = (RAIZ / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    return list(enumerate(texto.splitlines(), 1))


def main():
    problemas = []
    for rel in _versionados():
        if rel.startswith(IGNORADOS_SEGREDOS):
            continue
        for numero, linha in _linhas(rel):
            for regra, rx in SEGREDOS.items():
                if any(m.group(0) not in EXEMPLOS_DOCUMENTADOS for m in rx.finditer(linha)):
                    problemas.append((rel, numero, regra))
    for rel in ESCOPO_V040:
        if not (RAIZ / rel).is_file():
            continue
        for numero, linha in _linhas(rel):
            for achado in IPV4.finditer(linha):
                if achado.group(0) not in IPS_PERMITIDOS:
                    problemas.append((rel, numero, "ip"))
            for achado in URL.finditer(linha):
                host = achado.group(1).lower()
                if not any(host == d or host.endswith("." + d) for d in DOMINIOS_PERMITIDOS):
                    problemas.append((rel, numero, "url_fora_da_lista"))
            for achado in EMAIL.finditer(linha):
                if not achado.group(1).lower().endswith("example.invalid"):
                    problemas.append((rel, numero, "email"))
    for rel, numero, regra in sorted(set(problemas)):
        print(rel + ":" + str(numero) + ": " + regra)
    print("anti-leak: " + str(len(set(problemas))) + " problema(s)")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
