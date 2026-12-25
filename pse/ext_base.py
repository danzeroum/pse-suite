"""Base comum das extensoes contract-aware: achado sem eco, datas e JSON estrito.

Never-Echo (Zero-PII): um AchadoExt carrega somente localizador (arquivo:linha),
codigo, severidade e simbolo fixo. Nenhum valor lido do alvo entra aqui.
"""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone

# severidade da extensao -> severidade do nucleo que entra no veredito
BLOQUEANTES = {"critical": "CRITICO", "high": "ALTO"}

_RX_DIA = re.compile("([0-9]{4})-([0-9]{2})-([0-9]{2})")
_RX_RFC = re.compile(
    "([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})([.][0-9]{1,6})?Z"
)


@dataclass(frozen=True)
class AchadoExt:
    path: str
    line: int
    code: str
    severity: str
    symbol: str

    def to_dict(self):
        return {
            "path": self.path,
            "line": self.line,
            "code": self.code,
            "severity": self.severity,
            "symbol": self.symbol,
        }


class DataInvalida(ValueError):
    pass


def parse_data(texto):
    """YYYY-MM-DD ou RFC3339 UTC (sufixo Z) -> date UTC.

    Validacao calendarica real: 2026-02-30 e 2026-04-31 sao rejeitadas.
    A mensagem de erro nunca repete o texto recebido.
    """
    if not isinstance(texto, str):
        raise DataInvalida("tipo")
    m = _RX_DIA.fullmatch(texto)
    hora = None
    if m is None:
        m = _RX_RFC.fullmatch(texto)
        if m is None:
            raise DataInvalida("formato")
        hora = (int(m.group(4)), int(m.group(5)), int(m.group(6)))
    try:
        dia = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if hora is not None:
            datetime(dia.year, dia.month, dia.day, *hora)
    except ValueError:
        raise DataInvalida("calendario") from None
    return dia


def hoje_utc():
    return datetime.now(timezone.utc).date()


class JsonInvalido(ValueError):
    pass


def _rejeita_float(_texto):
    raise JsonInvalido("float literal rejeitado")


def _rejeita_constante(_nome):
    raise JsonInvalido("constante fora do JSON rejeitada")


def _pares(pares):
    saida = {}
    for chave, valor in pares:
        if chave in saida:
            raise JsonInvalido("chave duplicada")
        saida[chave] = valor
    return saida


def carregar_json_estrito(texto):
    """JSON puro: sem float literal, sem NaN/Infinity, sem chave duplicada."""
    try:
        return json.loads(
            texto,
            parse_float=_rejeita_float,
            parse_constant=_rejeita_constante,
            object_pairs_hook=_pares,
        )
    except JsonInvalido:
        raise
    except (ValueError, RecursionError):
        raise JsonInvalido("json malformado") from None
