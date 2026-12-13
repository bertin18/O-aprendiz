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
| Análise | Claude Haiku 5.5 (1 pedido por vídeo, em lote pela Batch API, saída em JSON validada) | bloco `analise` da ficha |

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
python -m aprendiz analisar --batch   # o restante, em lote (metade do preço)
python -m aprendiz analisar --batch   # rode de novo mais tarde para receber as fichas

# 4. Revise
python -m aprendiz exportar        # dados/revisao.html (página visual) + CSV + JSON
python -m aprendiz revisar <id> ok    # ou erro
python -m aprendiz status          # acerto da revisão; meta da fase 1: 80%
```

## Foco em vídeos de alto desempenho

O aprendiz só analisa vídeos com **muita visualização e muito engajamento**, do mais forte para o mais fraco. Os números vêm de `aprendiz/engajamento.py` e entram na ficha (bloco `desempenho`) e no contexto do modelo:

- **taxa de engajamento** = (likes + comentários + compartilhamentos) / views, e as taxas de cada um;
- **views por dia** desde a publicação;
- **pontuação 0–100**: 60% views (escala log, 100 mil = 0, 10 milhões = 100) + 40% engajamento (0% a 20%).

Filtro padrão: **580 mil views** e **5% de engajamento** (`APRENDIZ_MIN_VIEWS` e `APRENDIZ_MIN_ENGAJAMENTO` no `.env`). O corte de views veio da revisão de dez/2026: os 7 vídeos marcados como `erro` tinham todos menos de 570 mil views, e os 13 `ok` tinham 583 mil ou mais. O engajamento não separou os dois grupos (os `erro` tinham até taxa mediana maior), por isso ele entra só como piso contra views sem reação.

- `processar`, `analisar` e `rodar` pulam os vídeos abaixo do filtro e listam o motivo em `ignorados_baixo_desempenho`. Use `--todos` para analisar mesmo assim, ou `--min-views` / `--min-engajamento` para mudar o corte numa execução.
- `adicionar` mostra a pontuação e se o vídeo entra na análise.
- `ferramentas/ranquear_candidatos.py` aplica o mesmo filtro e ordena os candidatos pela pontuação.
- `calibrar` compara as métricas dos vídeos revisados como `ok` e `erro` e sugere um novo mínimo de views. Rode depois de cada revisão:

```bash
python -m aprendiz revisar --arquivo revisoes.csv
python -m aprendiz calibrar
```

## Análise em lote (Batch API)

`analisar --batch` manda os vídeos pendentes num lote da Message Batches API: **metade do preço**, com resposta em até 24 h (em geral menos de 1 h). Cada execução primeiro recebe os lotes que terminaram, salva as fichas e só então envia os vídeos que ainda faltam. Vídeos que já estão num lote aberto não são enviados de novo, e os que falharam voltam para a fila na próxima execução.

- `analisar --batch --esperar` espera os lotes terminarem (checa a cada minuto) e já salva as fichas.
- Lotes acima de 200 MB são divididos sozinhos (o limite da API é 256 MB).
- `status` mostra os lotes ainda abertos.
- Sem `--batch`, a análise é na hora, pelo preço cheio. Use para testes e vídeos urgentes.

Custo estimado com Haiku 5.5 em lote: ~US$0,002 por vídeo (~US$1 para 500 vídeos). Para reanalisar os vídeos mais importantes com o Opus: `analisar --refazer --modelo claude-opus-5-5 --limite 20`.

Critério para avançar à fase 2: fichas corretas em pelo menos 80% da revisão manual.

## Cache de prompt

As instruções fixas da análise vão com `cache_control`. Quando há acerto de cache, essa parte é cobrada a cerca de 5% do preço de entrada (escrita no cache custa 1,25x). O custo registrado em `fichas.custo_usd` já separa entrada normal, escrita e leitura de cache, e o retorno de `analisar` mostra `tokens_cache_lidos`. Se esse número ficar em zero, o prefixo está abaixo do mínimo cacheável e nada muda no custo.

## Fase 3: padrões

```bash
python -m aprendiz padroes                 # todos os vídeos com ficha e views
python -m aprendiz padroes --dias 60       # só os últimos 60 dias, como o plano sugere
python -m aprendiz padroes --nicho games
```

Divide os vídeos na mediana de views e compara os dois grupos. Para traços de categoria (tipo de gancho, formato, áudio, texto na tela, payoff, loop, fala) mostra a fatia em cada grupo e a diferença em pontos percentuais. Para números (duração, cortes por minuto, duração do plano, primeiro corte, palavras por minuto) mostra medianas, intervalo interquartil e o efeito (rank-biserial, de -1 a 1). Os p-valores passam por correção de Bonferroni, e `destaques` lista só o que sobra depois dela. A saída traz avisos: associação não é causa, e o tamanho da conta pesa nas views.

## Configuração (.env)

- `APRENDIZ_MODELO`: modelo da análise (padrão `claude-haiku-5-5`, o mais barato). Se o acerto da revisão ficar baixo, compare com `claude-sonnet-5-5` ou `claude-opus-5-5`.
- `APRENDIZ_WHISPER`: `tiny`, `base`, `small` (padrão) ou `medium`. Maior é mais preciso e mais lento.
- `APRENDIZ_DADOS`: pasta dos dados (padrão `./dados`).
- `APRENDIZ_MIN_VIEWS`: mínimo de views para entrar na análise (padrão `580000`).
- `APRENDIZ_MIN_ENGAJAMENTO`: mínimo de (likes + comentários + compartilhamentos) / views (padrão `0.05`).

## Limites

- Vídeos acima de 90 s são recusados (limite de custo do plano).
- Os vídeos baixados ficam só na sua máquina: não republique. Para a fase 2, dá para apagar `dados/midia` e manter só fichas e métricas.
- O TikTok restringe coleta automática nos termos de uso. Na fase 1, a lista de links é manual.
- Sons em alta sem fala não são "ouvidos" pelo modelo; a ficha registra isso em `limitacoes`.

## Compatibilidade com orquestrador

Cada comando é de terminal com saída JSON, o estado vive no SQLite, rodar duas vezes não duplica dados e o custo por vídeo fica registrado na tabela `fichas`.
