from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.database import get_db_cursor
from app.schemas.caja_bi import AperturaCajaRequest, CierreCajaRequest


class CajaNotFoundError(Exception):
    pass


class CajaConflictError(Exception):
    pass


def _q2(valor: Decimal | None) -> Decimal:
    return (valor or Decimal("0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def abrir_turno(datos: AperturaCajaRequest, usuario_id: int) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id FROM turnos_caja
            WHERE terminal_id = %s AND estado = 'abierta';
            """,
            (datos.terminal_id,),
        )
        if cur.fetchone():
            raise CajaConflictError(f"La terminal {datos.terminal_id} ya tiene un turno abierto.")

        cur.execute(
            """
            INSERT INTO turnos_caja (terminal_id, usuario_id, monto_inicial_efectivo, estado)
            VALUES (%s, %s, %s, 'abierta')
            RETURNING id, terminal_id, usuario_id, fecha_apertura,
                      monto_inicial_efectivo, fecha_cierre, efectivo_declarado_cierre, estado;
            """,
            (datos.terminal_id, usuario_id, datos.monto_inicial_efectivo),
        )
        return cur.fetchone()


def cerrar_turno(turno_id: int, datos: CierreCajaRequest) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, terminal_id, monto_inicial_efectivo, estado
            FROM turnos_caja
            WHERE id = %s FOR UPDATE;
            """,
            (turno_id,),
        )
        turno = cur.fetchone()
        if not turno:
            raise CajaNotFoundError(f"Turno de caja id={turno_id} no encontrado.")
        if turno["estado"] != "abierta":
            raise CajaConflictError("Este turno de caja ya se encuentra cerrado.")

        # 1. Ventas cobradas en efectivo en este turno
        cur.execute(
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
        ventas_efectivo = _q2(cur.fetchone()["total"])

        # 2. Gastos operativos y retiros del dueño en efectivo
        cur.execute(
            """
            SELECT COALESCE(SUM(monto), 0) AS total
            FROM movimientos_caja
            WHERE turno_caja_id = %s
              AND medio_pago = 'efectivo'
              AND tipo_movimiento IN ('gasto_operativo', 'retiro_dueno');
            """,
            (turno_id,),
        )
        egresos_efectivo = _q2(cur.fetchone()["total"])

        # 3. Cobros de fiados ingresados en efectivo
        cur.execute(
            """
            SELECT COALESCE(SUM(monto), 0) AS total
            FROM movimientos_caja
            WHERE turno_caja_id = %s
              AND medio_pago = 'efectivo'
              AND tipo_movimiento = 'cobro_fiado';
            """,
            (turno_id,),
        )
        cobros_fiado_efectivo = _q2(cur.fetchone()["total"])

        monto_inicial = _q2(turno["monto_inicial_efectivo"])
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
    """Consulta segura (whitelist estricta) sobre las vistas analíticas SQL."""
    vistas_permitidas = {
        "resumen-financiero": "vw_resumen_financiero_diario",
        "top-productos": "vw_top_50_productos",
        "cuentas-por-cobrar": "vw_cuentas_por_cobrar",
        "balance-mensual": "vw_balance_ingresos_vs_egresos",
    }
    vista_sql = vistas_permitidas.get(nombre_vista)
    if not vista_sql:
        raise ValueError(f"Vista BI no permitida: {nombre_vista}")

    with get_db_cursor() as cur:
        cur.execute(f"SELECT * FROM {vista_sql} LIMIT %s;", (limite,))
        filas = cur.fetchall()

    return {
        "vista": vista_sql,
        "total_registros": len(filas),
        "datos": filas,
    }
