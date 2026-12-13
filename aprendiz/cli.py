"""Comandos de terminal. Cada um lê e escreve JSON e pode rodar de novo sem duplicar dados.

  python -m aprendiz nichos        catálogo de nichos, vídeos por nicho e links de busca
  python -m aprendiz adicionar URL [URL...] --nicho gta6,freefire   (ou --arquivo urls.txt)
  python -m aprendiz processar     baixa, corta cenas, extrai frames, transcreve
  python -m aprendiz analisar      uma chamada ao modelo por vídeo -> ficha JSON
  python -m aprendiz analisar --batch [--esperar]   o mesmo em lote, pela metade do preço
  python -m aprendiz rodar         processar + analisar
  python -m aprendiz exportar      fichas em JSON + planilha CSV para revisão manual
  python -m aprendiz revisar ID ok|erro
  python -m aprendiz calibrar      métricas dos revisados ok x erro e mínimo de views sugerido
  python -m aprendiz padroes       fase 3: traços dos vídeos acima x abaixo da mediana
  python -m aprendiz status        contagens, custo por vídeo e acerto da revisão

Todos os comandos aceitam --nicho gta6,freefire para trabalhar só nesses nichos (um ou vários).
Sem a opção vale APRENDIZ_NICHOS do .env; vazio = todos.
"""
import argparse
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import db, engajamento, midia
from . import nichos as nch
from .config import DADOS, MIN_ENGAJAMENTO, MIN_VIEWS, MODELO
from .ficha import Desempenho, Ficha, Medidas, Metricas
from .relatorio import gerar_html


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _selecao(a) -> list[str]:
    """Nichos escolhidos para o comando: --nicho, senão APRENDIZ_NICHOS. Lista vazia = todos."""
    return nch.selecionar(getattr(a, "nicho", None))


def _info_selecao(sel: list[str]) -> dict:
    info = {"nichos": [{"nicho": n, "nome": nch.nome(n)} for n in sel] or "todos"}
    if fora := nch.fora_do_catalogo(sel):
        info["aviso"] = f"Fora do nichos.json (sem classificação automática): {', '.join(fora)}"
    return info


def cmd_adicionar(a):
    """Cada vídeo entra nos nichos de --nicho, nos marcados na linha (url # gta6) e nos que a legenda indica."""
    linhas = list(a.urls)
    if a.arquivo:
        linhas += [l.strip() for l in open(a.arquivo, encoding="utf-8") if l.strip() and not l.startswith("#")]
    escolhidos = nch.selecionar(a.nicho) if a.nicho else []
    filtro = _selecao(a) if a.so_selecionados else []
    con = db.conectar()
    res = []
    for linha in linhas:
        url, marcados = nch.separar_linha(linha)
        try:
            vid = midia.id_do_video(url)
            meta = {} if a.sem_metadados or not url.startswith("http") else midia.metadados(url)
            auto = nch.classificar(meta.get("legenda"))
            manuais = list(dict.fromkeys(escolhidos + marcados))
            if filtro and not set(filtro) & set(manuais + auto):
                res.append({"id": vid, "ok": False, "pulado": "fora dos nichos selecionados", "nichos_da_legenda": auto})
                continue
            db.upsert_video(con, id=vid, url=url, **meta)
            db.gravar_nichos(con, vid, manuais, "manual", commit=False)
            db.gravar_nichos(con, vid, [n for n in auto if n not in manuais], "auto", substituir=True)
            ind = engajamento.de_video(con.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone())
            recusa = engajamento.motivo_recusa(ind)
            res.append({"id": vid, "ok": True, "nichos": db.nichos_do_video(con, vid), "views": ind["views"],
                        "engajamento": ind["taxa_engajamento"], "pontuacao": ind["pontuacao"],
                        "entra_na_analise": recusa is None, "motivo": recusa})
        except Exception as e:
            res.append({"url": url, "ok": False, "erro": str(e)[:300]})
    sem_nicho = [r["id"] for r in res if r.get("ok") and not r["nichos"]]
    out({"adicionados": res, "entram_na_analise": sum(r.get("entra_na_analise", False) for r in res),
         "filtro": {"min_views": MIN_VIEWS, "min_engajamento": MIN_ENGAJAMENTO},
         "sem_nicho": sem_nicho,
         "dica": "Vídeos sem nicho: use --nicho ou marque a linha (url # gta6)." if sem_nicho else None})


