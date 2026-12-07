"""Comandos de terminal. Cada um lê e escreve JSON e pode rodar de novo sem duplicar dados.

  python -m aprendiz adicionar URL [URL...] --nicho finanças   (ou --arquivo urls.txt)
  python -m aprendiz processar     baixa, corta cenas, extrai frames, transcreve
  python -m aprendiz analisar      uma chamada ao modelo por vídeo -> ficha JSON
  python -m aprendiz analisar --batch [--esperar]   o mesmo em lote, pela metade do preço
  python -m aprendiz rodar         processar + analisar
  python -m aprendiz exportar      fichas em JSON + planilha CSV para revisão manual
  python -m aprendiz revisar ID ok|erro
  python -m aprendiz status        contagens, custo por vídeo e acerto da revisão
"""
import argparse
import csv
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import db, midia
from .config import DADOS, MODELO
from .relatorio import gerar_html
from .ficha import Ficha, Medidas, Metricas


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_adicionar(a):
    urls = list(a.urls)
    if a.arquivo:
        urls += [l.strip() for l in open(a.arquivo, encoding="utf-8") if l.strip() and not l.startswith("#")]
    con = db.conectar()
    res = []
    for url in urls:
        try:
            vid = midia.id_do_video(url)
            meta = {} if a.sem_metadados or not url.startswith("http") else midia.metadados(url)
            db.upsert_video(con, id=vid, url=url, nicho=a.nicho, **meta)
            res.append({"id": vid, "ok": True, "views": meta.get("views")})
        except Exception as e:
            res.append({"url": url, "ok": False, "erro": str(e)[:300]})
    out({"adicionados": res})


def _processar_um(con, v):
    r = midia.processar(v["url"], v["id"])
    db.salvar_midia(con, v["id"], r["arquivo"], r["cortes"], r["frames"], r["transcricao"], r["idioma"])
    con.execute("UPDATE videos SET duracao_s=? WHERE id=?", (r["duracao_s"], v["id"]))
    db.marcar(con, v["id"], "processado")
    return {"id": v["id"], "duracao_s": round(r["duracao_s"], 1), "cortes": len(r["cortes"]),
            "frames": len(r["frames"]), "segmentos_fala": len(r["transcricao"])}


def cmd_processar(a):
    con = db.conectar()
    pend = con.execute("SELECT * FROM videos WHERE status IN ('novo','erro') AND id NOT IN (SELECT video_id FROM midia) LIMIT ?",
                       (a.limite,)).fetchall()
    res = []
    for v in pend:
        try:
            res.append({**_processar_um(con, v), "ok": True})
        except Exception as e:
            db.marcar(con, v["id"], "erro", f"processar: {e}"[:500])
            res.append({"id": v["id"], "ok": False, "erro": str(e)[:300]})
    out({"processados": res})


def _carregar(con, vid):
    v = dict(con.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone())
    m = dict(con.execute("SELECT * FROM midia WHERE video_id=?", (vid,)).fetchone())
    for k in ("cortes_s", "frames", "transcricao"):
        m[k] = json.loads(m[k] or "[]")
    m["cortes"] = m.pop("cortes_s")
    return v, m


