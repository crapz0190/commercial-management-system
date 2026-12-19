from collections.abc import Generator
from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from app.config import settings

# Pool de conexiones compartido entre las 3 terminales (PC-1, PC-2, PC-3)
pool = ConnectionPool(
    conninfo=settings.database_url,
    min_size=2,
    max_size=10,
    kwargs={"row_factory": dict_row},
    open=False,  # Se abre explícitamente en el lifespan de FastAPI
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
def get_db_cursor() -> Generator[psycopg.Cursor]:
    """
    Obtiene una conexión del pool, inicia una transacción y provee un cursor
    que devuelve filas como diccionarios.
    Realiza COMMIT automático si no hay errores, o ROLLBACK ante excepciones.
    """
    with pool.connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                yield cur
