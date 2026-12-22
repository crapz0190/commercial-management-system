from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg
from psycopg import errors as pg_errors
from psycopg import sql

from app.core.exceptions import (
    AppError,
    BusinessRuleError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.core.security import registrar_auditoria
from app.database import get_db_cursor
from app.schemas.caja_bi import AperturaCajaRequest, CierreCajaRequest

_VISTAS_PERMITIDAS: dict[str, tuple[str, str]] = {
    "resumen-financiero": ("vw_resumen_financiero_diario", "fecha DESC"),
    "top-productos": ("vw_top_50_productos", "margen_total_generado DESC, facturacion_total DESC"),
    "top-productos-30d": (
        "vw_top_productos_30d",
        "margen_total_generado DESC, facturacion_total DESC",
    ),
    "cuentas-por-cobrar": ("vw_cuentas_por_cobrar", "deuda_pendiente DESC"),
    "balance-mensual": ("vw_balance_ingresos_vs_egresos", "mes DESC"),
}


def _q2(valor: Decimal | None) -> Decimal:
    return (valor or Decimal("0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _obtener_total(
    cur: psycopg.Cursor[dict[str, Any]],
    query: str,
    params: tuple[Any, ...],
) -> Decimal:
    cur.execute(query, params)
    row = cur.fetchone()
    if row is None:
        return Decimal("0.00")
    return _q2(Decimal(row["total"]))


def abrir_turno(
    datos: AperturaCajaRequest,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Abre un turno; la unicidad por terminal la blinda el índice uq_turno_abierto_terminal."""
    try:
        with get_db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO turnos_caja (terminal_id, usuario_id, monto_inicial_efectivo, estado)
                VALUES (%s, %s, %s, 'abierta')
                RETURNING id, terminal_id, usuario_id, fecha_apertura,
                          monto_inicial_efectivo, fecha_cierre, efectivo_declarado_cierre, estado;
                """,
                (datos.terminal_id, usuario_id, datos.monto_inicial_efectivo),
            )
            turno = cur.fetchone()
            if turno is None:
                raise AppError("No se pudo recuperar el turno recién abierto.")
            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                terminal_id=datos.terminal_id,
                accion="ABRIR_TURNO_CAJA",
                tabla_afectada="turnos_caja",
                registro_id=turno["id"],
                detalle={"monto_inicial_efectivo": str(datos.monto_inicial_efectivo)},
                ip_origen=ip_origen,
            )
            return turno
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            f"La terminal {datos.terminal_id} ya tiene un turno abierto.",
            code="SHIFT_ALREADY_OPEN",
        ) from exc


def cerrar_turno(
    turno_id: int,
    datos: CierreCajaRequest,
    usuario_id: int,
    ip_origen: str | None = None,
    *,
    es_admin: bool = False,
) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, terminal_id, usuario_id, monto_inicial_efectivo, estado
            FROM turnos_caja
            WHERE id = %s FOR UPDATE;
            """,
            (turno_id,),
        )
        turno = cur.fetchone()
        if not turno:
            raise NotFoundError(
                f"Turno de caja id={turno_id} no encontrado.",
                code="SHIFT_NOT_FOUND",
            )
        if not es_admin and turno["usuario_id"] != usuario_id:
            raise ForbiddenError(
                "Solo el operador del turno o un Administrador puede cerrarlo.",
                code="SHIFT_OWNERSHIP_REQUIRED",
            )
        if turno["estado"] != "abierta":
            raise ConflictError(
                "Este turno de caja ya se encuentra cerrado.",
                code="SHIFT_ALREADY_CLOSED",
            )

        ventas_efectivo = _obtener_total(
            cur,
            """
            SELECT COALESCE(SUM(pv.monto), 0) AS total
            FROM pagos_venta pv
            JOIN ventas v ON v.id = pv.venta_id
            WHERE v.turno_caja_id = %s
              AND v.estado = 'completada'
              AND pv.medio_pago = 'efectivo';
            """,
            (turno_id,),
        )
        egresos_efectivo = _obtener_total(
            cur,
            """
            SELECT COALESCE(SUM(monto), 0) AS total
            FROM movimientos_caja
            WHERE turno_caja_id = %s
              AND estado = 'activa'
              AND medio_pago = 'efectivo'
              AND tipo_movimiento IN ('gasto_operativo', 'retiro_dueno');
            """,
            (turno_id,),
        )
        cobros_fiado_efectivo = _obtener_total(
            cur,
            """
            SELECT COALESCE(SUM(monto), 0) AS total
            FROM movimientos_caja
            WHERE turno_caja_id = %s
              AND estado = 'activa'
              AND medio_pago = 'efectivo'
              AND tipo_movimiento = 'cobro_fiado';
            """,
            (turno_id,),
        )

        monto_inicial = _q2(Decimal(turno["monto_inicial_efectivo"]))
        efectivo_esperado = _q2(
            monto_inicial + ventas_efectivo + cobros_fiado_efectivo - egresos_efectivo
        )
        declarado = _q2(datos.efectivo_declarado_cierre)
        diferencia = _q2(declarado - efectivo_esperado)

        cur.execute(
            """
            UPDATE turnos_caja
            SET estado = 'cerrada',
                fecha_cierre = NOW(),
                efectivo_declarado_cierre = %s
            WHERE id = %s
            RETURNING fecha_cierre, estado;
            """,
            (declarado, turno_id),
        )
        cierre = cur.fetchone()
        if cierre is None:
            raise AppError(f"No se pudo recuperar el cierre del turno id={turno_id}.")

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            terminal_id=turno["terminal_id"],
            accion="CERRAR_TURNO_CAJA",
            tabla_afectada="turnos_caja",
            registro_id=turno_id,
            detalle={
                "efectivo_esperado": str(efectivo_esperado),
                "efectivo_declarado": str(declarado),
                "diferencia": str(diferencia),
            },
            ip_origen=ip_origen,
        )

        return {
            "turno_id": turno["id"],
            "terminal_id": turno["terminal_id"],
            "monto_inicial_efectivo": monto_inicial,
            "ventas_efectivo": ventas_efectivo,
            "gastos_y_retiros_efectivo": egresos_efectivo,
            "cobros_fiado_efectivo": cobros_fiado_efectivo,
            "efectivo_esperado": efectivo_esperado,
            "efectivo_declarado_cierre": declarado,
            "diferencia": diferencia,
            "estado": cierre["estado"],
            "fecha_cierre": cierre["fecha_cierre"],
        }


def consultar_vista_bi(nombre_vista: str, limite: int = 100) -> dict[str, Any]:
    """Consulta segura (whitelist estricta + ORDER BY determinístico) sobre vistas BI."""
    config = _VISTAS_PERMITIDAS.get(nombre_vista)
    if config is None:
        raise BusinessRuleError(
            f"Vista BI no permitida: {nombre_vista}.",
            code="INVALID_BI_VIEW",
        )
    vista_sql, order_sql = config
    query = sql.SQL("SELECT * FROM {vista} ORDER BY {orden} LIMIT %s;").format(
        vista=sql.Identifier(vista_sql),
        orden=sql.SQL(order_sql),  # noqa: S608 - viene de whitelist fija interna
    )

    with get_db_cursor() as cur:
        cur.execute(query, (limite,))
        filas = cur.fetchall()

    return {
        "vista": vista_sql,
        "total_registros": len(filas),
        "datos": filas,
    }