def _salvar(con, vid, v, medidas, analise, uso):
    ficha = Ficha(
        video_id=vid, url=v["url"], nicho=v["nicho"],
        metricas=Metricas(**{k: v[k] for k in ("views", "likes", "comentarios", "compartilhamentos")}),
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
    filtro = "" if a.refazer else "AND id NOT IN (SELECT video_id FROM fichas)"
    ids = [r[0] for r in con.execute(
        f"SELECT id FROM videos WHERE id IN (SELECT video_id FROM midia) {filtro} LIMIT ?", (a.limite,))]
    return [i for i in ids if i not in db.videos_em_lotes_abertos(con)]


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
    for vid in _pendentes(con, a):
        v, m = _carregar(con, vid)
        itens.append((vid, v, m, midia.medir(v["duracao_s"], m["cortes"], m["transcricao"])))
    enviados = lote.enviar(con, itens, a.modelo) if itens else []
    while a.esperar and lote.abertos(con):
        time.sleep(60)
        novos, rodando = _receber_lotes(con)
        recebidos += novos
        print(json.dumps({"aguardando": rodando}, ensure_ascii=False), file=sys.stderr)
    rodando = lote.abertos(con)
    out({"recebidos": recebidos, **_resumo(recebidos), "lotes_enviados": enviados, "lotes_abertos": rodando,
         "dica": "Rode de novo `analisar --batch` mais tarde para receber os lotes abertos." if rodando else None})


def cmd_analisar(a):
    if a.batch and not a.simular:
        return cmd_analisar_lote(a)
    con = db.conectar()
    ids = _pendentes(con, a)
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
    out({"analisados": res, **_resumo(res)})


def cmd_rodar(a):
    cmd_processar(a)
    cmd_analisar(a)


def cmd_exportar(a):
    con = db.conectar()
    pasta = DADOS / "fichas"
    pasta.mkdir(parents=True, exist_ok=True)
    linhas = []
    for r in con.execute("SELECT * FROM fichas"):
        f = json.loads(r["ficha"])
        (pasta / f"{r['video_id']}.json").write_text(json.dumps(f, ensure_ascii=False, indent=2), encoding="utf-8")
        an, me = f["analise"], f["medidas"]
        linhas.append({
            "video_id": r["video_id"], "url": f["url"], "tema": an["tema"], "views": f["metricas"]["views"],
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
    nichos = {f.get("nicho") for f in map(lambda r: json.loads(r["ficha"]), con.execute("SELECT ficha FROM fichas"))} - {None}
    html_path.write_text(gerar_html(linhas, ", ".join(sorted(nichos)) or None, db.agora()[:10], "fase1"), encoding="utf-8")
    out({"fichas": len(linhas), "pasta_fichas": str(pasta), "planilha": str(csv_path), "pagina": str(html_path),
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


def cmd_status(a):
    con = db.conectar()
    st = dict(con.execute("SELECT status, COUNT(*) FROM videos GROUP BY status").fetchall())
    c = con.execute("SELECT COUNT(*), SUM(custo_usd), AVG(custo_usd), "
                    "SUM(revisao='ok'), SUM(revisao IS NOT NULL) FROM fichas WHERE modelo!='simulado'").fetchone()
    n, total, medio, ok, revisadas = c
    out({
        "videos_por_status": st,
        "fichas_reais": n,
        "custo_total_usd": round(total or 0, 4),
        "custo_medio_por_video_usd": round(medio or 0, 4),
        "projecao_500_videos_semana_usd": round((medio or 0) * 500, 2),
        "lotes_abertos": [r[0] for r in con.execute("SELECT id FROM lotes WHERE status='enviado'")],
        "revisao": {"revisadas": revisadas or 0, "corretas": ok or 0,
                    "acerto": round(ok / revisadas, 3) if revisadas else None, "meta_fase1": 0.8},
        "erros": [dict(r) for r in con.execute("SELECT id, erro FROM videos WHERE status='erro'")],
    })


def main(argv=None):
    p = argparse.ArgumentParser(prog="aprendiz", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("adicionar"); s.set_defaults(f=cmd_adicionar)
    s.add_argument("urls", nargs="*"); s.add_argument("--arquivo"); s.add_argument("--nicho")
    s.add_argument("--sem-metadados", action="store_true")

    for nome, f in (("processar", cmd_processar), ("analisar", cmd_analisar), ("rodar", cmd_rodar)):
        s = sub.add_parser(nome); s.set_defaults(f=f)
        s.add_argument("--limite", type=int, default=50)
        s.add_argument("--paralelo", type=int, default=4)
        s.add_argument("--modelo", default=MODELO)
        s.add_argument("--refazer", action="store_true")
        s.add_argument("--simular", action="store_true", help="Ficha falsa, sem chamar o modelo (teste do pipeline)")
        s.add_argument("--batch", action="store_true", help="Analisa em lote (Batch API): metade do preço, resposta em até 24 h")
        s.add_argument("--esperar", action="store_true", help="Com --batch: espera os lotes terminarem e já salva as fichas")

    sub.add_parser("exportar").set_defaults(f=cmd_exportar)
    s = sub.add_parser("revisar"); s.set_defaults(f=cmd_revisar)
    s.add_argument("video_id", nargs="?"); s.add_argument("resultado", nargs="?", choices=["ok", "erro"])
    s.add_argument("--arquivo", help="CSV baixado da página de revisão")
    sub.add_parser("status").set_defaults(f=cmd_status)

    a = p.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    sys.exit(main())
