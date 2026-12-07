# Plano: agente que aprende com vídeos virais

Dec 6, 2026 · @Gabriel

## Objetivo e escopo

O agente assiste a vídeos em alta do TikTok no seu nicho, descobre por que eles funcionam e usa esse padrão para propor roteiros novos.

O nicho ainda está em aberto. A v1 funciona para qualquer nicho; a escolha final entra na fase 2, depois de comparar candidatos no Creative Center do TikTok.

**Dentro do escopo (v1)**

- Coletar 200–500 vídeos em alta por nicho, com métricas públicas (views, likes, comentários, compartilhamentos).
- Analisar cada vídeo: gancho dos 3 primeiros segundos, estrutura do roteiro, ritmo de cortes, texto na tela, áudio e duração.
- Manter uma base de padrões ligada ao desempenho, atualizada toda semana.
- Gerar roteiros e ganchos novos com base nessa base, para você revisar.

**Fora do escopo (v1)**

- Publicar automaticamente nas redes.
- Editar ou renderizar o vídeo final.
- Treinar ou ajustar um modelo próprio: o "aprendizado" é uma base de conhecimento consultada pelo agente.

**Métrica de sucesso:** em 30 dias, pelo menos 3 dos 10 roteiros gerados superam a mediana de views dos seus últimos 10 vídeos.

## Arquitetura

&#91;embedded content: arquitetura · 4 etapas e 1 ciclo de retorno\]

Quatro etapas em sequência, com um ciclo de retorno: o desempenho dos seus próprios posts volta para a base e ajusta os padrões que o agente usa.

**Decisão: um agente orquestrador na v1.** Coleta, download, frames e transcrição são scripts em código. O modelo entra em dois pontos: uma chamada de análise por vídeo (gera a ficha JSON, em paralelo) e um agente de geração que consulta a base de padrões.

Passar a vários agentes só se: (1) a base de fichas ficar grande demais para um contexto, aí um subagente por nicho ou lote resume os padrões; (2) quisermos um agente crítico que revisa os roteiros antes da sua revisão; (3) surgirem tarefas independentes, como monitorar tendências todo dia e gerar roteiros sob demanda.

## Stack sugerida

Comece com peças simples e baratas; troque por algo mais robusto só quando a v1 provar valor. Os nomes abaixo são sugestões, não requisitos.

| Camada | Opção inicial | Alternativa |
| --- | --- | --- |
| Descoberta de vídeos | Creative Center do TikTok (hashtags, músicas e vídeos em alta) + lista manual de contas | Provedor de dados pago de TikTok |
| Download | yt-dlp (uso pessoal, vídeos públicos) | Link + metadados apenas, sem baixar |
| Transcrição de áudio | Whisper | API de transcrição na nuvem |
| Extração de frames e cortes | FFmpeg + PySceneDetect | Análise direta de vídeo por modelo multimodal |
| Análise do vídeo | Modelo multimodal (Claude ou Gemini) com saída em JSON | Modelo local de visão |
| Armazenamento | SQLite + pasta de arquivos | Postgres + S3 |
| Base de padrões | Tabela de padrões + busca por embeddings (RAG) | Banco vetorial dedicado |
| Orquestração | Script Python agendado (cron) | Agente com SDK + fila de tarefas |
| Interface | Planilha ou painel simples | App web com revisão de roteiros |

**Bibliotecas de apoio (Python):** `httpx` (requisições), `pydantic` (validar as fichas JSON), `opencv-python` (frames), `sqlite-vec` ou `chromadb` (busca por similaridade), `pandas` (análise de desempenho), `APScheduler` ou cron (agendamento) e `tenacity` (novas tentativas em falhas de rede).

## Roadmap em fases

Quatro fases, cada uma com uma entrega que você consegue testar antes de seguir. Os prazos assumem 1 pessoa em meio período.

