import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

EMBEDDING_MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMBEDDING_DIM = 384

_embedder_instance: Any = None


def _get_embedder() -> Any:
    """Lazy singleton do modelo ONNX multilingual-e5-small (~90 MB RAM, sem PyTorch)."""
    global _embedder_instance
    if _embedder_instance is None:
        from fastembed import TextEmbedding

        logger.info("Carregando modelo de embedding local %s...", EMBEDDING_MODEL_NAME)
        _embedder_instance = TextEmbedding(
            model_name=EMBEDDING_MODEL_NAME,
            cache_dir="/home/appuser/.cache/fastembed",
        )
    return _embedder_instance


def embed_texts(texts: list[str], is_query: bool = False) -> list[list[float]]:
    """Gera embeddings normalizados (384 dims) via fastembed ONNX local."""
    _ = is_query
    embedder = _get_embedder()
    truncated = [t[:3000] for t in texts]
    return [vec.tolist() for vec in embedder.embed(truncated)]


def format_vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


def ensure_essay_anchors_table(db: Session) -> None:
    """Cria extensão pgvector e tabela essay_anchors (idempotente)."""
    db.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    db.execute(
        text(
            f"""
            CREATE TABLE IF NOT EXISTS essay_anchors (
                id SERIAL PRIMARY KEY,
                tema TEXT NOT NULL,
                texto TEXT NOT NULL,
                c1 INTEGER NOT NULL,
                c2 INTEGER NOT NULL,
                c3 INTEGER NOT NULL,
                c4 INTEGER NOT NULL,
                c5 INTEGER NOT NULL,
                score INTEGER NOT NULL,
                embedding vector({EMBEDDING_DIM}) NOT NULL
            )
            """
        )
    )
    db.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS idx_essay_anchors_embedding_hnsw
            ON essay_anchors USING hnsw (embedding vector_cosine_ops)
            """
        )
    )
    db.commit()


def _round_20(val: float) -> int:
    return int(round(val / 20.0) * 20)


def buscar_contexto_rag(
    db: Session,
    tema: str,
    texto: str,
    k_neighbors: int = 15,
) -> dict[str, Any] | None:
    """
    Recupera prior estatístico k-NN (top-15) e 3 âncoras estratificadas (baixa/média/alta)
    no domínio semântico (top-40) para calibração pairwise (Anchor-Referenced Scoring).
    """
    try:
        dialect = db.bind.dialect.name if db.bind is not None else ""
        if dialect != "postgresql":
            return None

        exists = db.execute(
            text(
                "SELECT EXISTS ("
                "  SELECT 1 FROM information_schema.tables WHERE table_name = 'essay_anchors'"
                ")"
            )
        ).scalar()
        if not exists:
            return None

        query_vec = embed_texts([f"{tema}\n\n{texto}"], is_query=True)[0]
        vec_lit = format_vector_literal(query_vec)

        pool_k = max(k_neighbors, 40)
        rows = db.execute(
            text(
                """
                SELECT tema, texto, c1, c2, c3, c4, c5, score,
                       1 - (embedding <=> CAST(:qvec AS vector)) AS similarity
                FROM essay_anchors
                WHERE texto <> :texto_exato
                ORDER BY embedding <=> CAST(:qvec AS vector)
                LIMIT :k
                """
            ),
            {"qvec": vec_lit, "k": pool_k, "texto_exato": texto},
        ).mappings().all()

        if not rows:
            return None

        top_k = rows[:k_neighbors]
        weights = [max(0.05, float(r["similarity"])) for r in top_k]
        total_w = sum(weights)
        prior_comps = [
            _round_20(sum(float(r[f"c{i}"]) * w for r, w in zip(top_k, weights)) / total_w)
            for i in range(1, 6)
        ]
        prior_total = sum(prior_comps)

        # Âncoras estratificadas (baixa <= 480, média 520..720, alta >= 800) no pool top-40
        ancora_baixa = next((r for r in rows if int(r["score"]) <= 480), None)
        ancora_media = next((r for r in rows if 520 <= int(r["score"]) <= 720), None)
        ancora_alta = next((r for r in rows if int(r["score"]) >= 800), None)

        selecionadas: list[tuple[str, Any]] = []
        for faixa, row in (("baixa", ancora_baixa), ("media", ancora_media), ("alta", ancora_alta)):
            if row is not None:
                selecionadas.append((faixa, row))
        if len(selecionadas) < 2:
            selecionadas = [("proxima", rows[0])]
            if len(rows) > 1:
                selecionadas.append(("contraste", rows[1]))

        ancoras = [
            {
                "faixa": faixa,
                "tema": r["tema"],
                "score_humano": int(r["score"]),
                "notas_humanas_c1_c5": [int(r[f"c{i}"]) for i in range(1, 6)],
                "trecho_redacao": r["texto"][:500],
            }
            for faixa, r in selecionadas
        ]

        return {
            "knn_prior_total": prior_total,
            "knn_prior_c1_c5": prior_comps,
            "vizinhos_consultados": len(top_k),
            "ancoras_estratificadas": ancoras,
        }
    except Exception:
        logger.exception("Falha não-fatal ao consultar RAG pgvector; prosseguindo sem RAG.")
        return None
