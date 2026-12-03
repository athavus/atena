import asyncio
import logging

from agents.core import (
    executar_banca_especialistas_async,
    executar_reranking_enem_async,
)
from agents.rag import buscar_contexto_rag
from banca.rules import _criar_resultado_anulado, get_banca
from celery_app import celery_app
from sqlalchemy.orm import Session

from shared.config import settings
from shared.models import Redacao, SessionLocal

logger = logging.getLogger(__name__)


async def _fluxo_correcao_async(
    redacao_id: int,
    correcao_1_json: str | None = None,
    correcao_2_json: str | None = None,
    correcao_supervisor_json: str | None = None,
):
    from shared.schemas import RedacaoStatusEnum

    db: Session = SessionLocal()
    redacao = None
    banca = get_banca("enem")
    try:
        redacao = db.query(Redacao).filter(Redacao.id == redacao_id).first()
        if not redacao:
            logger.error("Redação com ID %s não encontrada.", redacao_id)
            return

        logger.info("Iniciando correção da redação ID: %s", redacao_id)
        redacao.status = RedacaoStatusEnum.PROCESSANDO
        db.commit()

        # Estágio 0: Check determinístico (0 tokens)
        motivo_det = banca.verificar_anulacao_deterministica(redacao.texto_redacao)
        if motivo_det:
            redacao.resultado_json = _criar_resultado_anulado(motivo_det)
            redacao.status = RedacaoStatusEnum.CONCLUIDO
            db.commit()
            logger.info("Redação ID %s anulada deterministicamente: %s", redacao_id, motivo_det)
            return

        # Estágio 1: 5 Especialistas (C1..C5) + busca RAG pgvector (em paralelo)
        especialistas, rag_context = await asyncio.gather(
            executar_banca_especialistas_async(redacao.texto_redacao, redacao.tema),
            asyncio.to_thread(buscar_contexto_rag, db, redacao.tema, redacao.texto_redacao),
        )
        avaliacao_especialistas = {
            "competencias": especialistas,
            "nota_final": sum(c["nota"] for c in especialistas),
            "id_corretor": "Especialistas C1-C5",
        }

        # Extrai flags críticas de C2 e C5 para travas determinísticas
        comp_c2 = next((c for c in especialistas if c["competencia"] == 2), {})
        comp_c5 = next((c for c in especialistas if c["competencia"] == 5), {})
        triagem = {
            "fuga_total_tema": bool(comp_c2.get("fuga_total_tema")),
            "nao_dissertativo": bool(comp_c2.get("nao_dissertativo")),
            "violacao_direitos_humanos": bool(comp_c5.get("violacao_direitos_humanos")),
        }

        # Estágio 2: Reranker / Calibrador Ordinal ENEM com âncoras RAG (1 chamada)
        reranked = await executar_reranking_enem_async(
            redacao.texto_redacao, redacao.tema, especialistas, rag_context=rag_context
        )

        # Estágio 3: Consolidação em 2 corretores (Especialistas C1-C5 + Reranker Pairwise RAG)
        # Média em múltiplos de 20 conforme espelho oficial do ENEM + calibração ordinal C1-C4
        resultado_final = banca.consolidar(
            avaliacao_especialistas,
            reranked,
            triagem,
            calibrar_escala=settings.ENABLE_ORDINAL_CALIBRATION,
        )
        resultado_final["fonte_resultado"] = "Banca ENEM (5 Especialistas + Reranker Pairwise RAG)"

        redacao.resultado_json = resultado_final
        redacao.status = RedacaoStatusEnum.CONCLUIDO
        db.commit()
        logger.info("Correção da redação ID: %s finalizada com sucesso.", redacao_id)

    except Exception:
        db.rollback()
        logger.exception("Erro fatal na Task ao corrigir redação ID %s", redacao_id)
        if redacao:
            redacao.status = RedacaoStatusEnum.ERRO
            try:
                db.commit()
            except Exception:
                logger.exception("Falha ao persistir status de erro para redação ID %s.", redacao_id)
    finally:
        db.close()


@celery_app.task(name="correct_essay", bind=True)
def correct_essay(
    self,
    redacao_id: int,
    correcao_1_json: str | None = None,
    correcao_2_json: str | None = None,
    correcao_supervisor_json: str | None = None,
):
    """Ponto de entrada orquestrado para a tarefa de correção em background."""
    asyncio.run(
        _fluxo_correcao_async(
            redacao_id,
            correcao_1_json,
            correcao_2_json,
            correcao_supervisor_json,
        )
    )