def _priorizar(linhas, a):
    """Ordena por pontuação (mais forte primeiro) e separa os que não passam no filtro de desempenho.

    Com --todos, ninguém é barrado: só a ordem muda. Devolve (aprovados até --limite, ignorados).
    """
    aprovados, ignorados = [], []
    for v in linhas:
        ind = engajamento.de_video(v)
        recusa = None if a.todos else engajamento.motivo_recusa(ind, a.min_views, a.min_engajamento)
        if recusa:
            ignorados.append({"id": v["id"], "motivo": recusa})
        else:
            aprovados.append((ind["pontuacao"], v))
    aprovados.sort(key=lambda p: p[0], reverse=True)
    return [v for _, v in aprovados][: a.limite], ignorados


def _processar_um(con, v):
    r = midia.processar(v["url"], v["id"])
    db.salvar_midia(con, v["id"], r["arquivo"], r["cortes"], r["frames"], r["transcricao"], r["idioma"])
    con.execute("UPDATE videos SET duracao_s=? WHERE id=?", (r["duracao_s"], v["id"]))
    db.marcar(con, v["id"], "processado")
    return {"id": v["id"], "duracao_s": round(r["duracao_s"], 1), "cortes": len(r["cortes"]),
            "frames": len(r["frames"]), "segmentos_fala": len(r["transcricao"])}


def cmd_processar(a):
    con = db.conectar()
    sel = _selecao(a)
    sql, args = nch.filtro_sql(sel)
    pend, ignorados = _priorizar(con.execute(
        "SELECT * FROM videos WHERE status IN ('novo','erro') AND id NOT IN (SELECT video_id FROM midia)" + sql,
        args).fetchall(), a)
    res = []
    for v in pend:
        try:
            res.append({**_processar_um(con, v), "ok": True})
        except Exception as e:
            db.marcar(con, v["id"], "erro", f"processar: {e}"[:500])
            res.append({"id": v["id"], "ok": False, "erro": str(e)[:300]})
    out({**_info_selecao(sel), "processados": res, "ignorados_baixo_desempenho": ignorados})


def _carregar(con, vid):
    v = dict(con.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone())
    m = dict(con.execute("SELECT * FROM midia WHERE video_id=?", (vid,)).fetchone())
    for k in ("cortes_s", "frames", "transcricao"):
        m[k] = json.loads(m[k] or "[]")
    m["cortes"] = m.pop("cortes_s")
    v["nichos"] = db.nichos_do_video(con, vid)
    return v, m


def _salvar(con, vid, v, medidas, analise, uso):
    ficha = Ficha(
        video_id=vid, url=v["url"], nicho=v["nicho"], nichos=v.get("nichos") or [],
        metricas=Metricas(**{k: v[k] for k in ("views", "likes", "comentarios", "compartilhamentos")}),
        desempenho=Desempenho(**engajamento.de_video(v)),
        medidas=Medidas(**medidas), analise=analise,
    )
    db.salvar_ficha(con, vid, ficha.model_dump(), uso["modelo"], uso["tokens_entrada"], uso["tokens_saida"], uso["custo_usd"])
    db.marcar(con, vid, "analisado")
    return {"id": vid, "ok": True, **uso}


def _analisar_um(vid, modelo, simular):
    from .analise import analisar

    con = db.conectar()
    v, m = _carregar(con, vid)
    medidas = midia.medir(v["duracao_s"], m["cortes"], m["transcricao"])
    if simular:
        from .simulacao import analise_falsa
        analise, uso = analise_falsa(medidas), {"modelo": "simulado", "tokens_entrada": 0, "tokens_saida": 0, "custo_usd": 0.0}
    else:
        analise, uso = analisar(v, m, medidas, modelo)
    return _salvar(con, vid, v, medidas, analise, uso)


def _pendentes(con, a):
    """Vídeos prontos para análise, do mais forte para o mais fraco. Devolve (ids, ignorados)."""
    filtro = "" if a.refazer else "AND id NOT IN (SELECT video_id FROM fichas)"
    sql, args = nch.filtro_sql(_selecao(a))
    em_lote = db.videos_em_lotes_abertos(con)
    linhas = [v for v in con.execute(f"SELECT * FROM videos WHERE id IN (SELECT video_id FROM midia) {filtro}" + sql, args)
              if v["id"] not in em_lote]
    aprovados, ignorados = _priorizar(linhas, a)
    return [v["id"] for v in aprovados], ignorados


