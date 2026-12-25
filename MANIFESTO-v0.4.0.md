# Manifesto de release — pse-suite v0.4.0

> Gerado por `pse --manifesto` no commit `a2d30748cd391c202a73bac2b343b884d28c1b2c`
> (tag anotada publicada `v0.4.0`, objeto `0bc79b7`).
> Reproduzível: `git checkout v0.4.0 && pse --manifesto`.
> Tags publicadas: v0.2.0 (`b98916f`), v0.3.0 (`6dad2fd`) e v0.4.0 (`a2d3074`).

```
pse-suite v0.4.0 — IA e cadeia de terceiros (E-11, E-12, E-13)

Manifesto de release
--------------------
suite_version   : 0.4.0
commit          : a2d30748cd391c202a73bac2b343b884d28c1b2c
catalog_hash    : c5e0c2573812efdd8d07def79e700545102f69654bbd5c421acc320d4eeaeab0
schema_version  : laudo-pse-1.0
checks          : 58 implementados, 0 previsto(s)

Autoprova
---------
resultado       : OK
mutacoes        : 58 declaradas, 0 falhas

Compatibilidade vs 0.3.0
------------------------
Exit codes INTACTOS. Schema laudo-pse-1.0 inalterado.
ATENCAO: E-11 e CRITICO — atualizar de 0.3.0 pode passar a bloquear CI
que antes passava, se houver PII crua indo para prompt de LLM.

Previsto: nenhum
```
