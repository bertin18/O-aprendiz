import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

DADOS = Path(os.getenv("APRENDIZ_DADOS", "./dados")).resolve()
DB_PATH = DADOS / "aprendiz.sqlite"
MIDIA = DADOS / "midia"
MODELO = os.getenv("APRENDIZ_MODELO", "claude-haiku-5-5")
WHISPER = os.getenv("APRENDIZ_WHISPER", "small")

# Nichos da pesquisa (catálogo em nichos.json). APRENDIZ_NICHOS escolhe os nichos padrão de todos os
# comandos, separados por vírgula (ex.: gta6,freefire); vazio = todos. --nicho na linha de comando vence.
NICHOS_ARQUIVO = Path(os.getenv("APRENDIZ_NICHOS_ARQUIVO", Path(__file__).resolve().parent.parent / "nichos.json"))
NICHOS_PADRAO = os.getenv("APRENDIZ_NICHOS", "")

# Filtro de desempenho: só entram na análise vídeos com muita visualização e engajamento.
# 580 mil views separou 100% dos acertos e erros na revisão de dez/2026 (rode `calibrar` para conferir).
# Engajamento = (likes + comentários + compartilhamentos) / views; 5% barra views compradas ou sem reação.
MIN_VIEWS = int(os.getenv("APRENDIZ_MIN_VIEWS", "580000"))
MIN_ENGAJAMENTO = float(os.getenv("APRENDIZ_MIN_ENGAJAMENTO", "0.05"))

# Limites de custo definidos no plano
DURACAO_MAX_S = 90
FRAMES_GANCHO = 4          # frames nos 3 primeiros segundos
FRAMES_MAX = 16            # teto de frames enviados ao modelo
LARGURA_FRAME = 512        # px; frames menores custam menos tokens

# Preço por milhão de tokens (entrada, saída, leitura de cache) em USD, sem desconto. Confira a tabela oficial.
# Escrita de cache custa 1,25x a entrada. No lote (Batch API) tudo custa a metade; analise.custo aplica.
PRECOS = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}
