import asyncio
import json
import logging
import re
from typing import Any

from shared.config import settings
from shared.schemas import AvaliacaoBancaCompleta, AvaliacaoEspecialista

from .prompts import PROMPT_RERANKER_ENEM, PROMPTS_POR_COMPETENCIA
from .providers import llm_router

logger = logging.getLogger(__name__)

# Temperaturas individuais por competência (calibradas pela natureza cognitiva de cada competência)
TEMPERATURAS_COMPETENCIA: dict[int, float] = {
    1: 0.0,   # C1 (Norma Culta): determinística
    2: 0.05,  # C2 (Tema e Repertório): leve flexibilidade semântica
    3: 0.05,  # C3 (Projeto de Texto e Argumentação): leve flexibilidade semântica
    4: 0.0,   # C4 (Coesão): determinística
    5: 0.0,   # C5 (Proposta de Intervenção): determinística
}
TEMP_RERANKER = 0.0  # Reranker/Calibrador: máxima estabilidade ordinal


async def executar_especialista_competencia_async(
    competencia: int,
    texto_redacao: str,
    tema: str,
    semaphore: asyncio.Semaphore | None = None,
) -> dict[str, Any]:
    """Avalia uma única competência com prompt cirúrgico e temperatura dedicada."""
    prompt = PROMPTS_POR_COMPETENCIA[competencia]
    temperatura = TEMPERATURAS_COMPETENCIA[competencia]

    async def _run() -> AvaliacaoEspecialista:
        return await llm_router.ainvoke_structured(
            prompt=prompt,
            schema=AvaliacaoEspecialista,
            payload={"tema": tema, "redacao": texto_redacao},
            temperature=temperatura,
        )

    if semaphore is not None:
        async with semaphore:
            resultado = await _run()
    else:
        resultado = await _run()

    data = resultado.model_dump()
    data["competencia"] = competencia
    # Trava determinística de Direitos Humanos na C5
    if competencia == 5 and data.get("violacao_direitos_humanos"):
        data["nota"] = 0
    return data


async def executar_banca_especialistas_async(
    texto_redacao: str,
    tema: str,
) -> list[dict[str, Any]]:
    """Dispara os 5 especialistas (C1..C5) em paralelo controlado por Semáforo."""
    semaphore = asyncio.Semaphore(max(1, settings.LLM_MAX_CONCURRENCY))
    resultados = await asyncio.gather(
        *(
            executar_especialista_competencia_async(comp, texto_redacao, tema, semaphore)
            for comp in range(1, 6)
        )
    )
    return sorted(resultados, key=lambda item: item["competencia"])


def _extrair_metricas_superficie(texto_redacao: str) -> dict[str, int | float]:
    """Extrai métricas objetivas de superfície (0ms) para reduzir compressão de escala."""
    paragrafos = [p.strip() for p in texto_redacao.splitlines() if p.strip()]
    palavras = re.findall(r"\b\w+\b", texto_redacao)
    n_palavras = len(palavras)
    n_paragrafos = len(paragrafos)
    return {
        "n_palavras": n_palavras,
        "n_paragrafos": n_paragrafos,
        "media_palavras_paragrafo": round(n_palavras / max(1, n_paragrafos), 1),
    }


async def executar_reranking_enem_async(
    texto_redacao: str,
    tema: str,
    especialistas: list[dict[str, Any]],
    rag_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reranker/Calibrador holístico: calibra C1..C5 contra a régua real do ENEM com RAG."""
    metricas_texto = _extrair_metricas_superficie(texto_redacao)
    rag_com_metricas: dict[str, Any] = (
        {**rag_context, "metricas_texto": metricas_texto}
        if rag_context
        else {"metricas_texto": metricas_texto}
    )
    rag_payload = json.dumps(rag_com_metricas, ensure_ascii=False)
    # Passa apenas evidências factuais (sem nota/justificativa/análise que vazam o número do especialista)
    # para eliminar 100% o Score Anchoring Bias no 2º corretor RAG
    evidencias_sem_nota = [
        {
            "competencia": esp.get("competencia"),
            "trechos_citados": esp.get("trechos_citados", []),
            "elementos_c5": esp.get("elementos_c5", []),
        }
        for esp in especialistas
    ]
    resultado = await llm_router.ainvoke_structured(
        prompt=PROMPT_RERANKER_ENEM,
        schema=AvaliacaoBancaCompleta,
        payload={
            "tema": tema,
            "redacao": texto_redacao,
            "especialistas_json": json.dumps(evidencias_sem_nota, ensure_ascii=False),
            "rag_context_json": rag_payload,
        },
        temperature=TEMP_RERANKER,
        model_override=settings.LLM_RERANKER_MODEL,
    )
    data = resultado.model_dump()
    data["competencias"].sort(key=lambda c: c["competencia"])

    # Trava determinística anti-varredura negativa: impede o Reranker de derrubar >=3 competências em bloco
    esp_by_c = {e["competencia"]: e["nota"] for e in especialistas}
    esp_total = sum(esp_by_c.values())
    dropped = [c for c in data["competencias"] if c["nota"] < esp_by_c.get(c["competencia"], c["nota"])]
    if esp_total >= 480 and len(dropped) >= 3:
        for comp in dropped:
            comp["nota"] = esp_by_c[comp["competencia"]]

    data["nota_final"] = sum(c["nota"] for c in data["competencias"])
    data["id_corretor"] = "Reranker ENEM"
    return data
