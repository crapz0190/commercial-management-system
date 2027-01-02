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


def test_migracion_004_columnas_constraints_e_indices() -> None:
    db_url = os.environ.get("TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("TEST_DATABASE_URL no definida")

    columnas_esperadas = {
        ("ventas", "anulada_por"),
        ("ventas", "anulada_en"),
        ("ventas", "motivo_anulacion"),
        ("compras", "anulada_en"),
        ("detalle_ventas", "precio_lista_unitario"),
        ("detalle_ventas", "descuento_medio_pago"),
        ("pagos_venta", "comision_pct_aplicada"),
        ("clientes", "activo"),
        ("movimientos_caja", "estado"),
        ("movimientos_caja", "anulada_por"),
        ("movimientos_caja", "anulada_en"),
        ("movimientos_caja", "motivo_anulacion"),
        ("movimientos_caja", "comision_pct_aplicada"),
        ("movimientos_caja", "movimiento_cuenta_id"),
    }
    constraints_esperados = {
        "chk_ventas_estado_anulacion",
        "chk_compras_estado_anulacion",
        "chk_detalle_ventas_lista_desc",
        "chk_pagos_venta_comision_pct",
        "chk_mov_cuenta_tipo",
        "chk_mov_caja_estado",
        "chk_mov_caja_estado_anulacion",
        "chk_mov_caja_comision_pct",
        "chk_ajustes_stock_no_cero",
    }
    indices_esperados = {
        "idx_clientes_activo",
        "idx_mov_cuenta_venta",
        "idx_mov_caja_estado_fecha",
        "idx_mov_caja_mov_cuenta",
        "idx_ajustes_stock_producto_fecha",
        "idx_historial_precios_compra",
    }

    with psycopg.connect(db_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT table_name, column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                """
        )
        columnas_actuales = {(fila[0], fila[1]) for fila in cur.fetchall()}

        cur.execute(
            """
                SELECT conname
                FROM pg_constraint
                WHERE contype = 'c'
                  AND connamespace = 'public'::regnamespace
                """
        )
        constraints_actuales = {fila[0] for fila in cur.fetchall()}

        cur.execute(
            """
                SELECT indexname
                FROM pg_indexes
                WHERE schemaname = 'public'
                """
        )
        indices_actuales = {fila[0] for fila in cur.fetchall()}

    assert columnas_esperadas.issubset(columnas_actuales)
    assert constraints_esperados.issubset(constraints_actuales)
    assert indices_esperados.issubset(indices_actuales)


def test_migracion_005_promociones_lista_y_medios() -> None:
    if not TEST_DB_URL:
        pytest.skip("TEST_DATABASE_URL no definida")

    with psycopg.connect(TEST_DB_URL) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = 'public';
            """
        )
        columnas = {(fila[0], fila[1]) for fila in cur.fetchall()}

        cur.execute(
            """
            SELECT conname
            FROM pg_constraint
            WHERE contype = 'c'
              AND connamespace = 'public'::regnamespace;
            """
        )
        checks = {fila[0] for fila in cur.fetchall()}

        cur.execute(
            """
            SELECT contype
            FROM pg_constraint
            WHERE conrelid = 'promocion_medios_pago'::regclass;
            """
        )
        tipos_constraints = [fila[0] for fila in cur.fetchall()]

        cur.execute(
            """
            SELECT indexname
            FROM pg_indexes
            WHERE schemaname = 'public';
            """
        )
        indices = {fila[0] for fila in cur.fetchall()}

    assert {
        ("promociones", "aplica_tipo_precio"),
        ("promocion_medios_pago", "promocion_id"),
        ("promocion_medios_pago", "medio_pago"),
    }.issubset(columnas)
    assert "chk_promociones_aplica_tipo_precio" in checks
    assert tipos_constraints.count("p") == 1
    assert tipos_constraints.count("f") == 2
    assert "idx_promocion_medios_pago_medio" in indices


def test_promociones_sql_lista_medios_y_cascade(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
) -> None:
    from app.services import ventas_service

    conn, _, cat_id = db_ctx
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO productos (
                codigo_barras, nombre, categoria_id, tipo_unidad, precio_minorista
            )
            VALUES ('9990005551110', 'Cerveza Test Promo', %s, 'unidad', 2500.00)
            RETURNING id;
            """,
            (cat_id,),
        )
        prod_row = cur.fetchone()
        assert prod_row is not None
        prod_id = int(prod_row["id"])

        cur.execute(
            """
            INSERT INTO promociones (
                nombre, tipo_promo, precio_promocional_total, aplica_tipo_precio, activa
            ) VALUES ('Promo Min Ef', 'cantidad_mismo_producto', 6000.00, 'minorista', TRUE)
            RETURNING id;
            """
        )
        p1_row = cur.fetchone()
        assert p1_row is not None
        p1_id = int(p1_row["id"])

        cur.execute(
            """
            INSERT INTO promociones (
                nombre, tipo_promo, descuento_porcentaje, aplica_tipo_precio, activa
            ) VALUES ('Promo Ambos Ef Deb', 'descuento_porcentaje', 10.00, 'ambos', TRUE)
            RETURNING id;
            """
        )
        p2_row = cur.fetchone()
        assert p2_row is not None
        p2_id = int(p2_row["id"])

        cur.executemany(
            """
            INSERT INTO detalle_promociones (promocion_id, producto_id, cantidad_requerida)
            VALUES (%s, %s, %s);
            """,
            [(p1_id, prod_id, 3), (p2_id, prod_id, 1)],
        )
        cur.executemany(
            """
            INSERT INTO promocion_medios_pago (promocion_id, medio_pago)
            VALUES (%s, %s);
            """,
            [(p1_id, "efectivo"), (p2_id, "debito"), (p2_id, "efectivo")],
        )

        minorista = ventas_service._cargar_promociones_por_producto(cur, [prod_id], "minorista")
        assert [int(r["promocion_id"]) for r in minorista[prod_id]] == [p1_id, p2_id]
        assert minorista[prod_id][0]["medios_pago"] == ["efectivo"]
        assert minorista[prod_id][1]["medios_pago"] == ["debito", "efectivo"]

        mayorista = ventas_service._cargar_promociones_por_producto(cur, [prod_id], "mayorista")
        assert [int(r["promocion_id"]) for r in mayorista[prod_id]] == [p2_id]

        with pytest.raises(pg_errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO promociones (
                    nombre, tipo_promo, descuento_porcentaje, aplica_tipo_precio
                ) VALUES ('Promo Invalida', 'descuento_porcentaje', 5.00, 'vip');
                """
            )

        cur.execute("DELETE FROM promociones WHERE id = %s;", (p1_id,))
        cur.execute(
            "SELECT COUNT(*) AS total FROM promocion_medios_pago WHERE promocion_id = %s;",
            (p1_id,),
        )
        cnt_row = cur.fetchone()
        assert cnt_row is not None
        assert cnt_row["total"] == 0


