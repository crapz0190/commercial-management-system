import os
from collections.abc import Generator
from typing import Any

import psycopg
import pytest
from psycopg import errors as pg_errors
from psycopg import sql
from psycopg.rows import dict_row

TEST_DB_URL = os.getenv("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DB_URL,
    reason="TEST_DATABASE_URL no definida; omitiendo tests de integración PostgreSQL.",
)


@pytest.fixture
def db_ctx() -> Generator[tuple[psycopg.Connection[dict[str, Any]], int, int]]:
    assert TEST_DB_URL is not None
    conn = psycopg.connect(TEST_DB_URL, row_factory=dict_row, autocommit=False)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO usuarios (nombre, username, email, password_hash, rol)
                VALUES (
                    'Test Admin',
                    'test_ci_admin',
                    'test_ci@example.com',
                    '$argon2id$x',
                    'admin'
                )
                RETURNING id;
                """
            )
            user_row = cur.fetchone()
            assert user_row is not None
            cur.execute(
                """
                INSERT INTO categorias (nombre, margen_default_pct)
                VALUES ('Test CI Cat', 30.00)
                RETURNING id;
                """
            )
            cat_row = cur.fetchone()
            assert cat_row is not None
        yield conn, int(user_row["id"]), int(cat_row["id"])
    finally:
        conn.rollback()
        conn.close()


def test_indice_unico_turno_abierto_por_terminal(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
) -> None:
    conn, user_id, _ = db_ctx
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO turnos_caja (terminal_id, usuario_id, monto_inicial_efectivo, estado)
            VALUES ('PC-1', %s, 1000.00, 'abierta');
            """,
            (user_id,),
        )
        with pytest.raises(pg_errors.UniqueViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO turnos_caja (terminal_id, usuario_id, monto_inicial_efectivo, estado)
                VALUES ('PC-1', %s, 2000.00, 'abierta');
                """,
                (user_id,),
            )


def test_checks_producto_identificador_y_margen(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
) -> None:
    conn, _, cat_id = db_ctx
    with conn.cursor() as cur:
        with pytest.raises(pg_errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO productos (nombre, categoria_id, tipo_unidad, precio_minorista)
                VALUES ('Sin codigo', %s, 'unidad', 500.00);
                """,
                (cat_id,),
            )
        with pytest.raises(pg_errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO productos (
                    codigo_barras, nombre, categoria_id, tipo_unidad,
                    margen_objetivo_pct, precio_minorista
                )
                VALUES ('9990001112223', 'Margen 100', %s, 'unidad', 100.00, 500.00);
                """,
                (cat_id,),
            )


def test_check_desposte_merma_no_negativa(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
) -> None:
    conn, user_id, _ = db_ctx
    with conn.cursor() as cur, pytest.raises(pg_errors.CheckViolation), conn.transaction():
        cur.execute(
            """
            INSERT INTO lotes_desposte (
                usuario_id, peso_bruto_factura_kg, costo_total_lote, peso_limpio_vendible_kg
            )
            VALUES (%s, 100.000, 500000.00, 105.000);
            """,
            (user_id,),
        )


@pytest.mark.parametrize(
    "vista",
    [
        "vw_resumen_financiero_diario",
        "vw_top_50_productos",
        "vw_top_productos_30d",
        "vw_cuentas_por_cobrar",
        "vw_balance_ingresos_vs_egresos",
    ],
)
def test_vistas_analiticas_bi_responden(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
    vista: str,
) -> None:
    conn, _, _ = db_ctx
    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("SELECT * FROM {} LIMIT 5;").format(sql.Identifier(vista))
        )
        assert isinstance(cur.fetchall(), list)


def test_idempotency_keys_pk_compuesta(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
) -> None:
    conn, user_id, _ = db_ctx
    req_hash = "a" * 64
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO idempotency_keys (clave, usuario_id, endpoint, request_hash)
            VALUES ('venta-test-0001', %s, 'POST /ventas', %s);
            """,
            (user_id, req_hash),
        )
        with pytest.raises(pg_errors.UniqueViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO idempotency_keys (clave, usuario_id, endpoint, request_hash)
                VALUES ('venta-test-0001', %s, 'POST /ventas', %s);
                """,
                (user_id, req_hash),
            )


@pytest.fixture
def service_pool(monkeypatch: pytest.MonkeyPatch) -> Generator[None]:
    """Abre un pool temporal apuntando solo a TEST_DATABASE_URL para probar servicios."""
    from psycopg_pool import ConnectionPool

    from app import database as app_db

    assert TEST_DB_URL is not None
    test_pool = ConnectionPool(
        conninfo=TEST_DB_URL,
        min_size=1,
        max_size=2,
        check=ConnectionPool.check_connection,
        kwargs={"row_factory": dict_row},
        open=False,
    )
    test_pool.open(wait=True)
    try:
        monkeypatch.setattr(app_db, "pool", test_pool)
        yield
    finally:
        test_pool.close()


@pytest.mark.usefixtures("service_pool")
def test_listados_paginados_en_postgres() -> None:
    from app.services import compras_service, ventas_service

    # Con es_admin=True no filtra por usuario_id; si en el futuro se agrega
    # validación de existencia del solicitante, conviene crear uno en un fixture.
    ventas = ventas_service.listar_ventas(solicitante_id=1, es_admin=True, limit=10, offset=0)
    assert set(ventas.keys()) == {"items", "total", "limit", "offset", "has_more"}
    assert ventas["limit"] == 10
    assert ventas["offset"] == 0

    compras = compras_service.listar_compras(limit=10, offset=0)
    assert set(compras.keys()) == {"items", "total", "limit", "offset", "has_more"}
    assert compras["limit"] == 10
    assert compras["offset"] == 0


@pytest.mark.usefixtures("service_pool")
def test_anular_ids_inexistentes_devuelven_not_found() -> None:
    from app.core.exceptions import NotFoundError
    from app.services import compras_service, ventas_service

    with pytest.raises(NotFoundError):
        ventas_service.anular_venta(99999999, "Motivo de prueba", usuario_id=1)

    with pytest.raises(NotFoundError):
        compras_service.anular_compra(99999999, "Motivo de prueba", usuario_id=1)
