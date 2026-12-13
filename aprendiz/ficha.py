"""Formato da ficha JSON de cada vídeo.

Dois blocos:
- `medidas`: números calculados por código (duração, cortes, ritmo). Não vêm do modelo.
- `analise`: interpretação do modelo multimodal, validada por este schema.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


TipoGancho = Literal[
    "pergunta", "afirmacao_polemica", "promessa_resultado", "curiosidade_aberta",
    "antes_e_depois", "erro_comum", "lista_numerada", "historia_pessoal",
    "demonstracao_visual", "tendencia_ou_meme", "outro",
]


class Gancho(_Base):
    fala: str = Field(description="O que é dito nos 3 primeiros segundos, literal. Vazio se não há fala.")
    texto_na_tela: str = Field(description="Texto sobreposto nos 3 primeiros segundos, literal. Vazio se não há.")
    visual: str = Field(description="O que se vê nos 3 primeiros segundos, em uma frase.")
    tipo: TipoGancho
    por_que_prende: str = Field(description="Hipótese curta de por que o gancho segura a atenção.")


class Etapa(_Base):
    inicio_s: float
    fim_s: float
    funcao: Literal["gancho", "contexto", "desenvolvimento", "virada", "prova", "payoff", "cta", "outro"]
    resumo: str


class Estrutura(_Base):
    formato: Literal[
        "tutorial", "lista", "historia", "opiniao", "reacao", "antes_depois",
        "pov_esquete", "bastidores", "review", "desafio_trend", "outro",
    ]
    etapas: list[Etapa]
    tem_payoff_no_final: bool
    loop: bool = Field(description="O final emenda com o início, incentivando rever?")


class TextoNaTela(_Base):
    presente: bool
    uso: Literal["nenhum", "legenda_da_fala", "titulo_fixo", "frases_chave", "misto"]
    observacao: str


class Audio(_Base):
    tipo: Literal["fala_direta", "voz_off", "musica", "som_em_alta", "fala_e_musica", "sem_audio"]
    musica_ou_som: str = Field(description="Nome da música/som, se identificável pela legenda ou pelo contexto; senão vazio.")
    tom_da_fala: str = Field(description="Ex.: enérgico, calmo, irônico, urgente. Vazio se não há fala.")


class AnaliseVideo(_Base):
    tema: str
    publico_alvo: str
    gancho: Gancho
    estrutura: Estrutura
    texto_na_tela: TextoNaTela
    audio: Audio
    enquadramento: str = Field(description="Ex.: rosto em close falando para a câmera, mãos em cena, tela gravada.")
    emocao_principal: str
    cta: str = Field(description="Chamada para ação explícita, literal. Vazio se não há.")
    por_que_funciona: list[str] = Field(description="2 a 4 hipóteses ligadas a traços observáveis do vídeo.")
    padroes_reutilizaveis: list[str] = Field(description="Padrões de estrutura (não de conteúdo) que poderiam ser reaplicados.")
    confianca: Literal["alta", "media", "baixa"]
    limitacoes: str = Field(description="O que não deu para avaliar com frames e transcrição.")


class Medidas(_Base):
    duracao_s: float
    cortes_total: int
    cortes_por_minuto: float
    duracao_media_plano_s: float
    primeiro_corte_s: float | None
    palavras_por_minuto: float | None
    tem_fala: bool


class Metricas(_Base):
    views: int | None = None
    likes: int | None = None
    comentarios: int | None = None
    compartilhamentos: int | None = None


class Desempenho(_Base):
    """Calculado por código a partir das métricas (aprendiz/engajamento.py)."""
    views: int
    taxa_engajamento: float = Field(description="(likes + comentários + compartilhamentos) / views")
    taxa_likes: float
    taxa_comentarios: float
    taxa_compartilhamentos: float
    idade_dias: float | None
    views_por_dia: int | None
    pontuacao: float = Field(description="0-100: 60% views (escala log, 100 mil a 10 mi) + 40% engajamento (0 a 20%)")


class Ficha(_Base):
    video_id: str
    url: str
    nicho: str | None = Field(description="Nicho principal (apelido do nichos.json)")
    nichos: list[str] = Field(default_factory=list, description="Todos os nichos do vídeo")
    metricas: Metricas
    desempenho: Desempenho | None = None
    medidas: Medidas
    analise: AnaliseVideo
