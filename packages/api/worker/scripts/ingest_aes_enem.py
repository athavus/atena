#!/usr/bin/env python3
"""
Ingestão one-shot do corpus kamel-usp/aes_enem_dataset (Apache-2.0) para pgvector.
Lê JSONL (ou stdin) sem exigir pyarrow na imagem de produção do worker.
Uso:
  docker exec -i celery_worker python3 /app/scripts/ingest_aes_enem.py < rag_4000.jsonl
"""

import argparse
import json
import logging
import os
import sys

from sqlalchemy import text

sys.path.insert(0, "/app")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.rag import embed_texts, ensure_essay_anchors_table, format_vector_literal

from shared.models import SessionLocal

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def _parse_lines(stream) -> list[dict]:
    records: list[dict] = []
    for line in stream:
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        records.append(
            {
                "tema": str(r["tema"])[:200],
                "texto": str(r["texto"]),
                "c1": int(r["c1"]),
                "c2": int(r["c2"]),
                "c3": int(r["c3"]),
                "c4": int(r["c4"]),
                "c5": int(r["c5"]),
                "score": int(r["score"]),
            }
        )
    return records


def load_jsonl_records(jsonl_path: str | None) -> list[dict]:
    if jsonl_path:
        with open(jsonl_path, encoding="utf-8") as stream:
            records = _parse_lines(stream)
    else:
        records = _parse_lines(sys.stdin)
    logger.info("Carregadas %s redações do corpus USP/ENEM.", len(records))
    return records


def ingest(jsonl_path: str | None, batch_size: int) -> None:
    db = SessionLocal()
    try:
        ensure_essay_anchors_table(db)
        existing = db.execute(text("SELECT COUNT(*) FROM essay_anchors")).scalar()
        if existing and existing > 0:
            logger.info("Tabela essay_anchors contém %s registros. Limpando para reingestão...", existing)
            db.execute(text("TRUNCATE TABLE essay_anchors RESTART IDENTITY"))
            db.commit()

        records = load_jsonl_records(jsonl_path)
        insert_sql = text(
            """
            INSERT INTO essay_anchors (tema, texto, c1, c2, c3, c4, c5, score, embedding)
            VALUES (:tema, :texto, :c1, :c2, :c3, :c4, :c5, :score, CAST(:embedding AS vector))
            """
        )

        for start in range(0, len(records), batch_size):
            batch = records[start : start + batch_size]
            vecs = embed_texts([f"{r['tema']}\n\n{r['texto']}" for r in batch], is_query=False)
            payload = [
                {**r, "embedding": format_vector_literal(vec)}
                for r, vec in zip(batch, vecs)
            ]
            db.execute(insert_sql, payload)
            db.commit()
            logger.info("Inseridos %s / %s registros...", min(start + batch_size, len(records)), len(records))

        logger.info("Ingestão USP/ENEM concluída com sucesso!")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jsonl", default=None, help="Caminho do arquivo JSONL (padrão: stdin)")
    parser.add_argument("--batch-size", type=int, default=128)
    args = parser.parse_args()
    ingest(args.jsonl, args.batch_size)
