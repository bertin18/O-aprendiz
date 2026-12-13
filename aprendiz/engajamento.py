"""Indicadores de desempenho a partir das métricas públicas (views, likes, comentários, compartilhamentos).

Tudo é calculado por código. O aprendiz usa esses números para:
- escolher quais vídeos entram na análise (só os de alto engajamento e muita visualização);
- ordenar a fila, do mais forte para o mais fraco;
- dar ao modelo o contexto de desempenho de cada vídeo.

Limiares padrão calibrados com a revisão manual de 20 vídeos (13 ok, 7 erro, dez/2026): todos os
7 erros tinham menos de 570 mil views e todos os 13 acertos tinham 583 mil ou mais. Abaixo disso
o vídeo costuma não ter um padrão claro de sucesso para o modelo explicar. Rode `calibrar` depois
de cada nova revisão para conferir se o corte ainda separa bem.
"""
import math
import time

from .config import MIN_ENGAJAMENTO, MIN_VIEWS

# Faixas da pontuação 0-100: views em escala log (100 mil = 0, 10 milhões = 1) e
# taxa de engajamento (0% = 0, 20% ou mais = 1). Views pesam 60%, engajamento 40%.
_VIEWS_MIN_LOG, _VIEWS_MAX_LOG = 5.0, 7.0
_TAXA_TETO = 0.20
_PESO_VIEWS = 0.6


def _limitar(x: float) -> float:
    return max(0.0, min(1.0, x))


def _idade_dias(publicado_em, agora: float | None = None) -> float | None:
    """publicado_em vem do yt-dlp como timestamp unix (texto) ou AAAAMMDD."""
    if not publicado_em:
        return None
    s = str(publicado_em)
    try:
        if len(s) == 8 and s.isdigit() and s.startswith("20"):
            ts = time.mktime(time.strptime(s, "%Y%m%d"))
        else:
            ts = float(s)
    except ValueError:
        return None
    return max(1.0, ((agora or time.time()) - ts) / 86400)


def indicadores(views, likes=None, comentarios=None, compartilhamentos=None, publicado_em=None,
                agora: float | None = None) -> dict:
    """Taxas, velocidade e pontuação 0-100 de um vídeo. Métricas ausentes contam como zero."""
    v = int(views or 0)
    l, c, s = int(likes or 0), int(comentarios or 0), int(compartilhamentos or 0)
    taxa = (l + c + s) / v if v else 0.0
    idade = _idade_dias(publicado_em, agora)
    comp_views = _limitar((math.log10(v) - _VIEWS_MIN_LOG) / (_VIEWS_MAX_LOG - _VIEWS_MIN_LOG)) if v > 0 else 0.0
    comp_taxa = _limitar(taxa / _TAXA_TETO)
    return {
        "views": v,
        "taxa_engajamento": round(taxa, 4),
        "taxa_likes": round(l / v, 4) if v else 0.0,
        "taxa_comentarios": round(c / v, 5) if v else 0.0,
        "taxa_compartilhamentos": round(s / v, 5) if v else 0.0,
        "idade_dias": round(idade, 1) if idade else None,
        "views_por_dia": round(v / idade) if idade else None,
        "pontuacao": round(100 * (_PESO_VIEWS * comp_views + (1 - _PESO_VIEWS) * comp_taxa), 1),
    }


def alto_engajamento(ind: dict, min_views: int = MIN_VIEWS, min_taxa: float = MIN_ENGAJAMENTO) -> bool:
    return ind["views"] >= min_views and ind["taxa_engajamento"] >= min_taxa


def motivo_recusa(ind: dict, min_views: int = MIN_VIEWS, min_taxa: float = MIN_ENGAJAMENTO) -> str | None:
    if ind["views"] < min_views:
        return f"{ind['views']:,} views < mínimo de {min_views:,}".replace(",", ".")
    if ind["taxa_engajamento"] < min_taxa:
        return f"engajamento {ind['taxa_engajamento']:.1%} < mínimo de {min_taxa:.0%}"
    return None


def de_video(v) -> dict:
    """Indicadores a partir de uma linha da tabela videos (sqlite3.Row ou dict)."""
    return indicadores(v["views"], v["likes"], v["comentarios"], v["compartilhamentos"], v["publicado_em"])


def melhor_corte_views(pares: list[tuple[int, bool]]) -> dict | None:
    """Com revisões (views, acertou?), acha o mínimo de views que melhor separa acertos de erros.

    Testa como corte cada valor de views observado e fica com o de maior acurácia de
    "views >= corte => ok"; no empate, o menor corte (perde menos vídeos).
    """
    if not pares or all(ok for _, ok in pares) or not any(ok for _, ok in pares):
        return None
    melhor = None
    for corte in sorted({v for v, _ in pares}):
        acertos = sum((v >= corte) == ok for v, ok in pares)
        if melhor is None or acertos > melhor[1]:
            melhor = (corte, acertos)
    corte, acertos = melhor
    # Arredonda para baixo, na metade do caminho até o maior erro abaixo do corte.
    abaixo = [v for v, ok in pares if v < corte and not ok]
    sugerido = (corte + max(abaixo)) // 2 if abaixo else corte
    redondo = int(round(sugerido, -4))
    if abaixo and max(abaixo) < redondo <= corte:
        sugerido = redondo
    return {"min_views_sugerido": sugerido,
            "acuracia": round(acertos / len(pares), 3),
            "mantidos": sum(v >= corte for v, _ in pares), "total": len(pares)}