def _resumo(res):
    custo = sum(r.get("custo_usd", 0) for r in res)
    return {"custo_total_usd": round(custo, 4),
            "custo_medio_usd": round(custo / max(1, sum(r.get("ok", False) for r in res)), 4)}


def _receber_lotes(con):
    from . import lote

    res, rodando = [], []
    for lote_id, vid, analise, uso, erro in lote.receber(con):
        if vid is None:
            rodando.append({"lote": lote_id, "status": erro})
            continue
        try:
            if erro:
                raise RuntimeError(erro)
            v, m = _carregar(con, vid)
            res.append(_salvar(con, vid, v, midia.medir(v["duracao_s"], m["cortes"], m["transcricao"]), analise, uso))
        except Exception as e:
            db.marcar(con, vid, "erro", f"lote {lote_id}: {e}"[:500])
            res.append({"id": vid, "ok": False, "erro": str(e)[:300]})
    return res, rodando


def cmd_analisar_lote(a):
    """Recebe os lotes que terminaram, envia os vídeos pendentes e, com --esperar, aguarda o fim."""
    import time

    from . import lote

    con = db.conectar()
    recebidos, _ = _receber_lotes(con)
    itens = []
    pendentes, ignorados = _pendentes(con, a)
    for vid in pendentes:
        v, m = _carregar(con, vid)
        itens.append((vid, v, m, midia.medir(v["duracao_s"], m["cortes"], m["transcricao"])))
    enviados = lote.enviar(con, itens, a.modelo) if itens else []
    while a.esperar and lote.abertos(con):
        time.sleep(60)
        novos, rodando = _receber_lotes(con)
        recebidos += novos
        print(json.dumps({"aguardando": rodando}, ensure_ascii=False), file=sys.stderr)
    rodando = lote.abertos(con)
    out({**_info_selecao(_selecao(a)), "recebidos": recebidos, **_resumo(recebidos), "lotes_enviados": enviados, "lotes_abertos": rodando,
         "ignorados_baixo_desempenho": ignorados,
         "dica": "Rode de novo `analisar --batch` mais tarde para receber os lotes abertos." if rodando else None})


def cmd_analisar(a):
    if a.batch and not a.simular:
        return cmd_analisar_lote(a)
    con = db.conectar()
    ids, ignorados = _pendentes(con, a)
    res = []
    with ThreadPoolExecutor(max_workers=a.paralelo) as pool:
        futs = {pool.submit(_analisar_um, vid, a.modelo, a.simular): vid for vid in ids}
        for f in as_completed(futs):
            vid = futs[f]
            try:
                res.append(f.result())
            except Exception as e:
                db.marcar(con, vid, "erro", f"analisar: {e}"[:500])
                res.append({"id": vid, "ok": False, "erro": str(e)[:300]})
    out({**_info_selecao(_selecao(a)), "analisados": res, **_resumo(res), "ignorados_baixo_desempenho": ignorados})


def cmd_rodar(a):
    cmd_processar(a)
    cmd_analisar(a)


def cmd_exportar(a):
    con = db.conectar()
    pasta = DADOS / "fichas"
    pasta.mkdir(parents=True, exist_ok=True)
    sel = _selecao(a)
    sql, args = nch.filtro_sql(sel, "video_id")
    linhas = []
    for r in con.execute("SELECT * FROM fichas WHERE 1=1" + sql, args):
        f = json.loads(r["ficha"])
        (pasta / f"{r['video_id']}.json").write_text(json.dumps(f, ensure_ascii=False, indent=2), encoding="utf-8")
        an, me = f["analise"], f["medidas"]
        de = f.get("desempenho") or engajamento.indicadores(**{k: f["metricas"][k] for k in
                                                              ("views", "likes", "comentarios", "compartilhamentos")})
        linhas.append({
            "video_id": r["video_id"], "url": f["url"],
            "nichos": ", ".join(nch.nome(n) for n in db.nichos_do_video(con, r["video_id"])),
            "tema": an["tema"], "views": f["metricas"]["views"],
            "engajamento": de["taxa_engajamento"], "pontuacao": de["pontuacao"],
            "duracao_s": me["duracao_s"], "cortes_por_min": me["cortes_por_minuto"],
            "tipo_gancho": an["gancho"]["tipo"], "gancho_fala": an["gancho"]["fala"],
            "gancho_texto": an["gancho"]["texto_na_tela"], "formato": an["estrutura"]["formato"],
            "audio": an["audio"]["tipo"], "por_que_funciona": " | ".join(an["por_que_funciona"]),
            "confianca": an["confianca"], "custo_usd": r["custo_usd"],
            "revisao (ok/erro)": r["revisao"] or "", "comentario": "",
        })
    csv_path = DADOS / "revisao_fase1.csv"
    if linhas:
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(linhas[0]))
            w.writeheader()
            w.writerows(linhas)
    html_path = DADOS / "revisao.html"
    nomes = [nch.nome(n) for n in sel] or sorted({n for l in linhas for n in l["nichos"].split(", ") if n})
    html_path.write_text(gerar_html(linhas, ", ".join(nomes) or None, db.agora()[:10], "fase1"), encoding="utf-8")
    out({**_info_selecao(sel), "fichas": len(linhas), "pasta_fichas": str(pasta), "planilha": str(csv_path), "pagina": str(html_path),
         "dica": "Abra a página com dois cliques, revise e use 'Baixar revisões'; depois: revisar --arquivo revisoes.csv"})


