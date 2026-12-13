"""Ranqueia links de candidatos pelo desempenho público e grava os melhores em urls.txt.

Uso: python ferramentas/ranquear_candidatos.py candidatos.txt --top 20 --nicho gta6,freefire --por-nicho 5
Linhas do arquivo: URL completa ou "@conta/video/ID", com os nichos opcionais depois de "#"
("@conta/video/ID # gta6"; a marca antiga "# pop" vale como culturapop). A legenda também
classifica o vídeo pelas hashtags e palavras do nichos.json.

--nicho escolhe um ou mais nichos (padrão: APRENDIZ_NICHOS; vazio = todos): candidatos de outros
nichos ficam de fora. --por-nicho N garante até N vídeos de cada nicho escolhido no resultado.
O urls.txt sai com os nichos de cada linha, e `adicionar --arquivo urls.txt` os grava no banco.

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
from aprendiz import nichos as nch  # noqa: E402

PT = re.compile(r"\b(você|voce|não|nao|que|pra|para|com|uma|isso|esse|essa|melhor|quando|olha|nunca|tem)\b", re.I)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("arquivo")
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--nicho", help="Um ou mais nichos, separados por vírgula (padrão: APRENDIZ_NICHOS; vazio = todos)")
    p.add_argument("--por-nicho", type=int, default=0, help="garante até N vídeos de cada nicho escolhido")
    p.add_argument("--min-pop", type=int, default=0, help="(antigo) o mesmo que --por-nicho, só para culturapop")
    p.add_argument("--max-duracao", type=int, default=90)
    p.add_argument("--min-views", type=int, default=MIN_VIEWS)
    p.add_argument("--min-engajamento", type=float, default=MIN_ENGAJAMENTO,
                   help="mínimo de (likes+comentários+compartilhamentos)/views")
    p.add_argument("--pausa", type=float, default=2.0)
    p.add_argument("--saida", default="urls.txt")
    a = p.parse_args()

    sel = nch.selecionar(a.nicho)
    linhas = [l.strip() for l in open(a.arquivo, encoding="utf-8") if l.strip() and not l.startswith("#")]
    res = []
    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "no_warnings": True}) as ydl:
        for i, linha in enumerate(linhas, 1):
            url, marcados = nch.separar_linha(linha)
            if not url.startswith("http"):
                url = "https://www.tiktok.com/" + url
            try:
                info = ydl.extract_info(url, download=False)
                desc = info.get("description") or info.get("title") or ""
                ind = indicadores(info.get("view_count"), info.get("like_count"), info.get("comment_count"),
                                  info.get("repost_count"), info.get("timestamp") or info.get("upload_date"))
                nichos = list(dict.fromkeys(marcados + nch.classificar(desc)))
                res.append({"url": url, "nichos": nichos, **ind, "duracao": info.get("duration") or 0,
                            "pt": bool(PT.search(desc)), "desc": desc[:80],
                            "motivo": motivo_recusa(ind, a.min_views, a.min_engajamento)})
            except Exception as e:
                res.append({"url": url, "nichos": marcados, "erro": str(e)[:120]})
            r = res[-1]
            print(f"[{i}/{len(linhas)}] " + (f"{r['views']} views, {r['taxa_engajamento']:.1%} eng., "
                                             f"pontuação {r['pontuacao']}" if "erro" not in r else "erro"), file=sys.stderr)
            time.sleep(a.pausa)

    validos = [r for r in res if "erro" not in r and r["pt"] and 0 < r["duracao"] <= a.max_duracao]
    fora = [r for r in validos if sel and not set(sel) & set(r["nichos"])]
    validos = [r for r in validos if r not in fora]
    fortes = [r for r in validos if r["motivo"] is None]
    fortes.sort(key=lambda r: r["pontuacao"], reverse=True)
    cotas = {n: a.por_nicho for n in (sel or nch.catalogo())} if a.por_nicho else {}
    if a.min_pop:
        cotas["culturapop"] = max(cotas.get("culturapop", 0), a.min_pop)
    garantidos = []
    for nicho, cota in cotas.items():
        garantidos += [r for r in fortes if nicho in r["nichos"] and r not in garantidos][:cota]
    garantidos = garantidos[: a.top]
    resto = [r for r in fortes if r not in garantidos][: a.top - len(garantidos)]
    escolhidos = sorted(garantidos + resto, key=lambda r: r["pontuacao"], reverse=True)
    with open(a.saida, "w", encoding="utf-8") as fh:
        fh.writelines(r["url"] + (f"  # {','.join(r['nichos'])}" if r["nichos"] else "") + "\n" for r in escolhidos)
    por_nicho = {}
    for r in escolhidos:
        for n in r["nichos"] or ["sem_nicho"]:
            por_nicho[n] = por_nicho.get(n, 0) + 1
    print(json.dumps({"analisados": len(res), "erros": sum("erro" in r for r in res),
                      "nichos": sel or "todos", "fora_dos_nichos": len(fora),
                      "validos_pt_ate_90s": len(validos), "escolhidos_por_nicho": por_nicho,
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
