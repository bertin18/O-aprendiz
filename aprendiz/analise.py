"""Uma chamada ao modelo multimodal por vídeo: frames + transcrição -> AnaliseVideo (JSON validado)."""
import base64
import json
from pathlib import Path

from .config import MODELO, PRECOS
from .ficha import AnaliseVideo

SISTEMA = """Você analisa vídeos curtos do TikTok para descobrir por que eles prendem a atenção.
Recebe frames com o instante (em segundos), a transcrição com tempos, a legenda e medidas calculadas por código.

Regras:
- Descreva só o que os frames e a transcrição mostram. Quando algo não puder ser visto (ex.: som em alta sem fala), diga em `limitacoes` e reduza `confianca`.
- `gancho.fala` e `gancho.texto_na_tela` são literais, copiados do que aparece nos 3 primeiros segundos.
- As etapas da estrutura cobrem o vídeo inteiro em ordem, com tempos coerentes com a duração.
- `por_que_funciona` traz hipóteses ligadas a traços observáveis, não elogios genéricos.
- `padroes_reutilizaveis` descreve estruturas aplicáveis a outros temas, nunca o texto ou as cenas do vídeo.
- Escreva em português do Brasil."""


def _imagem(caminho: str) -> dict:
    dados = base64.standard_b64encode(Path(caminho).read_bytes()).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": dados}}


def montar_conteudo(video: dict, midia: dict, medidas: dict) -> list[dict]:
    conteudo: list[dict] = []
    for f in midia["frames"]:
        conteudo.append({"type": "text", "text": f"Frame em t={f['t']:.2f}s"})
        conteudo.append(_imagem(f["arquivo"]))
    transcricao = "\n".join(f"[{s['inicio']:.1f}-{s['fim']:.1f}] {s['texto']}" for s in midia["transcricao"]) or "(sem fala detectada)"
    contexto = {
        "legenda": video.get("legenda"),
        "nicho": video.get("nicho"),
        "medidas_calculadas": medidas,
        "cortes_de_cena_s": midia["cortes"],
    }
    conteudo.append({"type": "text", "text": (
        f"Contexto:\n{json.dumps(contexto, ensure_ascii=False, indent=1)}\n\n"
        f"Transcrição:\n{transcricao}\n\nPreencha a ficha de análise deste vídeo."
    )})
    return conteudo


def custo(modelo: str, tin: int, tout: int) -> float:
    pin, pout = PRECOS.get(modelo, PRECOS["claude-opus-5-5"])
    return round(tin / 1e6 * pin + tout / 1e6 * pout, 5)


def analisar(video: dict, midia: dict, medidas: dict, modelo: str = MODELO) -> tuple[AnaliseVideo, dict]:
    import anthropic

    client = anthropic.Anthropic()
    resp = client.beta.messages.create(
        model=modelo,
        max_tokens=16000,
        system=SISTEMA,
        thinking={"type": "adaptive"},
        output_config={
            "effort": "medium",
            "format": {"type": "json_schema", "schema": AnaliseVideo.model_json_schema()},
        },
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": montar_conteudo(video, midia, medidas)}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Modelo recusou a análise: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Resposta cortada por max_tokens.")
    texto = next(b.text for b in resp.content if b.type == "text")
    analise = AnaliseVideo.model_validate_json(texto)
    tin = resp.usage.input_tokens + (resp.usage.cache_read_input_tokens or 0) + (resp.usage.cache_creation_input_tokens or 0)
    tout = resp.usage.output_tokens
    return analise, {"modelo": resp.model, "tokens_entrada": tin, "tokens_saida": tout, "custo_usd": custo(resp.model, tin, tout)}