def cmd_revisar(a):
    con = db.conectar()
    if a.arquivo:  # CSV baixado da página de revisão: video_id,revisao,comentario
        gravadas = 0
        with open(a.arquivo, encoding="utf-8-sig") as fh:
            for l in csv.DictReader(fh):
                if l.get("revisao") in ("ok", "erro"):
                    gravadas += con.execute("UPDATE fichas SET revisao=? WHERE video_id=?", (l["revisao"], l["video_id"])).rowcount
        con.commit()
        out({"revisoes_gravadas": gravadas})
        return
    if not (a.video_id and a.resultado in ("ok", "erro")):
        sys.exit("Use: revisar VIDEO_ID ok|erro  ou  revisar --arquivo revisoes.csv")
    n = con.execute("UPDATE fichas SET revisao=? WHERE video_id=?", (a.resultado, a.video_id)).rowcount
    con.commit()
    out({"video_id": a.video_id, "revisao": a.resultado if n else None, "ok": bool(n)})


def cmd_calibrar(a):
    """Compara as métricas dos vídeos revisados como ok e como erro e sugere o mínimo de views."""
    import statistics

    con = db.conectar()
    sel = _selecao(a)
    sql, args = nch.filtro_sql(sel, "v.id")
    linhas = con.execute("SELECT v.*, f.revisao FROM videos v JOIN fichas f ON f.video_id=v.id "
                         "WHERE f.revisao IN ('ok','erro')" + sql, args).fetchall()
    if not linhas:
        sys.exit("Nenhuma ficha revisada. Use: revisar --arquivo revisoes.csv")
    grupos = {"ok": [], "erro": []}
    for v in linhas:
        grupos[v["revisao"]].append(engajamento.de_video(v))

    def resumo(inds):
        if not inds:
            return {"videos": 0}

        def med(k):
            vals = [i[k] for i in inds if i[k] is not None]
            return statistics.median(vals) if vals else None

        return {"videos": len(inds), "views_min": min(i["views"] for i in inds), "views_mediana": med("views"),
                "engajamento_mediano": med("taxa_engajamento"), "compartilhamentos_medianos": med("taxa_compartilhamentos"),
                "views_por_dia_mediana": med("views_por_dia"), "pontuacao_mediana": med("pontuacao")}

    pares = [(engajamento.de_video(v)["views"], v["revisao"] == "ok") for v in linhas]
    corte = engajamento.melhor_corte_views(pares)
    atual = [(v >= MIN_VIEWS) == ok for v, ok in pares]
    out({
        **_info_selecao(sel),
        "ok": resumo(grupos["ok"]), "erro": resumo(grupos["erro"]),
        "filtro_atual": {"min_views": MIN_VIEWS, "min_engajamento": MIN_ENGAJAMENTO,
                         "acuracia_do_corte_de_views": round(sum(atual) / len(atual), 3)},
        "sugestao": corte,
        "dica": (f"Para usar a sugestão, ponha APRENDIZ_MIN_VIEWS={corte['min_views_sugerido']} no .env."
                 if corte and corte["min_views_sugerido"] != MIN_VIEWS else None),
    })


