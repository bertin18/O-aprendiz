"""Ranqueia links de candidatos pelas métricas públicas e grava os melhores em urls.txt.

Uso: python ferramentas/ranquear_candidatos.py candidatos.txt --top 20 --min-pop 6
Linhas do arquivo: URL completa ou "@conta/video/ID". Linhas com "# pop" no fim contam como cultura pop.
Não grava nada no banco: só escolhe quais vídeos entram na fase 1.
"""
import argparse
import json
import re
import sys
import time

import yt_dlp

PT = re.compile(r"\b(você|voce|não|nao|que|pra|para|com|uma|isso|esse|essa|melhor|quando|olha|nunca|tem)\b", re.I)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("arquivo")
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--min-pop", type=int, default=6, help="mínimo de vídeos de cultura pop no resultado")
    p.add_argument("--max-duracao", type=int, default=90)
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
                res.append({"url": url, "pop": pop, "views": info.get("view_count") or 0,
                            "likes": info.get("like_count") or 0, "duracao": info.get("duration") or 0,
                            "pt": bool(PT.search(desc)), "desc": desc[:80]})
            except Exception as e:
                res.append({"url": url, "pop": pop, "erro": str(e)[:120]})
            print(f"[{i}/{len(linhas)}] {res[-1].get('views', 'erro')}", file=sys.stderr)
            time.sleep(a.pausa)

    validos = [r for r in res if "erro" not in r and r["pt"] and 0 < r["duracao"] <= a.max_duracao]
    validos.sort(key=lambda r: r["views"], reverse=True)
    pop = [r for r in validos if r["pop"]][: a.min_pop]
    resto = [r for r in validos if r not in pop][: a.top - len(pop)]
    escolhidos = sorted(pop + resto, key=lambda r: r["views"], reverse=True)
    with open(a.saida, "w", encoding="utf-8") as fh:
        fh.writelines(r["url"] + "\n" for r in escolhidos)
    print(json.dumps({"analisados": len(res), "erros": sum("erro" in r for r in res),
                      "validos_pt_ate_90s": len(validos), "escolhidos": escolhidos},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