def test_migracion_006_columnas_constraints_e_indices() -> None:
    if not TEST_DB_URL:
        pytest.skip("TEST_DATABASE_URL no definida")

    columnas_esperadas = {
        ("compras", "fecha_vencimiento"),
        ("pagos_compra", "id"),
        ("pagos_compra", "compra_id"),
        ("pagos_compra", "usuario_id"),
        ("pagos_compra", "fecha_pago"),
        ("pagos_compra", "medio_pago"),
        ("pagos_compra", "monto"),
        ("pagos_compra", "referencia"),
        ("pagos_compra", "observacion"),
        ("pagos_compra", "estado"),
        ("pagos_compra", "anulado_por"),
        ("pagos_compra", "anulado_en"),
        ("pagos_compra", "motivo_anulacion"),
        ("pagos_compra", "creado_en"),
    }
    constraints_esperados = {
        "chk_compras_fecha_vencimiento",
        "chk_pagos_compra_medio_pago",
        "chk_pagos_compra_monto",
        "chk_pagos_compra_estado",
        "chk_pagos_compra_estado_anulacion",
    }
    indices_esperados = {
        "idx_pagos_compra_compra_activos",
        "idx_pagos_compra_compra_fecha",
        "idx_pagos_compra_fecha_activos",
        "idx_pagos_compra_usuario",
        "idx_compras_vencimiento_activas",
    }

    with psycopg.connect(TEST_DB_URL) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema = 'public';
            """
        )
        columnas = {(fila[0], fila[1]) for fila in cur.fetchall()}

        cur.execute(
            """
            SELECT conname
            FROM pg_constraint
            WHERE contype = 'c'
              AND connamespace = 'public'::regnamespace;
            """
        )
        checks = {fila[0] for fila in cur.fetchall()}

        cur.execute(
            """
            SELECT indexname
            FROM pg_indexes
            WHERE schemaname = 'public';
            """
        )
        indices = {fila[0] for fila in cur.fetchall()}

    assert columnas_esperadas.issubset(columnas)
    assert constraints_esperados.issubset(checks)
    assert indices_esperados.issubset(indices)


def test_pagos_compra_checks_y_fk_restrict(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
) -> None:
    conn, user_id, _ = db_ctx
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO proveedores (razon_social)
            VALUES ('Proveedor Test 006')
            RETURNING id;
            """
        )
        prov_row = cur.fetchone()
        assert prov_row is not None
        prov_id = int(prov_row["id"])

        with pytest.raises(pg_errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO compras (
                    proveedor_id, usuario_id, tipo_comprobante, numero_comprobante,
                    fecha_compra, fecha_vencimiento, subtotal_neto, total_factura
                ) VALUES (%s, %s, 'A', '0001-BAD', '2026-12-20', '2026-12-19', 100.00, 100.00);
                """,
                (prov_id, user_id),
            )

        cur.execute(
            """
            INSERT INTO compras (
                proveedor_id, usuario_id, tipo_comprobante, numero_comprobante,
                fecha_compra, fecha_vencimiento, subtotal_neto, total_factura
            ) VALUES (%s, %s, 'A', '0001-OK06', '2026-12-20', '2026-12-30', 1000.00, 1000.00)
            RETURNING id;
            """,
            (prov_id, user_id),
        )
        compra_row = cur.fetchone()
        assert compra_row is not None
        compra_id = int(compra_row["id"])

        with pytest.raises(pg_errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO pagos_compra (compra_id, usuario_id, fecha_pago, medio_pago, monto)
                VALUES (%s, %s, '2026-12-21', 'efectivo', 0.00);
                """,
                (compra_id, user_id),
            )

        with pytest.raises(pg_errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO pagos_compra (compra_id, usuario_id, fecha_pago, medio_pago, monto)
                VALUES (%s, %s, '2026-12-21', 'cripto', 100.00);
                """,
                (compra_id, user_id),
            )

        with pytest.raises(pg_errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO pagos_compra (
                    compra_id, usuario_id, fecha_pago, medio_pago, monto,
                    estado, motivo_anulacion
                ) VALUES (%s, %s, '2026-12-21', 'efectivo', 100.00, 'activo', 'no deberia');
                """,
                (compra_id, user_id),
            )

        with pytest.raises(pg_errors.CheckViolation), conn.transaction():
            cur.execute(
                """
                INSERT INTO pagos_compra (
                    compra_id, usuario_id, fecha_pago, medio_pago, monto, estado
                ) VALUES (%s, %s, '2026-12-21', 'efectivo', 100.00, 'anulado');
                """,
                (compra_id, user_id),
            )

        cur.execute(
            """
            INSERT INTO pagos_compra (compra_id, usuario_id, fecha_pago, medio_pago, monto)
            VALUES (%s, %s, '2026-12-21', 'transferencia', 400.00);
            """,
            (compra_id, user_id),
        )

        with pytest.raises(pg_errors.ForeignKeyViolation), conn.transaction():
            cur.execute("DELETE FROM compras WHERE id = %s;", (compra_id,))


