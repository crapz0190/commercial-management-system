from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

from psycopg import sql

from app.core.exceptions import AppError, BusinessRuleError, NotFoundError
from app.core.security import registrar_auditoria
from app.database import get_db_cursor
from app.schemas.operacion import AjusteStockCreate

_TZ_AR = timezone(timedelta(hours=-3))


def _validar_rango_fechas(fecha_desde: date | None, fecha_hasta: date | None) -> None:
    if fecha_desde is not None and fecha_hasta is not None and fecha_desde > fecha_hasta:
        raise BusinessRuleError(
            "fecha_desde no puede ser mayor que fecha_hasta.",
            code="INVALID_DATE_RANGE",
        )


def registrar_ajuste_stock(
    datos: AjusteStockCreate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, nombre, stock_actual
            FROM productos
            WHERE id = %s
            FOR UPDATE;
            """,
            (datos.producto_id,),
        )
        prod = cur.fetchone()
        if not prod:
            raise NotFoundError(
                f"Producto id={datos.producto_id} no encontrado.",
                code="PRODUCT_NOT_FOUND",
            )

        stock_prev = Decimal(prod["stock_actual"])
        stock_nuevo = stock_prev + datos.cantidad_ajuste
        if stock_nuevo < 0:
            raise BusinessRuleError(
                f"Stock insuficiente en '{prod['nombre']}'. "
                f"Disponible: {stock_prev}, ajuste: {datos.cantidad_ajuste}.",
                code="INSUFFICIENT_STOCK",
            )

        cur.execute(
            """
            UPDATE productos
            SET stock_actual = %s, actualizado_en = NOW()
            WHERE id = %s;
            """,
            (stock_nuevo, datos.producto_id),
        )
        cur.execute(
            """
            INSERT INTO ajustes_stock (
                producto_id, usuario_id, motivo, cantidad_ajuste, observacion
            ) VALUES (%s, %s, %s, %s, %s)
            RETURNING id, producto_id, usuario_id, motivo, cantidad_ajuste,
                      observacion, fecha_ajuste;
            """,
            (
                datos.producto_id,
                usuario_id,
                datos.motivo,
                datos.cantidad_ajuste,
                datos.observacion,
            ),
        )
        ajuste = cur.fetchone()
        if ajuste is None:
            raise AppError("No se pudo recuperar el ajuste de stock recién registrado.")

        cur.execute("SELECT username FROM usuarios WHERE id = %s;", (usuario_id,))
        u_row = cur.fetchone()
        username = str(u_row["username"]) if u_row else ""

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            accion="AJUSTE_STOCK",
            tabla_afectada="ajustes_stock",
            registro_id=ajuste["id"],
            detalle={
                "producto_id": datos.producto_id,
                "motivo": datos.motivo,
                "cantidad_ajuste": str(datos.cantidad_ajuste),
                "stock_anterior": str(stock_prev),
                "stock_resultante": str(stock_nuevo),
                "observacion": datos.observacion,
            },
            ip_origen=ip_origen,
        )

        return {
            **ajuste,
            "producto_nombre": prod["nombre"],
            "usuario_username": username,
            "stock_resultante": stock_nuevo,
        }


def listar_ajustes_stock(
    *,
    producto_id: int | None = None,
    motivo: str | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    _validar_rango_fechas(fecha_desde, fecha_hasta)
    condiciones: list[sql.Composable] = []
    params: list[Any] = []

    if producto_id is not None:
        condiciones.append(sql.SQL("a.producto_id = %s"))
        params.append(producto_id)
    if motivo is not None:
        condiciones.append(sql.SQL("a.motivo = %s"))
        params.append(motivo)
    if fecha_desde is not None:
        condiciones.append(sql.SQL("a.fecha_ajuste >= %s"))
        params.append(datetime.combine(fecha_desde, time.min, tzinfo=_TZ_AR))
    if fecha_hasta is not None:
        condiciones.append(sql.SQL("a.fecha_ajuste < %s"))
        params.append(datetime.combine(fecha_hasta + timedelta(days=1), time.min, tzinfo=_TZ_AR))

    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )
    count_query = sql.SQL("SELECT COUNT(*) AS total FROM ajustes_stock a {where};").format(
        where=where_sql
    )
    data_query = sql.SQL(
        """
        SELECT a.id, a.producto_id, p.nombre AS producto_nombre,
               a.usuario_id, u.username AS usuario_username,
               a.motivo, a.cantidad_ajuste, a.observacion, a.fecha_ajuste
        FROM ajustes_stock a
        JOIN productos p ON p.id = a.producto_id
        JOIN usuarios u ON u.id = a.usuario_id
        {where}
        ORDER BY a.fecha_ajuste DESC, a.id DESC
        LIMIT %s OFFSET %s;
        """
    ).format(where=where_sql)

    with get_db_cursor() as cur:
        cur.execute(count_query, params)
        row_total = cur.fetchone()
        total = int(row_total["total"]) if row_total else 0

        cur.execute(data_query, [*params, limit, offset])
        items = cur.fetchall()

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + len(items)) < total,
    }


def listar_historial_precios(
    producto_id: int,
    *,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute("SELECT id FROM productos WHERE id = %s;", (producto_id,))
        if not cur.fetchone():
            raise NotFoundError(
                f"Producto id={producto_id} no encontrado.",
                code="PRODUCT_NOT_FOUND",
            )
        cur.execute(
            "SELECT COUNT(*) AS total FROM historial_precios WHERE producto_id = %s;",
            (producto_id,),
        )
        row_total = cur.fetchone()
        total = int(row_total["total"]) if row_total else 0

        cur.execute(
            """
            SELECT hp.id, hp.producto_id, hp.usuario_id,
                   u.username AS usuario_username, hp.compra_id,
                   hp.costo_anterior, hp.costo_nuevo,
                   hp.precio_minorista_anterior, hp.precio_minorista_nuevo,
                   hp.precio_mayorista_anterior, hp.precio_mayorista_nuevo,
                   hp.motivo, hp.fecha_cambio
            FROM historial_precios hp
            JOIN usuarios u ON u.id = hp.usuario_id
            WHERE hp.producto_id = %s
            ORDER BY hp.fecha_cambio DESC, hp.id DESC
            LIMIT %s OFFSET %s;
            """,
            (producto_id, limit, offset),
        )
        items = cur.fetchall()

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + len(items)) < total,
    }


def listar_logs_auditoria(
    *,
    usuario_id: int | None = None,
    accion: str | None = None,
    tabla_afectada: str | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    _validar_rango_fechas(fecha_desde, fecha_hasta)
    condiciones: list[sql.Composable] = []
    params: list[Any] = []

    if usuario_id is not None:
        condiciones.append(sql.SQL("la.usuario_id = %s"))
        params.append(usuario_id)
    if accion is not None:
        condiciones.append(sql.SQL("la.accion = %s"))
        params.append(accion.strip().upper())
    if tabla_afectada is not None:
        condiciones.append(sql.SQL("la.tabla_afectada = %s"))
        params.append(tabla_afectada.strip().lower())
    if fecha_desde is not None:
        condiciones.append(sql.SQL("la.fecha_hora >= %s"))
        params.append(datetime.combine(fecha_desde, time.min, tzinfo=_TZ_AR))
    if fecha_hasta is not None:
        condiciones.append(sql.SQL("la.fecha_hora < %s"))
        params.append(datetime.combine(fecha_hasta + timedelta(days=1), time.min, tzinfo=_TZ_AR))

    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )
    count_query = sql.SQL("SELECT COUNT(*) AS total FROM logs_auditoria la {where};").format(
        where=where_sql
    )
    data_query = sql.SQL(
        """
        SELECT la.id, la.usuario_id, u.username AS usuario_username,
               la.terminal_id, la.accion, la.tabla_afectada, la.registro_id,
               la.detalle_json, la.ip_origen::text AS ip_origen, la.fecha_hora
        FROM logs_auditoria la
        LEFT JOIN usuarios u ON u.id = la.usuario_id
        {where}
        ORDER BY la.fecha_hora DESC, la.id DESC
        LIMIT %s OFFSET %s;
        """
    ).format(where=where_sql)

    with get_db_cursor() as cur:
        cur.execute(count_query, params)
        row_total = cur.fetchone()
        total = int(row_total["total"]) if row_total else 0

        cur.execute(data_query, [*params, limit, offset])
        items = cur.fetchall()

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + len(items)) < total,
    }
