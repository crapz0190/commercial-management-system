from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings

# Pool compartido entre las 3 terminales (PC-1, PC-2, PC-3)
pool = ConnectionPool(
    conninfo=settings.database_url,
    min_size=settings.db_pool_min_size,
    max_size=settings.db_pool_max_size,
    timeout=settings.db_pool_timeout,
    max_idle=300.0,
    max_lifetime=3600.0,
    check=ConnectionPool.check_connection,
    kwargs={"row_factory": dict_row},
    open=False,
)


def open_pool() -> None:
    """Abre el pool de conexiones al iniciar la aplicación."""
    if pool.closed:
        pool.open(wait=True)


def close_pool() -> None:
    """Cierra ordenadamente todas las conexiones al apagar la aplicación."""
    if not pool.closed:
        pool.close()


@contextmanager
def get_db_cursor() -> Generator[psycopg.Cursor[dict[str, Any]]]:
    """
    Obtiene una conexión del pool, abre una transacción y entrega un cursor de diccionarios.
    Realiza COMMIT automático ante éxito o ROLLBACK ante cualquier excepción.
    """
    with pool.connection() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        yield cur