def test_migracion_007_pricing_herencia_categorias() -> None:
    if not TEST_DB_URL:
        pytest.skip("TEST_DATABASE_URL no definida")

    with psycopg.connect(TEST_DB_URL) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT column_name, is_nullable, data_type
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'productos'
              AND column_name IN ('margen_objetivo_pct', 'auto_actualizar_precio');
            """
        )
        columnas = {fila[0]: (fila[1], fila[2]) for fila in cur.fetchall()}
        assert columnas == {
            "margen_objetivo_pct": ("YES", "numeric"),
            "auto_actualizar_precio": ("NO", "boolean"),
        }

        cur.execute(
            """
            SELECT conname
            FROM pg_constraint
            WHERE conname = 'chk_productos_margen_rango'
              AND conrelid = 'public.productos'::regclass;
            """
        )
        assert cur.fetchone() is not None

        cur.execute(
            """
            SELECT indexdef
            FROM pg_indexes
            WHERE schemaname = 'public'
              AND tablename = 'productos'
              AND indexname = 'idx_productos_categoria_herencia';
            """
        )
        row_idx = cur.fetchone()
        assert row_idx is not None
        idx_def = row_idx[0].upper()
        assert "WHERE" in idx_def
        assert "MARGEN_OBJETIVO_PCT IS NULL" in idx_def
        assert "AUTO_ACTUALIZAR_PRECIO = TRUE" in idx_def


def test_migracion_008_categorias_margen_check() -> None:
    from decimal import Decimal

    from psycopg.errors import CheckViolation

    if not TEST_DB_URL:
        pytest.skip("TEST_DATABASE_URL no definida")

    with psycopg.connect(TEST_DB_URL, autocommit=False) as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT conname
                    FROM pg_constraint
                    WHERE conname = 'chk_categorias_margen_default_rango'
                      AND conrelid = 'public.categorias'::regclass;
                    """
                )
                assert cur.fetchone() is not None

                for margen_invalido in (Decimal("-100.00"), Decimal("100.00")):
                    with pytest.raises(CheckViolation), conn.transaction():
                        cur.execute(
                            """
                            INSERT INTO categorias (nombre, margen_default_pct)
                            VALUES (%s, %s);
                            """,
                            ("__test_margen_invalido__", margen_invalido),
                        )

                cur.execute(
                    """
                    INSERT INTO categorias (nombre, margen_default_pct)
                    VALUES (%s, %s)
                    RETURNING id;
                    """,
                    ("__test_margen_valido__", Decimal("-5.00")),
                )
                assert cur.fetchone() is not None
        finally:
            conn.rollback()


