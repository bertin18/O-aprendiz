# O aprendiz · Fase 1 (prova de conceito)

Analisa vídeos do TikTok e gera uma **ficha JSON por vídeo**: gancho dos 3 primeiros segundos, estrutura do roteiro, ritmo de cortes, texto na tela, áudio, duração e hipóteses de por que funciona.

## Como funciona

| Etapa | Feita por | O que sai |
| --- | --- | --- |
| Métricas públicas | yt-dlp (sem baixar) | views, likes, comentários, compartilhamentos |
| Download | yt-dlp | `dados/midia/<id>/video.mp4` |
| Cortes de cena | PySceneDetect | instantes de cada corte, cortes por minuto |
| Frames | FFmpeg | 4 frames nos 3 s iniciais + 1 após cada corte (máx. 16, 512 px) |
| Transcrição | Whisper local (faster-whisper) | fala com tempos |
| Análise | Claude (1 chamada por vídeo, saída em JSON validada) | bloco `analise` da ficha |

Números (duração, cortes, palavras por minuto) são medidos por código, nunca estimados pelo modelo. Todo o estado fica em `dados/aprendiz.sqlite`, e cada comando pode rodar de novo sem duplicar nada.

## Instalação

Requer Python 3.10+ e FFmpeg (`brew install ffmpeg`, `winget install ffmpeg` ou `apt install ffmpeg`).

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
copy exemplo-env.txt .env   # (Linux/Mac: cp) e coloque sua ANTHROPIC_API_KEY no .env
```

A chave da API sai em https://platform.claude.com (Console, separado do claude.ai). Não cole a chave em chats.

## Roteiro da fase 1

```bash
# 1. Coloque 20 links de vídeos em alta do nicho em urls.txt
python -m aprendiz adicionar --arquivo urls.txt --nicho "seu nicho"

# 2. Teste o pipeline sem gastar com o modelo
python -m aprendiz processar
python -m aprendiz analisar --simular --limite 1

# 3. Analise de verdade (comece com 3 vídeos para medir o custo)
python -m aprendiz analisar --refazer --limite 3
python -m aprendiz status          # custo médio por vídeo e projeção para 500/semana
python -m aprendiz analisar        # o restante

# 4. Revise
python -m aprendiz exportar        # dados/fichas/*.json + dados/revisao_fase1.csv
python -m aprendiz revisar <id> ok    # ou erro
python -m aprendiz status          # acerto da revisão; meta da fase 1: 80%
```

Critério para avançar à fase 2: fichas corretas em pelo menos 80% da revisão manual.

## Configuração (.env)

- `APRENDIZ_MODELO`: modelo da análise (padrão `claude-opus-5-5`). Para baratear, teste `claude-sonnet-5-5` e compare o acerto.
- `APRENDIZ_WHISPER`: `tiny`, `base`, `small` (padrão) ou `medium`. Maior é mais preciso e mais lento.
- `APRENDIZ_DADOS`: pasta dos dados (padrão `./dados`).

## Limites

- Vídeos acima de 90 s são recusados (limite de custo do plano).
- Os vídeos baixados ficam só na sua máquina: não republique. Para a fase 2, dá para apagar `dados/midia` e manter só fichas e métricas.
- O TikTok restringe coleta automática nos termos de uso. Na fase 1, a lista de links é manual.
- Sons em alta sem fala não são "ouvidos" pelo modelo; a ficha registra isso em `limitacoes`.

## Compatibilidade com orquestrador

Cada comando é de terminal com saída JSON, o estado vive no SQLite, rodar duas vezes não duplica dados e o custo por vídeo fica registrado na tabela `fichas`.
