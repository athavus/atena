
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

# [OCR DESATIVADO] from fastapi import File, UploadFile
from sqlalchemy.orm import Session

from backend.celery_app import celery_app
from backend.core.database import get_db
from backend.routers.auth import get_current_user
from shared import models, schemas
from shared.schemas import RedacaoStatusEnum

# [OCR DESATIVADO] from worker.agents.ocr import extrair_texto_da_imagem_async
from worker.agents.providers import AllProvidersUnavailableError
from worker.agents.themes import gerar_sugestao_tema_async

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/redacoes",
    tags=["Redacoes"],
)

# [OCR DESATIVADO - feature não entrará nesta release]
# ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
# MAX_UPLOAD_BYTES = 5 * 1024 * 1024

DbSession = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[models.User, Depends(get_current_user)]

# [OCR DESATIVADO - feature não entrará nesta release]
# @router.post("/extract-text")
# async def extrair_texto(
#     file: Annotated[UploadFile, File(...)],
#     current_user: CurrentUser,
# ):
#     """
#     Recebe uma foto de redação e retorna o texto transcrito via IA.
#     """
#     if file.content_type not in ALLOWED_IMAGE_TYPES:
#         raise HTTPException(
#             status_code=status.HTTP_400_BAD_REQUEST,
#             detail="Formato de imagem inválido. Utilize JPEG, PNG ou WEBP.",
#         )
#
#     image_content = await file.read(MAX_UPLOAD_BYTES + 1)
#     if len(image_content) > MAX_UPLOAD_BYTES:
#         raise HTTPException(
#             status_code=413,
#             detail="Arquivo excede o limite máximo de 5 MB.",
#         )
#
#     try:
#         texto = await extrair_texto_da_imagem_async(
#             image_content,
#             mime_type=file.content_type or "image/jpeg",
#         )
#         return {"texto": texto}
#     except ValueError as ve:
#         raise HTTPException(status_code=400, detail=str(ve))
#     except (AllProvidersUnavailableError, RuntimeError, TimeoutError, OSError):
#         logger.exception("Erro ao processar imagem no OCR")
#         raise HTTPException(
#             status_code=500,
#             detail="Erro ao processar imagem.",
#         )


@router.get("/sugestao-tema")
async def obter_sugestao_tema():
    """
    Gera um tema inédito e textos motivadores via IA.
    """
    try:
        return await gerar_sugestao_tema_async()
    except (AllProvidersUnavailableError, ValueError, RuntimeError, TimeoutError, OSError):
        logger.exception("Erro ao gerar sugestão de tema")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao gerar tema.",
        )


@router.post(
    "/",
    response_model=schemas.RedacaoStatus,
    status_code=202,
    summary="Submeter uma redação para correção",
)
def criar_correcao(
    redacao: schemas.RedacaoCreate,
    db: DbSession,
    current_user: CurrentUser,
):
    from datetime import datetime, timedelta, timezone

    
    # Verificar limite diário de 5 redações
    hoje = datetime.now(timezone.utc).date()
    amanha = hoje + timedelta(days=1)
    
    redacoes_hoje = db.query(models.Redacao).filter(
        models.Redacao.user_id == current_user.id,
        models.Redacao.criado_em >= hoje,
        models.Redacao.criado_em < amanha
    ).count()
    
    if redacoes_hoje >= 5:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Você atingiu o limite de 5 redações por dia. Tente novamente amanhã!"
        )
    
    db_redacao = models.Redacao(
        tema=redacao.tema, 
        texto_redacao=redacao.texto_redacao, 
        status=RedacaoStatusEnum.PENDENTE,
        user_id=current_user.id
    )
    db.add(db_redacao)
    db.commit()
    db.refresh(db_redacao)

    celery_app.send_task("correct_essay", args=[db_redacao.id])

    return {
        "id": db_redacao.id,
        "status": RedacaoStatusEnum.PENDENTE,
        "message": f"Sua redação foi recebida e está na fila para correção. ({redacoes_hoje + 1}/5 redações hoje)",
    }


@router.get(
    "/",
    response_model=list[schemas.RedacaoResult],
    summary="Listar todas as redações do usuário logado",
)
def listar_minhas_redacoes(
    db: DbSession,
    current_user: CurrentUser,
):
    return db.query(models.Redacao).filter(models.Redacao.user_id == current_user.id).all()


@router.get("/{redacao_id}", response_model=schemas.RedacaoResult)
def read_redacao(
    redacao_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    redacao = (
        db.query(models.Redacao)
        .filter(
            models.Redacao.id == redacao_id, models.Redacao.user_id == current_user.id
        )
        .first()
    )
    if redacao is None:
        raise HTTPException(status_code=404, detail="Redação não encontrada")
    return redacao


@router.delete("/{redacao_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_redacao(
    redacao_id: int,
    db: DbSession,
    current_user: CurrentUser,
):
    redacao = (
        db.query(models.Redacao)
        .filter(
            models.Redacao.id == redacao_id, models.Redacao.user_id == current_user.id
        )
        .first()
    )
    if redacao is None:
        raise HTTPException(status_code=404, detail="Redação não encontrada")
    
    db.delete(redacao)
    db.commit()
