"""Fase 3: quais traços aparecem mais nos vídeos acima da mediana de views do que nos abaixo.

Só biblioteca padrão. Para cada traço da ficha:
- categórico (tipo de gancho, formato, áudio...): fatia de vídeos com o traço em cada grupo,
  diferença em pontos percentuais e teste z de duas proporções;
- numérico (duração, cortes por minuto, ritmo da fala...): mediana em cada grupo,
  teste de Mann-Whitney (não supõe distribuição normal) e tamanho do efeito (rank-biserial).

Os p-valores são corrigidos por Bonferroni, porque testamos muitos traços de uma vez.
O resultado mostra associação, não causa: confirme com posts reais (fase 4).
"""
import json
import math
import statistics
from datetime import datetime, timedelta, timezone

CATEGORICOS = {
    "gancho": lambda a, m: a["gancho"]["tipo"],
    "formato": lambda a, m: a["estrutura"]["formato"],
    "audio": lambda a, m: a["audio"]["tipo"],
    "texto_na_tela": lambda a, m: a["texto_na_tela"]["uso"],
    "payoff_no_final": lambda a, m: a["estrutura"]["tem_payoff_no_final"],
    "loop": lambda a, m: a["estrutura"]["loop"],
    "tem_fala": lambda a, m: m["tem_fala"],
}
NUMERICOS = ("duracao_s", "cortes_por_minuto", "duracao_media_plano_s", "primeiro_corte_s", "palavras_por_minuto")
MIN_POR_NIVEL = 5     # níveis mais raros que isso ficam de fora (pouca evidência)
ALFA = 0.05


def _p_normal(z: float) -> float:
    """p-valor bilateral de uma estatística z."""
    return math.erfc(abs(z) / math.sqrt(2))


def teste_proporcoes(x1: int, n1: int, x2: int, n2: int) -> float | None:
    if not n1 or not n2:
        return None
    p = (x1 + x2) / (n1 + n2)
    ep = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    return None if ep == 0 else _p_normal((x1 / n1 - x2 / n2) / ep)


def mann_whitney(a: list[float], b: list[float]) -> tuple[float | None, float | None]:
    """(p-valor, rank-biserial em [-1, 1]; positivo = valores maiores no grupo `a`)."""
    n1, n2 = len(a), len(b)
    if n1 < 2 or n2 < 2:
        return None, None
    todos = sorted([(v, 0) for v in a] + [(v, 1) for v in b])
    postos, i, empates = [0.0] * len(todos), 0, 0.0
    while i < len(todos):
        j = i
        while j + 1 < len(todos) and todos[j + 1][0] == todos[i][0]:
            j += 1
        for k in range(i, j + 1):
            postos[k] = (i + j) / 2 + 1
        t = j - i + 1
        empates += t ** 3 - t
        i = j + 1
    r1 = sum(p for p, (_, g) in zip(postos, todos) if g == 0)
    u1 = r1 - n1 * (n1 + 1) / 2
    n = n1 + n2
    var = n1 * n2 / 12 * ((n + 1) - empates / (n * (n - 1)))
    p = None if var <= 0 else _p_normal((u1 - n1 * n2 / 2) / math.sqrt(var))
    return p, round(2 * u1 / (n1 * n2) - 1, 3)


def _data(v: dict) -> datetime | None:
    bruto = v.get("publicado_em") or v.get("coletado_em")
    if not bruto:
        return None
    try:
        if bruto.isdigit() and len(bruto) == 8:
            return datetime.strptime(bruto, "%Y%m%d").replace(tzinfo=timezone.utc)
        if bruto.isdigit():
            return datetime.fromtimestamp(int(bruto), tz=timezone.utc)
        d = datetime.fromisoformat(bruto)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def carregar(con, nichos: list[str] | None = None, dias: int | None = None) -> list[dict]:
    """Fichas reais com views. `nichos`: só vídeos de algum desses nichos (vazio = todos)."""
    from .nichos import filtro_sql

    sql, args = filtro_sql(nichos or [], "v.id")
    sql = ("SELECT v.*, f.ficha FROM fichas f JOIN videos v ON v.id = f.video_id "
           "WHERE f.modelo != 'simulado' AND v.views IS NOT NULL" + sql)
    linhas = [dict(r) for r in con.execute(sql, args)]
    if dias:
        corte = datetime.now(timezone.utc) - timedelta(days=dias)
        linhas = [r for r in linhas if (d := _data(r)) is None or d >= corte]
    for r in linhas:
        r["ficha"] = json.loads(r["ficha"])
    return linhas


