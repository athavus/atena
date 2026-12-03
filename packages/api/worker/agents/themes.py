import logging
from typing import Any

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field

from .providers import llm_router

logger = logging.getLogger(__name__)


class SugestaoTema(BaseModel):
    tema: str = Field(description="Um tema inédito no formato ENEM (problema social brasileiro).")
    textos_motivadores: list[str] = Field(
        description="Uma lista de 3 a 4 parágrafos curtos com fatos, dados ou reflexões sobre o tema."
    )


PROMPT_SUGESTAO_TEMA = ChatPromptTemplate.from_template("""
Você é um especialista em criação de propostas de redação no estilo ENEM.
Sua tarefa é gerar um tema inédito e relevante focado em desafios da sociedade brasileira contemporânea.

=== REQUISITOS DO TEMA ===
1. Deve seguir o padrão "A democratização de...", "O desafio de...", "Caminhos para combater...", etc.
2. Deve ser um problema social, político, cultural ou ambiental do Brasil.
3. Deve ser inédito e não repetitivo (evite temas batidos como 'Lixo Eletrônico' ou 'Doação de Órgãos').

=== REQUISITOS DOS TEXTOS MOTIVADORES ===
1. Forneça de 3 a 4 parágrafos curtos.
2. Inclua pelo menos um dado estatístico (pode ser verossímil/realista mas não precisa ser real, apenas coerente com o problema).
3. Inclua uma reflexão social ou referência a um conceito sociológico.

=== SAÍDA ===
Retorne estritamente um JSON com:
- "tema": string.
- "textos_motivadores": lista de strings.
""")


async def gerar_sugestao_tema_async() -> dict[str, Any]:
    """
    Gera um tema e textos motivadores usando o roteador resiliente de LLMs.
    """
    resultado = await llm_router.ainvoke_structured(
        PROMPT_SUGESTAO_TEMA,
        SugestaoTema,
        {},
        temperature=0.8,
    )
    return resultado.model_dump()
