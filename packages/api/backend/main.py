import logging
import time

import redis
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from backend.routers import auth, redacoes
from shared.config import settings
from shared.models import Base, SessionLocal, engine

logger = logging.getLogger(__name__)

# Create tables on startup
Base.metadata.create_all(bind=engine)

app = FastAPI(title="API de Correção de Redação ENEM", version="1.0.0")


# Middleware de Log e Proteção
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.time()
    try:
        response = await call_next(request)
        duration = time.time() - start_time
        logger.info(
            "%s %s - Status: %s - Duração: %.4fs",
            request.method,
            request.url.path,
            response.status_code,
            duration,
        )
        return response
    except Exception:
        logger.exception("Erro interno não tratado em %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Erro interno no servidor"},
        )


allowed_origins = [
    origin.strip()
    for origin in settings.ALLOWED_ORIGINS.split(",")
    if origin.strip()
] or ["*"]

# Colocamos o middleware de CORS ANTES dos routers para garantir os headers
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Rotas
app.include_router(auth.router)
app.include_router(redacoes.router)


@app.get("/", summary="Endpoint raiz da API")
def read_root():
    return {"message": "API de Correção de Redações do ENEM no ar!"}


@app.get("/health", summary="Verificação de saúde da API, banco e Redis")
def health_check():
    db_ok = False
    redis_ok = False

    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        logger.exception("Healthcheck falhou ao consultar banco de dados")
    finally:
        db.close()

    redis_client = None
    try:
        redis_client = redis.from_url(settings.CELERY_BROKER_URL)
        redis_client.ping()
        redis_ok = True
    except Exception:
        logger.exception("Healthcheck falhou ao conectar no Redis")
    finally:
        if redis_client is not None:
            redis_client.close()

    status_code = 200 if (db_ok and redis_ok) else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ok" if status_code == 200 else "unhealthy",
            "database": "ok" if db_ok else "error",
            "redis": "ok" if redis_ok else "error",
        },
    )
