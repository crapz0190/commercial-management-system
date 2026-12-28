from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Any, LiteralString, cast

import psycopg

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import settings  # noqa: E402

DATABASE_DIR = ROOT_DIR / "database"
SCHEMA_FILE = DATABASE_DIR / "schema.sql"
MIGRATIONS_DIR = DATABASE_DIR / "migrations"
VIEWS_FILE = DATABASE_DIR / "views_analiticas.sql"

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    filename TEXT PRIMARY KEY,
    checksum_sha256 TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


def _sha256(contenido: str) -> str:
    return hashlib.sha256(contenido.encode("utf-8")).hexdigest()


def _registrar_baseline(cur: psycopg.Cursor[tuple[Any, ...]], path: Path) -> None:
    digest = _sha256(path.read_text(encoding="utf-8"))
    cur.execute(
        """
        INSERT INTO schema_migrations (filename, checksum_sha256)
        VALUES (%s, %s)
        ON CONFLICT (filename) DO NOTHING;
        """,
        (path.name, digest),
    )
    print(f"[BASELINE] {path.name}")


def _aplicar_archivo(
    cur: psycopg.Cursor[tuple[Any, ...]],
    path: Path,
    *,
    registrar: bool,
    transaccion_propia: bool = False,
) -> None:
    sql_text = path.read_text(encoding="utf-8")
    digest = _sha256(sql_text)

    if registrar:
        cur.execute(
            "SELECT checksum_sha256 FROM schema_migrations WHERE filename = %s;",
            (path.name,),
        )
        row = cur.fetchone()
        if row is not None:
            if row[0] != digest:
                raise RuntimeError(
                    f"La migración '{path.name}' ya fue aplicada pero su contenido cambió "
                    f"(DB={row[0][:12]}... vs local={digest[:12]}...)."
                )
            print(f"[SKIP] {path.name} (ya aplicada)")
            return

    print(f"[APPLY] {path.name}")
    cur.execute(cast(LiteralString, sql_text))

    if transaccion_propia:
        cur.connection.commit()
    elif registrar:
        cur.execute(
            "INSERT INTO schema_migrations (filename, checksum_sha256) VALUES (%s, %s);",
            (path.name, digest),
        )


def run_migrations(*, baseline: bool = False) -> None:
    migraciones = sorted(MIGRATIONS_DIR.glob("*.sql"))
    with psycopg.connect(settings.database_url, autocommit=False) as conn, conn.cursor() as cur:
        cur.execute(CREATE_TABLE_SQL)
        conn.commit()

        if baseline:
            with conn.transaction():
                _registrar_baseline(cur, SCHEMA_FILE)
                for mig in migraciones:
                    _registrar_baseline(cur, mig)
            print("[OK] Baseline registrado sin re-ejecutar migraciones.")
            return

        cur.execute("SELECT to_regclass('public.usuarios');")
        row_usuarios = cur.fetchone()
        base_vacia = row_usuarios is None or row_usuarios[0] is None
        # Cierra la transacción implícita de la lectura para que cada
        # bloque with conn.transaction() haga un COMMIT real y no un SAVEPOINT.
        conn.commit()

        if base_vacia:
            with conn.transaction():
                _aplicar_archivo(cur, SCHEMA_FILE, registrar=True)

        for mig in migraciones:
            with conn.transaction():
                _aplicar_archivo(cur, mig, registrar=True)

        if VIEWS_FILE.exists():
            _aplicar_archivo(
                cur,
                VIEWS_FILE,
                registrar=False,
                transaccion_propia=True,
            )

    print("[OK] Esquema, migraciones y vistas analíticas al día.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Runner de migraciones SQL")
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Marca schema.sql y migraciones actuales como aplicadas sin ejecutarlas.",
    )
    args = parser.parse_args()
    run_migrations(baseline=args.baseline)