def test_migracion_009_saldo_favor_devolucion(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
) -> None:
    from decimal import Decimal

    conn, user_id, _ = db_ctx
    with conn.cursor() as cur:
        # 1. Columna tipo_movimiento ensanchada a VARCHAR(30)
        cur.execute(
            """
            SELECT data_type, character_maximum_length
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'movimientos_caja'
              AND column_name = 'tipo_movimiento';
            """
        )
        col = cur.fetchone()
        assert col is not None
        assert col["data_type"] == "character varying"
        assert col["character_maximum_length"] == 30

        # 2. Existencia del constraint, del índice único parcial y de la columna BI
        cur.execute(
            """
            SELECT conname
            FROM pg_constraint
            WHERE conname = 'chk_mov_caja_devolucion_vinculo'
              AND conrelid = 'public.movimientos_caja'::regclass;
            """
        )
        assert cur.fetchone() is not None

        cur.execute(
            """
            SELECT indexname
            FROM pg_indexes
            WHERE schemaname = 'public'
              AND tablename = 'movimientos_caja'
              AND indexname = 'uq_mov_caja_devolucion_cuenta';
            """
        )
        assert cur.fetchone() is not None

        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'vw_balance_ingresos_vs_egresos'
              AND column_name = 'devoluciones_saldo_favor';
            """
        )
        assert cur.fetchone() is not None

        # Datos mínimos (se revierten al finalizar por db_ctx)
        cur.execute(
            """
            INSERT INTO turnos_caja (
                terminal_id, usuario_id, monto_inicial_efectivo, 
                estado, fecha_cierre, efectivo_declarado_cierre
            )
            VALUES ('PC-1', %s, 1000.00, 'cerrada', NOW(), 1000.00)
            RETURNING id;
            """,
            (user_id,),
        )
        turno_row = cur.fetchone()
        assert turno_row is not None
        turno_id = int(turno_row["id"])

        cur.execute(
            """
            INSERT INTO clientes (nombre, saldo_actual)
            VALUES ('Cliente Test 009', -5000.00)
            RETURNING id;
            """
        )
        cli_row = cur.fetchone()
        assert cli_row is not None
        cliente_id = int(cli_row["id"])

        cur.execute(
            """
            INSERT INTO movimientos_cuenta_cliente (
                cliente_id, venta_id, turno_caja_id, usuario_id,
                tipo_movimiento, monto, saldo_resultante, observacion
            ) VALUES (
                %s, NULL, %s, %s,
                'saldo_favor_devolucion', 1500.00, -3500.00, 'Test 009'
            )
            RETURNING id;
            """,
            (cliente_id, turno_id, user_id),
        )
        mov_cuenta_row = cur.fetchone()
        assert mov_cuenta_row is not None
        mov_cuenta_id = int(mov_cuenta_row["id"])

        # 3. Rechaza saldo_favor_devolucion sin movimiento_cuenta_id
        with pytest.raises(pg_errors.CheckViolation) as exc_chk, conn.transaction():
            cur.execute(
                """
                INSERT INTO movimientos_caja (
                    turno_caja_id, usuario_id, tipo_movimiento,
                    descripcion, medio_pago, monto, movimiento_cuenta_id
                ) VALUES (
                    %s, %s, 'saldo_favor_devolucion',
                    'Sin vínculo', 'efectivo', 1500.00, NULL
                );
                """,
                (turno_id, user_id),
            )
        assert exc_chk.value.diag.constraint_name == "chk_mov_caja_devolucion_vinculo"

        # Baseline de la vista antes del alta válida (funciona con o sin datos previos)
        cur.execute(
            """
            SELECT
                COALESCE(SUM(devoluciones_saldo_favor), 0.00) AS total_dev,
                COALESCE(SUM(resultado_economico), 0.00) AS total_res,
                COALESCE(SUM(flujo_caja_neto), 0.00) AS total_flujo
            FROM vw_balance_ingresos_vs_egresos;
            """
        )
        antes = cur.fetchone()
        assert antes is not None

        # 4. Alta válida y rechazo de duplicado por uq_mov_caja_devolucion_cuenta
        cur.execute(
            """
            INSERT INTO movimientos_caja (
                turno_caja_id, usuario_id, tipo_movimiento,
                descripcion, medio_pago, monto, movimiento_cuenta_id
            ) VALUES (
                %s, %s, 'saldo_favor_devolucion',
                'Devolución válida', 'efectivo', 1500.00, %s
            );
            """,
            (turno_id, user_id, mov_cuenta_id),
        )

        with pytest.raises(pg_errors.UniqueViolation) as exc_uq, conn.transaction():
            cur.execute(
                """
                INSERT INTO movimientos_caja (
                    turno_caja_id, usuario_id, tipo_movimiento,
                    descripcion, medio_pago, monto, movimiento_cuenta_id
                ) VALUES (
                    %s, %s, 'saldo_favor_devolucion',
                    'Duplicado', 'efectivo', 1500.00, %s
                );
                """,
                (turno_id, user_id, mov_cuenta_id),
            )
        assert exc_uq.value.diag.constraint_name == "uq_mov_caja_devolucion_cuenta"

        # 5. Impacto contable real en vw_balance_ingresos_vs_egresos
        cur.execute(
            """
            SELECT
                COALESCE(SUM(devoluciones_saldo_favor), 0.00) AS total_dev,
                COALESCE(SUM(resultado_economico), 0.00) AS total_res,
                COALESCE(SUM(flujo_caja_neto), 0.00) AS total_flujo
            FROM vw_balance_ingresos_vs_egresos;
            """
        )
        despues = cur.fetchone()
        assert despues is not None
        assert despues["total_dev"] - antes["total_dev"] == Decimal("1500.00")
        assert despues["total_res"] == antes["total_res"]
        assert despues["total_flujo"] - antes["total_flujo"] == Decimal("-1500.00")

        # 6. Rechaza tipo_movimiento fuera del CHECK
        with pytest.raises(pg_errors.CheckViolation) as exc_tipo, conn.transaction():
            cur.execute(
                """
                INSERT INTO movimientos_caja (
                    turno_caja_id, usuario_id, tipo_movimiento,
                    descripcion, medio_pago, monto
                ) VALUES (
                    %s, %s, 'tipo_invalido',
                    'Tipo fuera de check', 'efectivo', 100.00
                );
                """,
                (turno_id, user_id),
            )
        assert exc_tipo.value.diag.constraint_name == "movimientos_caja_tipo_movimiento_check"

        # 7. Una devolución anulada no impacta en vw_balance_ingresos_vs_egresos
        cur.execute(
            """
            INSERT INTO movimientos_cuenta_cliente (
                cliente_id, venta_id, turno_caja_id, usuario_id,
                tipo_movimiento, monto, saldo_resultante, observacion
            ) VALUES (
                %s, NULL, %s, %s,
                'saldo_favor_devolucion', 500.00, -3000.00, 'Test 009 anulada'
            )
            RETURNING id;
            """,
            (cliente_id, turno_id, user_id),
        )
        mov_cuenta_anulada_row = cur.fetchone()
        assert mov_cuenta_anulada_row is not None
        mov_cuenta_anulada_id = int(mov_cuenta_anulada_row["id"])

        cur.execute(
            """
            INSERT INTO movimientos_caja (
                turno_caja_id, usuario_id, tipo_movimiento,
                descripcion, medio_pago, monto, movimiento_cuenta_id,
                estado, anulada_por, anulada_en, motivo_anulacion
            ) VALUES (
                %s, %s, 'saldo_favor_devolucion',
                'Devolución anulada', 'efectivo', 500.00, %s,
                'anulada', %s, NOW(), 'Anulada en test 009'
            );
            """,
            (turno_id, user_id, mov_cuenta_anulada_id, user_id),
        )

        cur.execute(
            """
            SELECT
                COALESCE(SUM(devoluciones_saldo_favor), 0.00) AS total_dev,
                COALESCE(SUM(resultado_economico), 0.00) AS total_res,
                COALESCE(SUM(flujo_caja_neto), 0.00) AS total_flujo
            FROM vw_balance_ingresos_vs_egresos;
            """
        )
        despues_anulada = cur.fetchone()
        assert despues_anulada is not None
        assert despues_anulada == despues

def test_migracion_010_chk_mov_caja_estado_anulacion(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
) -> None:
    conn, user_id, _ = db_ctx
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT convalidated
            FROM pg_constraint
            WHERE conname = 'chk_mov_caja_estado_anulacion'
              AND conrelid = 'public.movimientos_caja'::regclass;
            """
        )
        row = cur.fetchone()
        assert row is not None
        assert row["convalidated"] is True

        cur.execute(
            """
            INSERT INTO turnos_caja (
                terminal_id, usuario_id, monto_inicial_efectivo,
                estado, fecha_cierre, efectivo_declarado_cierre
            )
            VALUES ('PC-1', %s, 1000.00, 'cerrada', NOW(), 1000.00)
            RETURNING id;
            """,
            (user_id,),
        )
        turno_row = cur.fetchone()
        assert turno_row is not None
        turno_id = int(turno_row["id"])

        # 1. 'activa' con motivo_anulacion -> CheckViolation
        with pytest.raises(pg_errors.CheckViolation) as exc_activa, conn.transaction():
            cur.execute(
                """
                INSERT INTO movimientos_caja (
                    turno_caja_id, usuario_id, tipo_movimiento, descripcion,
                    medio_pago, monto, estado, motivo_anulacion
                ) VALUES (
                    %s, %s, 'gasto_operativo', 'Test activa inválida',
                    'efectivo', 100.00, 'activa', 'no corresponde'
                );
                """,
                (turno_id, user_id),
            )
        assert exc_activa.value.diag.constraint_name == "chk_mov_caja_estado_anulacion"

        # 2. 'anulada' sin metadata completa -> CheckViolation
        with pytest.raises(pg_errors.CheckViolation) as exc_anulada, conn.transaction():
            cur.execute(
                """
                INSERT INTO movimientos_caja (
                    turno_caja_id, usuario_id, tipo_movimiento, descripcion,
                    medio_pago, monto, estado
                ) VALUES (
                    %s, %s, 'gasto_operativo', 'Test anulada incompleta',
                    'efectivo', 100.00, 'anulada'
                );
                """,
                (turno_id, user_id),
            )
        assert exc_anulada.value.diag.constraint_name == "chk_mov_caja_estado_anulacion"

        # 3. 'anulada' completa -> válida
        cur.execute(
            """
            INSERT INTO movimientos_caja (
                turno_caja_id, usuario_id, tipo_movimiento, descripcion,
                medio_pago, monto, estado, anulada_por, anulada_en, motivo_anulacion
            ) VALUES (
                %s, %s, 'gasto_operativo', 'Test anulada válida',
                'efectivo', 100.00, 'anulada', %s, NOW(), 'Error de prueba 010'
            )
            RETURNING id;
            """,
            (turno_id, user_id, user_id),
        )
        assert cur.fetchone() is not None



