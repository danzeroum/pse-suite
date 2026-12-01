# Esquemas externos vendorizados

Copiados sem alteração, para que os testes rodem **sem rede**.

| Arquivo | Fonte | Versão | SHA-256 |
|---|---|---|---|
| `sarif-schema-2.1.0.json` | https://github.com/oasis-tcs/sarif-spec (`sarif-2.1/schema/sarif-schema-2.1.0.json`, branch `main`, obtido em 2026-12-01) | SARIF 2.1.0 (OASIS, errata 01) | ver `SHA256SUMS` |

`tests/test_sarif.py` confere o hash de `SHA256SUMS`: alterar o esquema vendorizado
reprova o teste.