| Fase | Prazo | Entrega | Critério para avançar |
| --- | --- | --- | --- |
| 1. Prova de conceito | Semana 1–2 | Script que analisa 20 vídeos e gera uma ficha JSON por vídeo | Fichas corretas em pelo menos 80% de uma revisão manual |
| 2. Coleta e base | Semana 3–4 | Coleta semanal de 200+ vídeos do nicho com métricas, em banco de dados | Dados limpos e métricas ligadas a cada vídeo |
| 3. Aprendizado de padrões | Semana 5–6 | Relatório de padrões: ganchos, estruturas e durações que mais se repetem nos vídeos acima da mediana | Padrões que você reconhece como plausíveis no seu nicho |
| 4. Geração e teste | Semana 7–8 | Agente que propõe 10 roteiros por semana a partir da base | 3 de 10 roteiros publicados superam a mediana de views |

Depois da fase 4: ciclo semanal de coleta, análise e teste; os resultados dos seus próprios posts voltam para a base e refinam os padrões.

## Riscos, limites das plataformas e custos

O maior risco é o acesso aos dados: o TikTok restringe coleta automática nos termos de uso, e a Research API oficial é só para pesquisadores aprovados, sem fins lucrativos. Confirme os termos vigentes antes de automatizar a coleta.

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| Bloqueio ou termos do TikTok restringindo coleta automática | A coleta para de funcionar | Usar o Creative Center, um provedor de dados ou lista curta e manual |
| Direitos autorais dos vídeos baixados | Problema legal se redistribuídos | Guardar só metadados e análises, não republicar os vídeos |
| Correlação confundida com causa | O agente copia traços que não explicam o sucesso | Comparar sempre com vídeos fracos do mesmo nicho e testar com posts reais |
| Padrões que envelhecem rápido | A base fica desatualizada | Dar peso maior aos últimos 30–60 dias e reavaliar toda semana |
| Gerar conteúdo genérico ou cópia | Posts sem identidade, risco de plágio | Usar padrões de estrutura, nunca texto ou cenas; revisar tudo antes de postar |
| Custo de análise de vídeo | Gasto cresce com o volume | Amostrar frames, limitar a vídeos abaixo de 90 segundos, medir custo por vídeo na fase 1 |

**Custo:** estime o valor por vídeo analisado na fase 1 e multiplique por 500 vídeos por semana. Só então decida o tamanho da coleta.

## Próximos passos e decisões em aberto

- [ ] Comparar 3 a 5 nichos candidatos no Creative Center do TikTok e escolher um
- [ ] Escolher 20 vídeos em alta do nicho para a prova de conceito
- [ ] Decidir a fonte de dados: Creative Center, provedor pago ou coleta manual
- [ ] Definir o orçamento mensal para modelos e dados
- [ ] Decidir quem revisa os roteiros antes de postar e com que frequência
- [ ] Confirmar se o objetivo é uso próprio ou um produto para outras pessoas, o que muda os limites legais

## Compatibilidade com orquestrador (Paperclip)

O plano prevê integrar o agente ao [Paperclip](https://github.com/paperclipai/paperclip), plataforma open-source que organiza agentes com tarefas, orçamento por agente, agendamento por heartbeat e logs de auditoria. A compatibilidade ainda não foi testada: a leitura se baseia na descrição pública do projeto.

Para facilitar a integração futura, a v1 segue estas regras:

- [ ] Cada etapa (coletar, analisar, gerar) é um comando de terminal ou endpoint HTTP, com entrada e saída em JSON.
- [ ] Todo o estado fica no SQLite, sem depender de memória de conversa, para qualquer orquestrador retomar de onde parou.
- [ ] Cada etapa é repetível: rodar duas vezes não duplica dados.
- [ ] O custo por vídeo analisado é registrado, para alimentar o controle de orçamento.
- [ ] Antes da integração, conferir na documentação do Paperclip quais tipos de agente são aceitos.

Se a base crescer, a divisão em subagentes (análise, geração e revisão) fica natural dentro do Paperclip.

## Fontes

- [Sobre as Research Tools do TikTok](https://developers.tiktok.com/doc/about-research-api/)
- [Acesso às Research Tools](https://developers.tiktok.com/products/research-api)