def test_migracion_011_chk_compras_ventas_estado_anulacion(
    db_ctx: tuple[psycopg.Connection[dict[str, Any]], int, int],
) -> None:
    conn, user_id, _ = db_ctx
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT conname, convalidated
            FROM pg_constraint
            WHERE conname IN (
                'chk_compras_estado_anulacion',
                'chk_ventas_estado_anulacion'
            )
              AND connamespace = 'public'::regnamespace;
            """
        )
        validados = {row["conname"]: row["convalidated"] for row in cur.fetchall()}
        assert validados == {
            "chk_compras_estado_anulacion": True,
            "chk_ventas_estado_anulacion": True,
        }

        cur.execute(
            """
            INSERT INTO proveedores (razon_social)
            VALUES ('Proveedor Test 011')
            RETURNING id;
            """
        )
        prov_row = cur.fetchone()
        assert prov_row is not None
        prov_id = int(prov_row["id"])

        # 1. compras: 'activa' con motivo_anulacion -> CheckViolation
        with pytest.raises(pg_errors.CheckViolation) as exc_c_act, conn.transaction():
            cur.execute(
                """
                INSERT INTO compras (
                    proveedor_id, usuario_id, tipo_comprobante, numero_comprobante,
                    subtotal_neto, total_factura, estado, motivo_anulacion
                ) VALUES (
                    %s, %s, 'A', '0011-ACT',
                    100.00, 100.00, 'activa', 'no corresponde'
                );
                """,
                (prov_id, user_id),
            )
        assert exc_c_act.value.diag.constraint_name == "chk_compras_estado_anulacion"

        # 2. compras: 'anulada' sin metadata completa -> CheckViolation
        with pytest.raises(pg_errors.CheckViolation) as exc_c_anu, conn.transaction():
            cur.execute(
                """
                INSERT INTO compras (
                    proveedor_id, usuario_id, tipo_comprobante, numero_comprobante,
                    subtotal_neto, total_factura, estado
                ) VALUES (
                    %s, %s, 'A', '0011-ANU',
                    100.00, 100.00, 'anulada'
                );
                """,
                (prov_id, user_id),
            )
        assert exc_c_anu.value.diag.constraint_name == "chk_compras_estado_anulacion"

        # 3. compras: 'anulada' completa -> válida
        cur.execute(
            """
            INSERT INTO compras (
                proveedor_id, usuario_id, tipo_comprobante, numero_comprobante,
                subtotal_neto, total_factura, estado,
                anulada_por, anulada_en, motivo_anulacion
            ) VALUES (
                %s, %s, 'A', '0011-OK',
                100.00, 100.00, 'anulada',
                %s, NOW(), 'Error de prueba 011'
            )
            RETURNING id;
            """,
            (prov_id, user_id, user_id),
        )
        assert cur.fetchone() is not None

        cur.execute(
            """
            INSERT INTO turnos_caja (
                terminal_id, usuario_id, monto_inicial_efectivo,
                estado, fecha_cierre, efectivo_declarado_cierre
            )
            VALUES ('PC-1', %s, 1000.00, 'cerrada', NOW(), 1000.00)
            RETURNING id;
            """,
            (user_id,),
        )
        turno_row = cur.fetchone()
        assert turno_row is not None
        turno_id = int(turno_row["id"])

        # 4. ventas: 'completada' con motivo_anulacion -> CheckViolation
        with pytest.raises(pg_errors.CheckViolation) as exc_v_cmp, conn.transaction():
            cur.execute(
                """
                INSERT INTO ventas (
                    turno_caja_id, usuario_id, total_venta,
                    estado, motivo_anulacion
                ) VALUES (
                    %s, %s, 100.00,
                    'completada', 'no corresponde'
                );
                """,
                (turno_id, user_id),
            )
        assert exc_v_cmp.value.diag.constraint_name == "chk_ventas_estado_anulacion"

        # 5. ventas: 'anulada' sin metadata completa -> CheckViolation
        with pytest.raises(pg_errors.CheckViolation) as exc_v_anu, conn.transaction():
            cur.execute(
                """
                INSERT INTO ventas (
                    turno_caja_id, usuario_id, total_venta, estado
                ) VALUES (
                    %s, %s, 100.00, 'anulada'
                );
                """,
                (turno_id, user_id),
            )
        assert exc_v_anu.value.diag.constraint_name == "chk_ventas_estado_anulacion"

        # 6. ventas: 'anulada' completa -> válida
        cur.execute(
            """
            INSERT INTO ventas (
                turno_caja_id, usuario_id, total_venta, estado,
                anulada_por, anulada_en, motivo_anulacion
            ) VALUES (
                %s, %s, 100.00, 'anulada',
                %s, NOW(), 'Error de prueba 011'
            )
            RETURNING id;
            """,
            (turno_id, user_id, user_id),
        )
        assert cur.fetchone() is not None
