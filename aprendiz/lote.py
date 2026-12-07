"""Análise em lote pela Message Batches API: metade do preço, resposta em até 24 h (em geral menos de 1 h).

Fluxo: `enviar` monta uma requisição por vídeo e manda em um ou mais lotes (limite de 256 MB cada);
`receber` baixa os lotes que terminaram e devolve fichas e erros por vídeo. O estado fica na tabela `lotes`.
"""
import json

from . import db
from .analise import interpretar, parametros

LIMITE_BYTES = 200 * 1024 * 1024   # folga sob os 256 MB da API
LIMITE_PEDIDOS = 100_000


def _client():
    import anthropic

    return anthropic.Anthropic()


def _grupos(pedidos: list[dict]):
    """Divide os pedidos em grupos que cabem num lote."""
    grupo, tamanho = [], 0
    for p in pedidos:
        n = len(json.dumps(p))
        if grupo and (tamanho + n > LIMITE_BYTES or len(grupo) >= LIMITE_PEDIDOS):
            yield grupo
            grupo, tamanho = [], 0
        grupo.append(p)
        tamanho += n
    if grupo:
        yield grupo


def enviar(con, itens: list[tuple[str, dict, dict, dict]], modelo: str) -> list[dict]:
    """itens: (video_id, video, midia, medidas). Retorna os lotes criados."""
    pedidos = [{"custom_id": vid, "params": parametros(v, m, med, modelo)} for vid, v, m, med in itens]
    client, criados = _client(), []
    for grupo in _grupos(pedidos):
        lote = client.messages.batches.create(requests=grupo)
        ids = [p["custom_id"] for p in grupo]
        con.execute("INSERT INTO lotes (id, modelo, video_ids, criado_em) VALUES (?,?,?,?)",
                    (lote.id, modelo, json.dumps(ids), db.agora()))
        con.commit()
        criados.append({"lote": lote.id, "videos": len(ids)})
    return criados


def abertos(con) -> list[str]:
    return [r[0] for r in con.execute("SELECT id FROM lotes WHERE status='enviado' ORDER BY criado_em")]


def receber(con):
    """Para cada lote aberto que terminou, gera (video_id, analise, uso, erro). Lotes ainda rodando são pulados."""
    client = _client()
    for lote_id in abertos(con):
        lote = client.messages.batches.retrieve(lote_id)
        if lote.processing_status != "ended":
            yield lote_id, None, None, None, f"em andamento ({lote.request_counts.processing} pendentes)"
            continue
        for r in client.messages.batches.results(lote_id):
            if r.result.type == "succeeded":
                try:
                    analise, uso = interpretar(r.result.message, lote=True)
                    yield lote_id, r.custom_id, analise, uso, None
                except Exception as e:
                    yield lote_id, r.custom_id, None, None, str(e)
            elif r.result.type == "errored":
                yield lote_id, r.custom_id, None, None, f"{r.result.error.error.type}: {r.result.error.error.message}"
            else:   # canceled | expired: volta para a fila no próximo envio
                yield lote_id, r.custom_id, None, None, r.result.type
        con.execute("UPDATE lotes SET status='recebido', recebido_em=? WHERE id=?", (db.agora(), lote_id))
        con.commit()
