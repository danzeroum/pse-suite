"""Extensoes contract-aware: orquestra BTV-01..04, TRI-01..03, a ponte de catalogo e BYP-01..05.

Opt-in por presenca de arquivo: sem btv.manifest.json, sem triagem.yaml, sem
catalogo btv.data.catalog.v1 e sem --scan-bypass o laudo sai byte a byte como
antes (retrocompatibilidade). Os codigos novos nao entram em `findings` (o
schema finding-1.0 so admite P/S/E-NN e o catalogo de checks e travado); vao
para relatorios.extensoes_v040 e entram no veredito/exit code por severidade
(critical -> 10, high -> 11).
"""

from pathlib import Path

from pse import btv_manifest, bypass_scanners, data_catalog_bridge, triage_expiry
from pse.ext_base import BLOQUEANTES, DataInvalida, hoje_utc, parse_data
from pse.model import EntradaInvalida

CHAVE_RELATORIO = "extensoes_v040"
WARN_DAYS_PADRAO = 14


def resolver_as_of(texto):
    if not texto:
        return hoje_utc()
    try:
        return parse_data(texto.strip())
    except DataInvalida:
        raise EntradaInvalida("--as-of invalido: use YYYY-MM-DD ou RFC3339 UTC") from None


def resolver_warn_days(texto):
    if texto is None:
        return WARN_DAYS_PADRAO
    limpo = texto.strip()
    if not (limpo.isascii() and limpo.isdigit()):
        raise EntradaInvalida("--warn-days deve ser um inteiro >= 0")
    return int(limpo)


def _localizar_catalogo(repo, flag, dados_manifesto):
    if flag:
        caminho = Path(flag)
        if not caminho.is_absolute():
            caminho = repo / caminho
        if not caminho.is_file():
            raise EntradaInvalida("--data-catalog nao aponta para um arquivo existente")
        return caminho
    declarado = btv_manifest.caminho_declarado(dados_manifesto, "data_catalog")
    if declarado and (repo / declarado).is_file():
        return repo / declarado
    padrao = repo / data_catalog_bridge.PADRAO
    return padrao if padrao.is_file() else None


def executar(repo, as_of, warn_days, data_catalog=None, scan_bypass=False):
    """Relatorio das extensoes, ou None quando nenhum arquivo/flag ativa o modulo."""
    repo = Path(repo)
    achados = []
    dados = None
    ativo = False
    tem_manifesto = (repo / btv_manifest.ARQUIVO).is_file()
    if tem_manifesto:
        ativo = True
        achados, dados = btv_manifest.analisar(repo)
    rel_tri = btv_manifest.caminho_declarado(dados, "triage_file") or triage_expiry.ARQUIVO_PADRAO
    revogados = []
    aceites = {}
    itens_aceite = []
    arq = repo / rel_tri
    if arq.is_file():
        ativo = True
        texto = arq.read_text(encoding="utf-8", errors="replace")
        extras, revogados = triage_expiry.avaliar(texto, rel_tri, as_of, warn_days)
        aceites = triage_expiry.estado_aceites(texto, as_of)
        itens_aceite = triage_expiry.aceites_por_item(texto, as_of)
        achados = achados + extras
    caminho_catalogo = _localizar_catalogo(repo, data_catalog, dados)
    if caminho_catalogo is not None:
        ativo = True
        try:
            rel_cat = caminho_catalogo.resolve().relative_to(repo.resolve()).as_posix()
        except ValueError:
            rel_cat = caminho_catalogo.name
        achados = achados + data_catalog_bridge.analisar(
            repo, caminho_catalogo, rel_cat, as_of, aceites
        )
    resumo_bypass = None
    if tem_manifesto or scan_bypass:
        ativo = True
        encontrados, resumo_bypass = bypass_scanners.varrer(repo, aceites=itens_aceite)
        achados = achados + encontrados
    if not ativo:
        return None
    ordenados = sorted(achados, key=lambda a: (a.path, a.line, a.code, a.symbol))
    por_codigo = {}
    for achado in ordenados:
        por_codigo[achado.code] = por_codigo.get(achado.code, 0) + 1
    relatorio = {
        "as_of": as_of.isoformat(),
        "warn_days": warn_days,
        "achados": [a.to_dict() for a in ordenados],
        "por_codigo": por_codigo,
        "triagem_revogados": revogados,
    }
    if resumo_bypass is not None:
        relatorio["bypass_scan"] = resumo_bypass
    return relatorio


def bloqueantes(relatorio):
    """Contagem por severidade do nucleo (CRITICO/ALTO) dos achados da extensao."""
    contagem = {}
    for achado in relatorio["achados"]:
        nivel = BLOQUEANTES.get(achado["severity"])
        if nivel:
            contagem[nivel] = contagem.get(nivel, 0) + 1
    return contagem


def aplicar(laudo, alvo, as_of_txt, warn_txt, data_catalog=None, scan_bypass=False):
    """Valida as flags e, se ativo, anexa o relatorio e recalcula o veredito."""
    as_of = resolver_as_of(as_of_txt)
    warn_days = resolver_warn_days(warn_txt)
    relatorio = executar(alvo, as_of, warn_days, data_catalog, scan_bypass)
    if relatorio is None:
        return
    from pse.evidence import veredito

    laudo["relatorios"][CHAVE_RELATORIO] = relatorio
    por_sev = dict(laudo["resumo"]["por_severidade"])
    for nivel, qtd in bloqueantes(relatorio).items():
        por_sev[nivel] = por_sev.get(nivel, 0) + qtd
    estado, codigo = veredito(por_sev, laudo["checks_indeterminados"])
    laudo["veredito"] = estado.value
    laudo["exit_code"] = codigo
