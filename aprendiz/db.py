"""Todo o estado fica no SQLite: qualquer orquestrador retoma de onde parou."""
import json
import sqlite3
from datetime import datetime, timezone

from .config import DADOS, DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
    id            TEXT PRIMARY KEY,          -- id do vídeo no TikTok
    url           TEXT NOT NULL,
    nicho         TEXT,
    autor         TEXT,
    legenda       TEXT,
    duracao_s     REAL,
    views         INTEGER,
    likes         INTEGER,
    comentarios   INTEGER,
    compartilhamentos INTEGER,
    publicado_em  TEXT,
    coletado_em   TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'novo',  -- novo | processado | analisado | erro
    erro          TEXT
);
CREATE TABLE IF NOT EXISTS midia (
    video_id      TEXT PRIMARY KEY REFERENCES videos(id),
    arquivo       TEXT,
    cortes_s      TEXT,      -- JSON: instantes dos cortes de cena
    frames        TEXT,      -- JSON: [{t, arquivo}]
    transcricao   TEXT,      -- JSON: [{inicio, fim, texto}]
    idioma        TEXT,
    processado_em TEXT
);
CREATE TABLE IF NOT EXISTS fichas (
    video_id      TEXT PRIMARY KEY REFERENCES videos(id),
    ficha         TEXT NOT NULL,   -- JSON validado pelo pydantic
    modelo        TEXT,
    tokens_entrada INTEGER,
    tokens_saida  INTEGER,
    custo_usd     REAL,
    analisado_em  TEXT,
    revisao       TEXT             -- ok | erro | null (revisão manual da fase 1)
);
CREATE TABLE IF NOT EXISTS video_nichos (
    video_id      TEXT NOT NULL REFERENCES videos(id),
    nicho         TEXT NOT NULL,             -- apelido do nichos.json (gta6, freefire...)
    origem        TEXT NOT NULL DEFAULT 'manual',  -- manual (--nicho ou marca na lista) | auto (legenda)
    PRIMARY KEY (video_id, nicho)
);
CREATE INDEX IF NOT EXISTS idx_video_nichos_nicho ON video_nichos(nicho);
CREATE TABLE IF NOT EXISTS lotes (
    id            TEXT PRIMARY KEY,          -- id do lote na Batch API (msgbatch_...)
    modelo        TEXT,
    video_ids     TEXT NOT NULL,             -- JSON: vídeos enviados neste lote
    status        TEXT NOT NULL DEFAULT 'enviado',  -- enviado | recebido
    criado_em     TEXT NOT NULL,
    recebido_em   TEXT
);
"""


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def conectar() -> sqlite3.Connection:
    DADOS.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    _migrar_nichos(con)
    return con


def _migrar_nichos(con):
    """Bancos antigos só tinham videos.nicho (texto livre): copia para video_nichos uma vez."""
    from .nichos import selecionar

    orfaos = con.execute("SELECT id, nicho FROM videos WHERE nicho IS NOT NULL AND nicho != '' "
                         "AND id NOT IN (SELECT video_id FROM video_nichos)").fetchall()
    for vid, texto in orfaos:
        gravar_nichos(con, vid, selecionar(texto), "manual", commit=False)
    if orfaos:
        con.commit()


def gravar_nichos(con, video_id, nichos, origem="manual", substituir=False, commit=True):
    """Liga o vídeo aos nichos. videos.nicho guarda o principal (o primeiro), para as fichas e o modelo."""
    if substituir:
        con.execute("DELETE FROM video_nichos WHERE video_id=? AND origem=?", (video_id, origem))
    for n in nichos:
        con.execute("INSERT OR IGNORE INTO video_nichos (video_id, nicho, origem) VALUES (?,?,?)", (video_id, n, origem))
    principal = con.execute("SELECT nicho FROM video_nichos WHERE video_id=? ORDER BY origem='auto', rowid LIMIT 1",
                            (video_id,)).fetchone()
    con.execute("UPDATE videos SET nicho=? WHERE id=?", (principal[0] if principal else None, video_id))
    if commit:
        con.commit()


def nichos_do_video(con, video_id) -> list[str]:
    return [r[0] for r in con.execute("SELECT nicho FROM video_nichos WHERE video_id=? ORDER BY origem='auto', rowid",
                                      (video_id,))]


def upsert_video(con, **campos):
    """Insere ou atualiza sem duplicar (idempotente). Campos None não sobrescrevem."""
    campos.setdefault("coletado_em", agora())
    cols = list(campos)
    sets = ", ".join(f"{c}=COALESCE(excluded.{c}, videos.{c})" for c in cols if c not in ("id", "coletado_em"))
    con.execute(
        f"INSERT INTO videos ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
        f"ON CONFLICT(id) DO UPDATE SET {sets}",
        [campos[c] for c in cols],
    )
    con.commit()


def marcar(con, video_id, status, erro=None):
    con.execute("UPDATE videos SET status=?, erro=? WHERE id=?", (status, erro, video_id))
    con.commit()


def salvar_midia(con, video_id, arquivo, cortes, frames, transcricao, idioma):
    con.execute(
        "INSERT OR REPLACE INTO midia VALUES (?,?,?,?,?,?,?)",
        (video_id, arquivo, json.dumps(cortes), json.dumps(frames),
         json.dumps(transcricao, ensure_ascii=False), idioma, agora()),
    )
    con.commit()


def salvar_ficha(con, video_id, ficha: dict, modelo, tin, tout, custo):
    con.execute(
        "INSERT OR REPLACE INTO fichas (video_id, ficha, modelo, tokens_entrada, tokens_saida, custo_usd, analisado_em) "
        "VALUES (?,?,?,?,?,?,?)",
        (video_id, json.dumps(ficha, ensure_ascii=False), modelo, tin, tout, custo, agora()),
    )
    con.commit()


def videos_em_lotes_abertos(con) -> set[str]:
    ids: set[str] = set()
    for r in con.execute("SELECT video_ids FROM lotes WHERE status='enviado'"):
        ids.update(json.loads(r[0]))
    return ids
