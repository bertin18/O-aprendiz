"""Download, cortes de cena, frames e transcrição. Tudo em código, sem modelo de linguagem."""
import json
import re
import subprocess
import sys
from pathlib import Path

from .config import DURACAO_MAX_S, FRAMES_GANCHO, FRAMES_MAX, LARGURA_FRAME, MIDIA, WHISPER


def id_do_video(url: str) -> str:
    m = re.search(r"/video/(\d+)", url)
    if m:
        return m.group(1)
    p = Path(url)
    if p.exists():                      # arquivo local (teste ou coleta manual)
        return "local_" + re.sub(r"\W+", "_", p.stem)
    raise ValueError(f"Não achei o id do vídeo em: {url}")


def metadados(url: str) -> dict:
    """Métricas públicas via yt-dlp, sem baixar o vídeo."""
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    return {
        "autor": info.get("uploader") or info.get("creator"),
        "legenda": info.get("description") or info.get("title"),
        "duracao_s": info.get("duration"),
        "views": info.get("view_count"),
        "likes": info.get("like_count"),
        "comentarios": info.get("comment_count"),
        "compartilhamentos": info.get("repost_count"),
        "publicado_em": str(info.get("timestamp") or info.get("upload_date") or "") or None,
    }


def baixar(url: str, video_id: str) -> Path:
    pasta = MIDIA / video_id
    pasta.mkdir(parents=True, exist_ok=True)
    if Path(url).exists():
        return Path(url).resolve()
    existentes = list(pasta.glob("video.*"))
    if existentes:
        return existentes[0]
    import yt_dlp

    opts = {"quiet": True, "outtmpl": str(pasta / "video.%(ext)s"), "format": "mp4/best"}
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])
    return next(pasta.glob("video.*"))


def duracao(arquivo: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(arquivo)],
        capture_output=True, text=True, check=True,
    ).stdout
    return float(json.loads(out)["format"]["duration"])


def cortes_de_cena(arquivo: Path) -> list[float]:
    from scenedetect import AdaptiveDetector, detect

    cenas = detect(str(arquivo), AdaptiveDetector())
    return [round(c[0].seconds, 2) for c in cenas[1:]]   # início de cada cena após a primeira


def escolher_instantes(dur: float, cortes: list[float]) -> list[float]:
    """Gancho denso (3 s iniciais) + 1 frame logo após cada corte + preenchimento uniforme."""
    gancho = [round(i * 3.0 / FRAMES_GANCHO, 2) for i in range(FRAMES_GANCHO)]
    resto = [min(c + 0.3, dur - 0.1) for c in cortes if c > 3.0]
    vagas = FRAMES_MAX - len(gancho)
    if len(resto) > vagas:                      # muitos cortes: amostra uniforme entre eles
        passo = len(resto) / vagas
        resto = [resto[int(i * passo)] for i in range(vagas)]
    elif len(resto) < vagas // 2 and dur > 3:   # poucos cortes: completa com amostras regulares
        n = vagas // 2 - len(resto)
        resto += [3.0 + (dur - 3.0) * (i + 1) / (n + 1) for i in range(n)]
    return sorted({round(t, 2) for t in gancho + resto if t < dur})


def extrair_frames(arquivo: Path, video_id: str, instantes: list[float]) -> list[dict]:
    pasta = MIDIA / video_id / "frames"
    pasta.mkdir(parents=True, exist_ok=True)
    frames = []
    for t in instantes:
        destino = pasta / f"t{t:07.2f}.jpg"
        if not destino.exists():
            subprocess.run(
                ["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(arquivo), "-frames:v", "1",
                 "-vf", f"scale={LARGURA_FRAME}:-2", "-q:v", "4", str(destino)],
                check=True,
            )
        if destino.exists():
            frames.append({"t": t, "arquivo": str(destino)})
    return frames


_whisper = None


def transcrever(arquivo: Path) -> tuple[list[dict], str | None]:
    """Whisper local (faster-whisper). Sem a biblioteca, segue sem transcrição."""
    global _whisper
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return [], None
    try:
        if _whisper is None:
            _whisper = WhisperModel(WHISPER, device="auto", compute_type="int8")
        segmentos, info = _whisper.transcribe(str(arquivo), vad_filter=True)
        segmentos = list(segmentos)
    except Exception as e:  # sem rede para baixar o modelo, áudio corrompido etc.
        print(f"[aviso] transcrição indisponível para {arquivo.name}: {e}", file=sys.stderr)
        return [], None
    return [{"inicio": round(s.start, 2), "fim": round(s.end, 2), "texto": s.text.strip()} for s in segmentos], info.language


def processar(url: str, video_id: str) -> dict:
    arquivo = baixar(url, video_id)
    dur = duracao(arquivo)
    if dur > DURACAO_MAX_S:
        raise ValueError(f"Vídeo com {dur:.0f}s passa do limite de {DURACAO_MAX_S}s (custo).")
    cortes = cortes_de_cena(arquivo)
    frames = extrair_frames(arquivo, video_id, escolher_instantes(dur, cortes))
    transcricao, idioma = transcrever(arquivo)
    return {"arquivo": str(arquivo), "duracao_s": dur, "cortes": cortes, "frames": frames,
            "transcricao": transcricao, "idioma": idioma}


def medir(dur: float, cortes: list[float], transcricao: list[dict]) -> dict:
    palavras = sum(len(s["texto"].split()) for s in transcricao)
    return {
        "duracao_s": round(dur, 2),
        "cortes_total": len(cortes),
        "cortes_por_minuto": round(len(cortes) / dur * 60, 1) if dur else 0.0,
        "duracao_media_plano_s": round(dur / (len(cortes) + 1), 2),
        "primeiro_corte_s": cortes[0] if cortes else None,
        "palavras_por_minuto": round(palavras / dur * 60, 1) if transcricao and dur else None,
        "tem_fala": palavras > 0,
    }
