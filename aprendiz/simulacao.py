"""Ficha falsa para testar o pipeline sem gastar com o modelo."""
from .ficha import AnaliseVideo


def analise_falsa(medidas: dict) -> AnaliseVideo:
    d = medidas["duracao_s"]
    return AnaliseVideo.model_validate({
        "tema": "(simulado)", "publico_alvo": "(simulado)",
        "gancho": {"fala": "", "texto_na_tela": "", "visual": "(simulado)", "tipo": "outro", "por_que_prende": "(simulado)"},
        "estrutura": {"formato": "outro", "tem_payoff_no_final": False, "loop": False,
                      "etapas": [{"inicio_s": 0, "fim_s": min(3, d), "funcao": "gancho", "resumo": "(simulado)"},
                                 {"inicio_s": min(3, d), "fim_s": d, "funcao": "desenvolvimento", "resumo": "(simulado)"}]},
        "texto_na_tela": {"presente": False, "uso": "nenhum", "observacao": ""},
        "audio": {"tipo": "sem_audio", "musica_ou_som": "", "tom_da_fala": ""},
        "enquadramento": "(simulado)", "emocao_principal": "(simulado)", "cta": "",
        "por_que_funciona": ["(simulado)"], "padroes_reutilizaveis": ["(simulado)"],
        "confianca": "baixa", "limitacoes": "Ficha simulada: nenhum modelo foi chamado.",
    })