def _por_nicho(con, sel: list[str]) -> list[dict]:
    """Vídeos, fichas, custo e acerto da revisão de cada nicho (um vídeo em dois nichos conta nos dois)."""
    sql = ("SELECT vn.nicho, COUNT(DISTINCT vn.video_id), COUNT(f.video_id), SUM(f.custo_usd), "
           "SUM(f.revisao='ok'), SUM(f.revisao IS NOT NULL) FROM video_nichos vn "
           "LEFT JOIN fichas f ON f.video_id = vn.video_id AND f.modelo != 'simulado'")
    args = []
    if sel:
        sql += f" WHERE vn.nicho IN ({','.join('?' * len(sel))})"
        args = sel
    res = []
    for nicho, videos, fichas, custo, ok, revisadas in con.execute(sql + " GROUP BY vn.nicho ORDER BY 2 DESC", args):
        res.append({"nicho": nicho, "nome": nch.nome(nicho), "videos": videos, "fichas_reais": fichas,
                    "custo_usd": round(custo or 0, 4), "revisadas": revisadas or 0,
                    "acerto": round(ok / revisadas, 3) if revisadas else None})
    return res


def cmd_status(a):
    con = db.conectar()
    sel = _selecao(a)
    sql, args = nch.filtro_sql(sel)
    sqlf, argsf = nch.filtro_sql(sel, "video_id")
    st = dict(con.execute("SELECT status, COUNT(*) FROM videos WHERE 1=1" + sql + " GROUP BY status", args).fetchall())
    c = con.execute("SELECT COUNT(*), SUM(custo_usd), AVG(custo_usd), "
                    "SUM(revisao='ok'), SUM(revisao IS NOT NULL) FROM fichas WHERE modelo!='simulado'" + sqlf, argsf).fetchone()
    n, total, medio, ok, revisadas = c
    out({
        **_info_selecao(sel),
        "videos_por_status": st,
        "por_nicho": _por_nicho(con, sel),
        "sem_nicho": con.execute("SELECT COUNT(*) FROM videos WHERE id NOT IN (SELECT video_id FROM video_nichos)").fetchone()[0],
        "fichas_reais": n,
        "custo_total_usd": round(total or 0, 4),
        "custo_medio_por_video_usd": round(medio or 0, 4),
        "projecao_500_videos_semana_usd": round((medio or 0) * 500, 2),
        "lotes_abertos": [r[0] for r in con.execute("SELECT id FROM lotes WHERE status='enviado'")],
        "revisao": {"revisadas": revisadas or 0, "corretas": ok or 0,
                    "acerto": round(ok / revisadas, 3) if revisadas else None, "meta_fase1": 0.8},
        "erros": [dict(r) for r in con.execute("SELECT id, erro FROM videos WHERE status='erro'" + sql, args)],
    })


def cmd_padroes(a):
    from . import padroes

    con = db.conectar()
    sel = _selecao(a)
    if a.por_nicho:
        grupos = sel or [r[0] for r in con.execute("SELECT DISTINCT nicho FROM video_nichos ORDER BY nicho")]
        out({**_info_selecao(sel), "por_nicho": {
            n: {"nome": nch.nome(n), **padroes.analisar(padroes.carregar(con, [n], a.dias))} for n in grupos}})
    else:
        out({**_info_selecao(sel), **padroes.analisar(padroes.carregar(con, sel, a.dias))})


def cmd_nichos(a):
    """Catálogo de nichos com quantos vídeos cada um tem, e os links de hashtag para coletar candidatos."""
    con = db.conectar()
    if a.reclassificar:
        n = 0
        for vid, legenda in con.execute("SELECT id, legenda FROM videos WHERE legenda IS NOT NULL").fetchall():
            manuais = {r[0] for r in con.execute("SELECT nicho FROM video_nichos WHERE video_id=? AND origem='manual'", (vid,))}
            db.gravar_nichos(con, vid, [x for x in nch.classificar(legenda) if x not in manuais], "auto",
                             substituir=True, commit=False)
            n += 1
        con.commit()
        print(json.dumps({"reclassificados": n}, ensure_ascii=False), file=sys.stderr)
    contagem = {r[0]: r[1:] for r in con.execute(
        "SELECT vn.nicho, COUNT(*), COUNT(f.video_id) FROM video_nichos vn "
        "LEFT JOIN fichas f ON f.video_id = vn.video_id GROUP BY vn.nicho")}
    sel = _selecao(a)
    cat = nch.catalogo()
    lista = []
    for chave in list(cat) + [c for c in contagem if c not in cat]:
        videos, fichas = contagem.get(chave, (0, 0))
        item = {"nicho": chave, "nome": nch.nome(chave), "selecionado": not sel or chave in sel,
                "videos": videos, "fichas": fichas, "no_catalogo": chave in cat}
        if chave in cat:
            item["hashtags"] = cat[chave]["hashtags"]
            if a.links:
                item["links_de_busca"] = nch.links_de_busca(chave)
        lista.append(item)
    out({**_info_selecao(sel), "catalogo": str(nch.NICHOS_ARQUIVO), "nichos": lista,
         "dica": "Escolha com --nicho gta6,freefire em qualquer comando, ou APRENDIZ_NICHOS no .env."})


