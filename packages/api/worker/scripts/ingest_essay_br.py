#!/usr/bin/env python3
"""
Ingestão one-shot do corpus Essay-BR (lplnufpi/essay-br) para pgvector.
Uso dentro do container worker:
  python3 /app/scripts/ingest_essay_br.py --limit 6577 --exclude-benchmark
"""

import argparse
import ast
import csv
import itertools
import logging
import os
import re
import sys
import unicodedata
import urllib.request

from sqlalchemy import text

sys.path.insert(0, "/app")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.rag import embed_texts, ensure_essay_anchors_table, format_vector_literal

from shared.models import SessionLocal

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

PROMPTS_URL = "https://raw.githubusercontent.com/lplnufpi/essay-br/main/extended-corpus/prompts.csv"
ESSAYS_URL = "https://raw.githubusercontent.com/lplnufpi/essay-br/main/extended-corpus/extended_essay-br.csv"
BENCHMARK_TARGETS = [200, 320, 440, 520, 600, 680, 760, 840, 920, 1000]

_C5_AGENT_RE = re.compile(
    r"\b(governo|estado|minist[eé]rio|poder p[úu]blico|escola|escolas|m[ií]dia|imprensa|"
    r"ong|ongs|prefeitura|secretaria|congresso|legislativo|judici[áa]rio|pol[ií]cia|"
    r"fam[ií]lia|popula[çc][ãa]o|sociedade)\b",
    re.IGNORECASE,
)
_C5_ACTION_MEIO_RE = re.compile(
    r"\b(por meio|atrav[ée]s|mediante|a fim de|com o intuito|com o objetivo|para que|"
    r"para reduzir|para combater|para diminuir|para evitar|para garantir|para promover|"
    r"cabe a[os]?|cabe [àa]|devem? (criar|investir|promover|garantir|fiscalizar|"
    r"implementar|realizar|oferecer|ampliar|aplicar|elaborar|adotar|conscientizar|"
    r"incentivar|punir|estabelecer))\b",
    re.IGNORECASE,
)
_OPEN_OPINION_THEME_RE = re.compile(r"\?$|o que podemos|eis a quest[ãa]o|com .* ou sem", re.IGNORECASE)


def _strip_accents(text_val: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text_val.lower()) if unicodedata.category(c) != "Mn")


def _has_inline_typo_fix(texto: str) -> bool:
    """Detecta artefato de raspagem do UOL (palavra errada seguida imediatamente da corrigida)."""
    words = re.findall(r"[A-Za-zÀ-ÿ]+", texto)
    hits = 0
    for a, b in itertools.pairwise(words):
        if a != b and (
            _strip_accents(a) == _strip_accents(b)
            or (
                len(a) >= 4
                and len(b) >= 4
                and a[:3].lower() == b[:3].lower()
                and abs(len(a) - len(b)) <= 2
                and _strip_accents(a[-2:]) == _strip_accents(b[-2:])
            )
        ):
            hits += 1
            if hits >= 2:
                return True
    return False


def is_enem_aligned(tema: str, paras: list[str], texto: str, c5: int) -> bool:
    """Filtro determinístico de higiene e alinhamento ao padrão ENEM-INEP (zero uso de LLM)."""
    if not (5 <= len(tema) <= 200 and 350 <= len(texto) <= 4500 and len(paras) >= 3):
        return False
    if _OPEN_OPINION_THEME_RE.search(tema):
        return False
    if _has_inline_typo_fix(texto):
        return False
    last_p = paras[-1]
    if c5 >= 160:
        return bool(_C5_AGENT_RE.search(last_p) and _C5_ACTION_MEIO_RE.search(last_p))
    if c5 == 120:
        return bool(_C5_AGENT_RE.search(last_p) or _C5_ACTION_MEIO_RE.search(last_p))
    return True


def _download_if_missing(url: str, dest: str) -> None:
    if os.path.exists(dest):
        return
    logger.info("Baixando %s...", url)
    urllib.request.urlretrieve(url, dest)


def load_essay_br_records(data_dir: str, exclude_benchmark: bool, limit: int | None) -> list[dict]:
    os.makedirs(data_dir, exist_ok=True)
    prompts_path = os.path.join(data_dir, "prompts.csv")
    essays_path = os.path.join(data_dir, "extended_essay-br.csv")
    _download_if_missing(PROMPTS_URL, prompts_path)
    _download_if_missing(ESSAYS_URL, essays_path)

    prompts: dict[str, str] = {}
    with open(prompts_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            prompts[str(row["id"])] = row["title"].strip()

    excluded_targets: set[int] = set()
    records: list[dict] = []

    with open(essays_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                score = int(float(row["score"]))
                comps = [int(float(row[f"c{i}"])) for i in range(1, 6)]
                paras = ast.literal_eval(row["essay"])
                texto = "\n\n".join(p.strip() for p in paras if p.strip())
                tema = prompts.get(str(row["prompt"]), "").strip()
            except (ValueError, SyntaxError, KeyError):
                continue

            paras_clean = [p.strip() for p in paras if p.strip()]
            texto = "\n\n".join(paras_clean)
            if not is_enem_aligned(tema, paras_clean, texto, comps[4]):
                continue

            # Exclui exatamente as mesmas 10 redações usadas no benchmark limpo para evitar data leakage
            if exclude_benchmark and score in BENCHMARK_TARGETS and score not in excluded_targets:
                excluded_targets.add(score)
                continue

            records.append(
                {
                    "tema": tema,
                    "texto": texto,
                    "c1": comps[0],
                    "c2": comps[1],
                    "c3": comps[2],
                    "c4": comps[3],
                    "c5": comps[4],
                    "score": score,
                }
            )
            if limit and len(records) >= limit:
                break

    logger.info("Carregadas %s redações (excluídas do benchmark: %s).", len(records), len(excluded_targets))
    return records


def ingest(data_dir: str, exclude_benchmark: bool, limit: int | None, batch_size: int) -> None:
    db = SessionLocal()
    try:
        ensure_essay_anchors_table(db)
        existing = db.execute(text("SELECT COUNT(*) FROM essay_anchors")).scalar()
        if existing and existing > 0:
            logger.info("Tabela essay_anchors já contém %s registros. Limpando para reingestão...", existing)
            db.execute(text("TRUNCATE TABLE essay_anchors RESTART IDENTITY"))
            db.commit()

        records = load_essay_br_records(data_dir, exclude_benchmark, limit)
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

        logger.info("Ingestão concluída com sucesso!")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="/tmp/essay-br")
    parser.add_argument("--exclude-benchmark", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--batch-size", type=int, default=128)
    args = parser.parse_args()
    ingest(args.data_dir, args.exclude_benchmark, args.limit, args.batch_size)