def analisar(linhas: list[dict]) -> dict:
    n = len(linhas)
    if n < 10:
        return {"videos": n, "erro": "Poucos vídeos com ficha e views (mínimo 10; o plano pede 200+)."}
    mediana = statistics.median(r["views"] for r in linhas)
    acima = [r for r in linhas if r["views"] > mediana]
    abaixo = [r for r in linhas if r["views"] <= mediana]

    categoricos = []
    for nome, extrair in CATEGORICOS.items():
        valores = {}
        for grupo, rs in (("acima", acima), ("abaixo", abaixo)):
            for r in rs:
                v = str(extrair(r["ficha"]["analise"], r["ficha"]["medidas"]))
                valores.setdefault(v, {"acima": 0, "abaixo": 0})[grupo] += 1
        for nivel, c in valores.items():
            if c["acima"] + c["abaixo"] < MIN_POR_NIVEL:
                continue
            pa, pb = c["acima"] / len(acima), c["abaixo"] / len(abaixo)
            categoricos.append({
                "traco": nome, "valor": nivel, "videos": c["acima"] + c["abaixo"],
                "fatia_acima": round(pa, 3), "fatia_abaixo": round(pb, 3),
                "diferenca_pp": round((pa - pb) * 100, 1),
                "p": teste_proporcoes(c["acima"], len(acima), c["abaixo"], len(abaixo)),
            })

    numericos = []
    for nome in NUMERICOS:
        va = [r["ficha"]["medidas"][nome] for r in acima if r["ficha"]["medidas"].get(nome) is not None]
        vb = [r["ficha"]["medidas"][nome] for r in abaixo if r["ficha"]["medidas"].get(nome) is not None]
        if len(va) < 2 or len(vb) < 2:
            continue
        p, efeito = mann_whitney(va, vb)
        numericos.append({
            "traco": nome, "mediana_acima": round(statistics.median(va), 2),
            "mediana_abaixo": round(statistics.median(vb), 2),
            "iqr_acima": _iqr(va), "iqr_abaixo": _iqr(vb), "efeito_rank_biserial": efeito, "p": p,
        })

    testes = len(categoricos) + len(numericos)
    for t in categoricos + numericos:
        t["p_ajustado"] = None if t["p"] is None else round(min(1.0, t["p"] * testes), 4)
        t["p"] = None if t["p"] is None else round(t["p"], 4)
        t["significativo"] = t["p_ajustado"] is not None and t["p_ajustado"] < ALFA
    categoricos.sort(key=lambda t: -abs(t["diferenca_pp"]))
    numericos.sort(key=lambda t: -abs(t["efeito_rank_biserial"] or 0))

    avisos = [
        "Associação não é causa: um traço comum nos vídeos fortes pode só acompanhar outro fator. Teste com posts reais.",
        "Views dependem do tamanho da conta: contas grandes puxam a mediana. Compare vídeos de contas parecidas quando der.",
        f"{testes} traços testados; p_ajustado já aplica Bonferroni.",
    ]
    if min(len(acima), len(abaixo)) < 30:
        avisos.append(f"Grupos pequenos ({len(acima)} acima, {len(abaixo)} abaixo): só diferenças grandes aparecem como significativas.")
    return {
        "videos": n, "mediana_views": mediana, "acima": len(acima), "abaixo": len(abaixo),
        "destaques": [t for t in categoricos + numericos if t["significativo"]],
        "categoricos": categoricos, "numericos": numericos, "avisos": avisos,
    }


def _iqr(v: list[float]) -> list[float] | None:
    if len(v) < 4:
        return None
    q = statistics.quantiles(v, n=4)
    return [round(q[0], 2), round(q[2], 2)]