def main(argv=None):
    p = argparse.ArgumentParser(prog="aprendiz", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    ajuda_nicho = "Um ou mais nichos separados por vírgula (ex.: gta6,freefire). Padrão: APRENDIZ_NICHOS; vazio = todos"

    s = sub.add_parser("nichos", help="Catálogo de nichos, vídeos por nicho e links de busca"); s.set_defaults(f=cmd_nichos)
    s.add_argument("--nicho", help=ajuda_nicho)
    s.add_argument("--links", action="store_true", help="Mostra as páginas de hashtag do TikTok de cada nicho")
    s.add_argument("--reclassificar", action="store_true", help="Refaz a classificação automática pela legenda")

    s = sub.add_parser("adicionar"); s.set_defaults(f=cmd_adicionar)
    s.add_argument("urls", nargs="*"); s.add_argument("--arquivo")
    s.add_argument("--nicho", help="Nichos destes vídeos (ex.: gta6,freefire). Sem a opção, vale a marca da linha e a legenda")
    s.add_argument("--so-selecionados", action="store_true",
                   help="Pula vídeos que não são dos nichos selecionados (--nicho ou APRENDIZ_NICHOS)")
    s.add_argument("--sem-metadados", action="store_true")

    for nome, f in (("processar", cmd_processar), ("analisar", cmd_analisar), ("rodar", cmd_rodar)):
        s = sub.add_parser(nome); s.set_defaults(f=f)
        s.add_argument("--limite", type=int, default=50)
        s.add_argument("--nicho", help=ajuda_nicho)
        s.add_argument("--paralelo", type=int, default=4)
        s.add_argument("--modelo", default=MODELO)
        s.add_argument("--refazer", action="store_true")
        s.add_argument("--simular", action="store_true", help="Ficha falsa, sem chamar o modelo (teste do pipeline)")
        s.add_argument("--batch", action="store_true", help="Analisa em lote (Batch API): metade do preço, resposta em até 24 h")
        s.add_argument("--esperar", action="store_true", help="Com --batch: espera os lotes terminarem e já salva as fichas")
        s.add_argument("--todos", action="store_true", help="Não barra vídeos de baixo desempenho (só ordena pela pontuação)")
        s.add_argument("--min-views", type=int, default=MIN_VIEWS, help=f"Mínimo de views (padrão {MIN_VIEWS})")
        s.add_argument("--min-engajamento", type=float, default=MIN_ENGAJAMENTO,
                       help=f"Mínimo de (likes+comentários+compartilhamentos)/views (padrão {MIN_ENGAJAMENTO})")

    s = sub.add_parser("exportar"); s.set_defaults(f=cmd_exportar); s.add_argument("--nicho", help=ajuda_nicho)
    s = sub.add_parser("revisar"); s.set_defaults(f=cmd_revisar)
    s.add_argument("video_id", nargs="?"); s.add_argument("resultado", nargs="?", choices=["ok", "erro"])
    s.add_argument("--arquivo", help="CSV baixado da página de revisão")
    s = sub.add_parser("calibrar", help="Compara métricas de ok x erro e sugere o mínimo de views")
    s.set_defaults(f=cmd_calibrar); s.add_argument("--nicho", help=ajuda_nicho)
    s = sub.add_parser("status"); s.set_defaults(f=cmd_status); s.add_argument("--nicho", help=ajuda_nicho)
    s = sub.add_parser("padroes", help="Fase 3: traços mais comuns nos vídeos acima da mediana de views")
    s.set_defaults(f=cmd_padroes)
    s.add_argument("--nicho", help=ajuda_nicho)
    s.add_argument("--por-nicho", action="store_true", help="Um relatório por nicho, para comparar")
    s.add_argument("--dias", type=int, help="Só vídeos dos últimos N dias (o plano sugere 30 a 60)")

    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    sys.exit(main())
