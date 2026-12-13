"""Ranqueia links de candidatos pelo desempenho público e grava os melhores em urls.txt.

Uso: python ferramentas/ranquear_candidatos.py candidatos.txt --top 20 --min-pop 6
Linhas do arquivo: URL completa ou "@conta/video/ID". Linhas com "# pop" no fim contam como cultura pop.

Só passam vídeos com muita visualização e muito engajamento (mesmo filtro da análise:
APRENDIZ_MIN_VIEWS e APRENDIZ_MIN_ENGAJAMENTO, ou --min-views / --min-engajamento).
A ordem é pela pontuação de desempenho (views + engajamento), não só por views.
Não grava nada no banco: só escolhe quais vídeos entram na análise.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import yt_dlp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aprendiz.config import MIN_ENGAJAMENTO, MIN_VIEWS  # noqa: E402
from aprendiz.engajamento import indicadores, motivo_recusa  # noqa: E402

PT = re.compile(r"\b(você|voce|não|nao|que|pra|para|com|uma|isso|esse|essa|melhor|quando|olha|nunca|tem)\b", re.I)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("arquivo")
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--min-pop", type=int, default=6, help="mínimo de vídeos de cultura pop no resultado")
    p.add_argument("--max-duracao", type=int, default=90)
    p.add_argument("--min-views", type=int, default=MIN_VIEWS)
    p.add_argument("--min-engajamento", type=float, default=MIN_ENGAJAMENTO,
                   help="mínimo de (likes+comentários+compartilhamentos)/views")
    p.add_argument("--pausa", type=float, default=2.0)
    p.add_argument("--saida", default="urls.txt")
    a = p.parse_args()

    linhas = [l.strip() for l in open(a.arquivo, encoding="utf-8") if l.strip() and not l.startswith("#")]
    res = []
    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "no_warnings": True}) as ydl:
        for i, linha in enumerate(linhas, 1):
            pop = linha.endswith("# pop")
            url = linha.replace("# pop", "").strip()
            if not url.startswith("http"):
                url = "https://www.tiktok.com/" + url
            try:
                info = ydl.extract_info(url, download=False)
                desc = info.get("description") or info.get("title") or ""
                ind = indicadores(info.get("view_count"), info.get("like_count"), info.get("comment_count"),
                                  info.get("repost_count"), info.get("timestamp") or info.get("upload_date"))
                res.append({"url": url, "pop": pop, **ind, "duracao": info.get("duration") or 0,
                            "pt": bool(PT.search(desc)), "desc": desc[:80],
                            "motivo": motivo_recusa(ind, a.min_views, a.min_engajamento)})
            except Exception as e:
                res.append({"url": url, "pop": pop, "erro": str(e)[:120]})
            r = res[-1]
            print(f"[{i}/{len(linhas)}] " + (f"{r['views']} views, {r['taxa_engajamento']:.1%} eng., "
                                             f"pontuação {r['pontuacao']}" if "erro" not in r else "erro"), file=sys.stderr)
            time.sleep(a.pausa)

    validos = [r for r in res if "erro" not in r and r["pt"] and 0 < r["duracao"] <= a.max_duracao]
    fortes = [r for r in validos if r["motivo"] is None]
    fortes.sort(key=lambda r: r["pontuacao"], reverse=True)
    pop = [r for r in fortes if r["pop"]][: a.min_pop]
    resto = [r for r in fortes if r not in pop][: a.top - len(pop)]
    escolhidos = sorted(pop + resto, key=lambda r: r["pontuacao"], reverse=True)
    with open(a.saida, "w", encoding="utf-8") as fh:
        fh.writelines(r["url"] + "\n" for r in escolhidos)
    print(json.dumps({"analisados": len(res), "erros": sum("erro" in r for r in res),
                      "validos_pt_ate_90s": len(validos),
                      "alto_desempenho": len(fortes),
                      "filtro": {"min_views": a.min_views, "min_engajamento": a.min_engajamento},
                      "barrados_por_desempenho": [{"url": r["url"], "motivo": r["motivo"]} for r in validos if r["motivo"]],
                      "escolhidos": escolhidos},
                     ensure_ascii=False, indent=1))
    if len(escolhidos) < a.top:
        print(f"Só {len(escolhidos)} de {a.top} candidatos passaram no filtro. Junte mais links ou baixe "
              f"--min-views.", file=sys.stderr)


if __name__ == "__main__":
    main()
