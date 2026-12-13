"""Nichos da pesquisa: quais temas o aprendiz busca, analisa e compara.

O catálogo fica em `nichos.json` (na raiz do projeto ou em APRENDIZ_NICHOS_ARQUIVO). Cada nicho tem
um apelido curto (gta6, freefire...), um nome e as hashtags e palavras que o identificam na legenda.

Um vídeo pode estar em mais de um nicho (ex.: um vídeo de GTA 6 com #curiosidades). Os nichos de
cada vídeo ficam na tabela `video_nichos`. A seleção vem de `--nicho gta6,freefire` em qualquer
comando ou, sem a opção, de APRENDIZ_NICHOS no .env; vazio quer dizer todos os nichos.
"""
import json
import re
import unicodedata
from functools import lru_cache

from .config import NICHOS_ARQUIVO, NICHOS_PADRAO

PADRAO = {
    "gta6": {"nome": "GTA 6", "hashtags": ["gta6", "gtavi"], "palavras": ["gta 6", "gta vi"]},
    "freefire": {"nome": "Free Fire", "hashtags": ["freefire"], "palavras": ["free fire"]},
    "curiosidades": {"nome": "Curiosidades", "hashtags": ["curiosidades", "vocesabia"], "palavras": ["voce sabia"]},
}
TODOS = {"", "todos", "all", "*"}


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento, só letras, números e espaço: 'Free Fire!' -> 'free fire'."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9#\s-]", " ", t)


def apelido(texto: str) -> str:
    """'Free Fire' -> 'freefire'; 'GTA 6' -> 'gta6'. É assim que um nicho é guardado no banco."""
    return re.sub(r"[^a-z0-9]", "", normalizar(texto))


@lru_cache(maxsize=1)
def catalogo() -> dict[str, dict]:
    if NICHOS_ARQUIVO.exists():
        bruto = json.loads(NICHOS_ARQUIVO.read_text(encoding="utf-8"))
    else:
        bruto = PADRAO
    cat = {}
    for chave, n in bruto.items():
        if chave.startswith("_"):
            continue
        cat[apelido(chave)] = {
            "nome": n.get("nome") or chave,
            "hashtags": sorted({apelido(h) for h in n.get("hashtags", [])} | {apelido(chave)}),
            "palavras": [normalizar(p).strip() for p in n.get("palavras", []) if p.strip()],
        }
    return cat


def _resolver_um(nome: str) -> str:
    """Aceita o apelido, o nome ou uma hashtag do nicho: 'GTA 6', '#gtavi' e 'gta6' dão 'gta6'."""
    a = apelido(nome)
    cat = catalogo()
    if a in cat:
        return a
    for chave, n in cat.items():
        if a == apelido(n["nome"]) or a in n["hashtags"]:
            return chave
    return a   # nicho fora do catálogo: vale, mas sem classificação automática


def selecionar(texto: str | None) -> list[str]:
    """'gta6, Free Fire' -> ['gta6', 'freefire']. None usa APRENDIZ_NICHOS; vazio ou 'todos' = [] (sem filtro)."""
    if texto is None:
        texto = NICHOS_PADRAO
    if texto.strip().lower() in TODOS:
        return []
    vistos = []
    for parte in re.split(r"[,;]", texto):
        if parte.strip() and (n := _resolver_um(parte)) and n not in vistos:
            vistos.append(n)
    return vistos


def fora_do_catalogo(nichos: list[str]) -> list[str]:
    return [n for n in nichos if n not in catalogo()]


def nome(chave: str | None) -> str | None:
    if not chave:
        return None
    return catalogo().get(chave, {}).get("nome", chave)


def classificar(*textos: str | None) -> list[str]:
    """Nichos cujas hashtags ou palavras aparecem na legenda (e em outros textos dados), na ordem do catálogo."""
    texto = " ".join(normalizar(t) for t in textos if t)
    if not texto.strip():
        return []
    tags = {apelido(t) for t in re.findall(r"#([a-z0-9_]+)", texto)}
    sem_tags = re.sub(r"#\S+", " ", texto)
    achados = []
    for chave, n in catalogo().items():
        if tags & set(n["hashtags"]) or any(re.search(rf"\b{re.escape(p)}\b", sem_tags) for p in n["palavras"]):
            achados.append(chave)
    return achados


def links_de_busca(chave: str) -> list[str]:
    """Páginas de hashtag do TikTok para coletar candidatos à mão (a coleta automática fere os termos de uso)."""
    return [f"https://www.tiktok.com/tag/{h}" for h in catalogo().get(chave, {}).get("hashtags", [chave])]


def filtro_sql(nichos: list[str], coluna_id: str = "id") -> tuple[str, list]:
    """Trecho ' AND <coluna_id> IN (...)' para limitar uma consulta aos vídeos dos nichos escolhidos."""
    if not nichos:
        return "", []
    marcas = ",".join("?" * len(nichos))
    return f" AND {coluna_id} IN (SELECT video_id FROM video_nichos WHERE nicho IN ({marcas}))", list(nichos)


def separar_linha(linha: str) -> tuple[str, list[str]]:
    """'@conta/video/123 # gta6, pop' -> ('@conta/video/123', ['gta6', 'culturapop']).

    Aceita a marca antiga '# pop' (cultura pop) dos arquivos de candidatos.
    """
    url, _, resto = linha.partition("#")
    marcas = ["culturapop" if m.strip().lower() == "pop" else m for m in re.split(r"[,;\s]+", resto) if m.strip()]
    return url.strip(), selecionar(",".join(marcas)) if marcas else []
