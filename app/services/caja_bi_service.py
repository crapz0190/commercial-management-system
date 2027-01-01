from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg
from psycopg import errors as pg_errors
from psycopg import sql

from app.core.dates import TZ_AR as _TZ_AR
from app.core.exceptions import (
    AppError,
    BusinessRuleError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.core.security import registrar_auditoria
from app.database import get_db_cursor
from app.schemas.caja_bi import (
    AperturaCajaRequest,
    CierreCajaRequest,
    MovimientoCajaCreate,
)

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


def _calcular_resumen_efectivo_turno(
    cur: psycopg.Cursor[dict[str, Any]],
    turno_id: int,
    monto_inicial: Decimal,
) -> dict[str, Decimal]:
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
    devoluciones_efectivo = _obtener_total(
        cur,
        """
        SELECT COALESCE(SUM(monto), 0) AS total
        FROM movimientos_caja
        WHERE turno_caja_id = %s
          AND estado = 'activa'
          AND medio_pago = 'efectivo'
          AND tipo_movimiento = 'saldo_favor_devolucion';
        """,
        (turno_id,),
    )
    efectivo_esperado = _q2(
        monto_inicial
        + ventas_efectivo
        + cobros_fiado_efectivo
        - egresos_efectivo
        - devoluciones_efectivo
    )
    return {
        "ventas_efectivo": ventas_efectivo,
        "gastos_y_retiros_efectivo": egresos_efectivo,
        "cobros_fiado_efectivo": cobros_fiado_efectivo,
        "devoluciones_saldo_favor_efectivo": devoluciones_efectivo,
        "efectivo_esperado": efectivo_esperado,
    }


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


def obtener_turno_actual(
    *,
    solicitante_id: int,
    es_admin: bool,
    terminal_id: str | None = None,
) -> dict[str, Any]:
    with get_db_cursor() as cur:
        if terminal_id is not None:
            cur.execute(
                """
                SELECT tc.id, tc.terminal_id, tc.usuario_id, u.username AS usuario_username,
                       tc.fecha_apertura, tc.monto_inicial_efectivo, tc.fecha_cierre,
                       tc.efectivo_declarado_cierre, tc.estado
                FROM turnos_caja tc
                JOIN usuarios u ON u.id = tc.usuario_id
                WHERE tc.terminal_id = %s AND tc.estado = 'abierta'
                LIMIT 1;
                """,
                (terminal_id.strip().upper(),),
            )
        else:
            cur.execute(
                """
                SELECT tc.id, tc.terminal_id, tc.usuario_id, u.username AS usuario_username,
                       tc.fecha_apertura, tc.monto_inicial_efectivo, tc.fecha_cierre,
                       tc.efectivo_declarado_cierre, tc.estado
                FROM turnos_caja tc
                JOIN usuarios u ON u.id = tc.usuario_id
                WHERE tc.usuario_id = %s AND tc.estado = 'abierta'
                ORDER BY tc.id DESC
                LIMIT 1;
                """,
                (solicitante_id,),
            )
        turno = cur.fetchone()
        if not turno:
            raise NotFoundError(
                "No hay un turno abierto para el criterio indicado.",
                code="OPEN_SHIFT_NOT_FOUND",
            )
        if not es_admin and turno["usuario_id"] != solicitante_id:
            raise ForbiddenError(
                "No tenés permiso para consultar el turno abierto de otro operador.",
                code="SHIFT_OWNERSHIP_REQUIRED",
            )

        resumen = _calcular_resumen_efectivo_turno(
            cur,
            int(turno["id"]),
            _q2(Decimal(turno["monto_inicial_efectivo"])),
        )
        return {**turno, **resumen}


def listar_turnos(
    *,
    solicitante_id: int,
    es_admin: bool,
    terminal_id: str | None = None,
    estado: str | None = None,
    usuario_id: int | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    if not es_admin:
        if usuario_id is not None and usuario_id != solicitante_id:
            raise ForbiddenError(
                "No tenés permiso para consultar turnos de otro operador.",
                code="SHIFT_SCOPE_FORBIDDEN",
            )
        usuario_filtro: int | None = solicitante_id
    else:
        usuario_filtro = usuario_id

    condiciones: list[sql.Composable] = []
    params: list[Any] = []
    if usuario_filtro is not None:
        condiciones.append(sql.SQL("tc.usuario_id = %s"))
        params.append(usuario_filtro)
    if terminal_id is not None:
        condiciones.append(sql.SQL("tc.terminal_id = %s"))
        params.append(terminal_id.strip().upper())
    if estado is not None:
        condiciones.append(sql.SQL("tc.estado = %s"))
        params.append(estado)

    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )
    count_query = sql.SQL("SELECT COUNT(*) AS total FROM turnos_caja tc {where};").format(
        where=where_sql
    )
    data_query = sql.SQL(
        """
        SELECT tc.id, tc.terminal_id, tc.usuario_id, u.username AS usuario_username,
               tc.fecha_apertura, tc.monto_inicial_efectivo, tc.fecha_cierre,
               tc.efectivo_declarado_cierre, tc.estado
        FROM turnos_caja tc
        JOIN usuarios u ON u.id = tc.usuario_id
        {where}
        ORDER BY tc.fecha_apertura DESC, tc.id DESC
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

        monto_inicial = _q2(Decimal(turno["monto_inicial_efectivo"]))
        resumen = _calcular_resumen_efectivo_turno(cur, turno_id, monto_inicial)
        efectivo_esperado = resumen["efectivo_esperado"]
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
            "ventas_efectivo": resumen["ventas_efectivo"],
            "gastos_y_retiros_efectivo": resumen["gastos_y_retiros_efectivo"],
            "cobros_fiado_efectivo": resumen["cobros_fiado_efectivo"],
            "devoluciones_saldo_favor_efectivo": resumen["devoluciones_saldo_favor_efectivo"],
            "efectivo_esperado": efectivo_esperado,
            "efectivo_declarado_cierre": declarado,
            "diferencia": diferencia,
            "estado": cierre["estado"],
            "fecha_cierre": cierre["fecha_cierre"],
        }


def registrar_movimiento_caja(
    datos: MovimientoCajaCreate,
    *,
    usuario_id: int,
    es_admin: bool = False,
    incluir_comisiones: bool = False,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    if datos.tipo_movimiento == "retiro_dueno" and not es_admin:
        raise ForbiddenError(
            "Solo un Administrador puede registrar retiros del dueño.",
            code="ADMIN_REQUIRED",
        )

    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, terminal_id, usuario_id, estado
            FROM turnos_caja
            WHERE id = %s
            FOR SHARE;
            """,
            (datos.turno_caja_id,),
        )
        turno = cur.fetchone()
        if not turno:
            raise NotFoundError(
                f"Turno de caja id={datos.turno_caja_id} no encontrado.",
                code="SHIFT_NOT_FOUND",
            )
        if not es_admin and turno["usuario_id"] != usuario_id:
            raise ForbiddenError(
                "No podés registrar movimientos en un turno abierto por otro operador.",
                code="SHIFT_OWNERSHIP_REQUIRED",
            )
        if turno["estado"] != "abierta":
            raise BusinessRuleError(
                "El turno de caja seleccionado se encuentra cerrado.",
                code="SHIFT_CLOSED",
            )

        cur.execute(
            """
            SELECT medio_pago
            FROM config_medios_pago
            WHERE medio_pago = %s 
                AND activo = TRUE 
                AND medio_pago NOT IN ('cuenta_corriente', 'saldo_a_favor');
            """,
            (datos.medio_pago,),
        )
        if not cur.fetchone():
            raise BusinessRuleError(
                f"Medio de pago inválido o inactivo: {datos.medio_pago}.",
                code="INVALID_PAYMENT_METHOD",
            )

        col_comision = sql.SQL(", comision_pct_aplicada") if incluir_comisiones else sql.SQL("")
        insert_query = sql.SQL(
            """
            INSERT INTO movimientos_caja (
                turno_caja_id, usuario_id, tipo_movimiento, categoria_gasto,
                descripcion, medio_pago, monto, estado, comision_pct_aplicada
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'activa', 0.00)
            RETURNING id, turno_caja_id, usuario_id, tipo_movimiento, categoria_gasto,
                      descripcion, medio_pago, monto{col_comision}, estado,
                      movimiento_cuenta_id, anulada_por, anulada_en, motivo_anulacion, fecha_hora;
            """
        ).format(col_comision=col_comision)
        cur.execute(
            insert_query,
            (
                datos.turno_caja_id,
                usuario_id,
                datos.tipo_movimiento,
                datos.categoria_gasto,
                datos.descripcion,
                datos.medio_pago,
                _q2(datos.monto),
            ),
        )
        mov = cur.fetchone()
        if mov is None:
            raise AppError("No se pudo recuperar el movimiento de caja recién registrado.")

        cur.execute("SELECT username FROM usuarios WHERE id = %s;", (usuario_id,))
        u_row = cur.fetchone()
        username = str(u_row["username"]) if u_row else ""

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            terminal_id=turno["terminal_id"],
            accion="REGISTRAR_MOVIMIENTO_CAJA",
            tabla_afectada="movimientos_caja",
            registro_id=mov["id"],
            detalle={
                "tipo_movimiento": datos.tipo_movimiento,
                "medio_pago": datos.medio_pago,
                "monto": str(_q2(datos.monto)),
                "descripcion": datos.descripcion,
            },
            ip_origen=ip_origen,
        )
        return {**mov, "terminal_id": turno["terminal_id"], "usuario_username": username}


def listar_movimientos_caja(
    *,
    solicitante_id: int,
    es_admin: bool,
    incluir_comisiones: bool = False,
    turno_caja_id: int | None = None,
    tipo_movimiento: str | None = None,
    estado: str | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    if fecha_desde is not None and fecha_hasta is not None and fecha_desde > fecha_hasta:
        raise BusinessRuleError(
            "fecha_desde no puede ser mayor que fecha_hasta.",
            code="INVALID_DATE_RANGE",
        )

    condiciones: list[sql.Composable] = []
    params: list[Any] = []
    if not es_admin:
        condiciones.append(sql.SQL("tc.usuario_id = %s"))
        params.append(solicitante_id)
    if turno_caja_id is not None:
        condiciones.append(sql.SQL("mc.turno_caja_id = %s"))
        params.append(turno_caja_id)
    if tipo_movimiento is not None:
        condiciones.append(sql.SQL("mc.tipo_movimiento = %s"))
        params.append(tipo_movimiento)
    if estado is not None:
        condiciones.append(sql.SQL("mc.estado = %s"))
        params.append(estado)
    if fecha_desde is not None:
        condiciones.append(sql.SQL("mc.fecha_hora >= %s"))
        params.append(datetime.combine(fecha_desde, time.min, tzinfo=_TZ_AR))
    if fecha_hasta is not None:
        condiciones.append(sql.SQL("mc.fecha_hora < %s"))
        params.append(datetime.combine(fecha_hasta + timedelta(days=1), time.min, tzinfo=_TZ_AR))

    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )
    count_query = sql.SQL(
        """
        SELECT COUNT(*) AS total
        FROM movimientos_caja mc
        JOIN turnos_caja tc ON tc.id = mc.turno_caja_id
        {where};
        """
    ).format(where=where_sql)
    col_comision = sql.SQL(", mc.comision_pct_aplicada") if incluir_comisiones else sql.SQL("")
    data_query = sql.SQL(
        """
        SELECT mc.id, mc.turno_caja_id, tc.terminal_id,
               mc.usuario_id, u.username AS usuario_username,
               mc.tipo_movimiento, mc.categoria_gasto, mc.descripcion,
               mc.medio_pago, mc.monto{col_comision}, mc.estado,
               mc.movimiento_cuenta_id, mc.anulada_por, mc.anulada_en,
               mc.motivo_anulacion, mc.fecha_hora
        FROM movimientos_caja mc
        JOIN turnos_caja tc ON tc.id = mc.turno_caja_id
        JOIN usuarios u ON u.id = mc.usuario_id
        {where}
        ORDER BY mc.fecha_hora DESC, mc.id DESC
        LIMIT %s OFFSET %s;
        """
    ).format(col_comision=col_comision, where=where_sql)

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


def anular_movimiento_caja(
    movimiento_id: int,
    motivo: str,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Anula un movimiento de caja y revierte cuenta corriente si era cobro o devolución."""
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, turno_caja_id, tipo_movimiento, monto, estado, movimiento_cuenta_id
            FROM movimientos_caja
            WHERE id = %s
            FOR UPDATE;
            """,
            (movimiento_id,),
        )
        mov = cur.fetchone()
        if not mov:
            raise NotFoundError(
                f"Movimiento de caja id={movimiento_id} no encontrado.",
                code="CASH_MOVEMENT_NOT_FOUND",
            )
        if mov["estado"] == "anulada":
            raise ConflictError(
                f"El movimiento de caja id={movimiento_id} ya se encuentra anulado.",
                code="CASH_MOVEMENT_ALREADY_VOIDED",
            )

        cur.execute(
            "SELECT terminal_id, estado FROM turnos_caja WHERE id = %s FOR SHARE;",
            (mov["turno_caja_id"],),
        )
        turno = cur.fetchone()
        terminal_id = turno["terminal_id"] if turno else None
        turno_estaba_cerrado = bool(turno and turno["estado"] == "cerrada")

        reversion_cuenta_id: int | None = None
        if (
            mov["tipo_movimiento"] in ("cobro_fiado", "saldo_favor_devolucion")
            and mov["movimiento_cuenta_id"] is not None
        ):
            cur.execute(
                """
                SELECT id, cliente_id, monto
                FROM movimientos_cuenta_cliente
                WHERE id = %s
                FOR UPDATE;
                """,
                (mov["movimiento_cuenta_id"],),
            )
            mov_cli = cur.fetchone()
            if mov_cli is not None:
                cur.execute(
                    "SELECT id, saldo_actual FROM clientes WHERE id = %s FOR UPDATE;",
                    (mov_cli["cliente_id"],),
                )
                cli = cur.fetchone()
                if cli is not None:
                    monto_rev = _q2(Decimal(mov_cli["monto"]))
                    if mov["tipo_movimiento"] == "cobro_fiado":
                        nuevo_saldo = _q2(Decimal(cli["saldo_actual"]) + monto_rev)
                        obs = f"Anulación cobro fiado caja #{movimiento_id}: {motivo}"[:200]
                    else:
                        nuevo_saldo = _q2(Decimal(cli["saldo_actual"]) - monto_rev)
                        obs = (
                            f"Anulación devolución saldo a favor caja #{movimiento_id}: {motivo}"
                        )[:200]
                    cur.execute(
                        "UPDATE clientes SET saldo_actual = %s WHERE id = %s;",
                        (nuevo_saldo, cli["id"]),
                    )
                    cur.execute(
                        """
                        INSERT INTO movimientos_cuenta_cliente (
                            cliente_id, venta_id, turno_caja_id, usuario_id,
                            tipo_movimiento, monto, saldo_resultante, observacion
                        ) VALUES (%s, NULL, %s, %s, 'reversion_anulacion', %s, %s, %s)
                        RETURNING id;
                        """,
                        (
                            cli["id"],
                            mov["turno_caja_id"],
                            usuario_id,
                            monto_rev,
                            nuevo_saldo,
                            obs,
                        ),
                    )
                    rev_row = cur.fetchone()
                    if rev_row is not None:
                        reversion_cuenta_id = int(rev_row["id"])


        cur.execute(
            """
            UPDATE movimientos_caja
            SET estado = 'anulada',
                anulada_por = %s,
                anulada_en = NOW(),
                motivo_anulacion = %s
            WHERE id = %s
            RETURNING id, turno_caja_id, usuario_id, tipo_movimiento, categoria_gasto,
                      descripcion, medio_pago, monto, comision_pct_aplicada, estado,
                      movimiento_cuenta_id, anulada_por, anulada_en, motivo_anulacion, fecha_hora;
            """,
            (usuario_id, motivo, movimiento_id),
        )
        actualizado = cur.fetchone()
        if actualizado is None:
            raise AppError("No se pudo actualizar el movimiento de caja.")

        cur.execute(
            "SELECT username FROM usuarios WHERE id = %s;",
            (actualizado["usuario_id"],),
        )
        u_row = cur.fetchone()
        username = str(u_row["username"]) if u_row else ""

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            terminal_id=terminal_id,
            accion="ANULAR_MOVIMIENTO_CAJA",
            tabla_afectada="movimientos_caja",
            registro_id=movimiento_id,
            detalle={
                "tipo_movimiento": mov["tipo_movimiento"],
                "monto": str(mov["monto"]),
                "motivo": motivo,
                "turno_estaba_cerrado": turno_estaba_cerrado,
                "reversion_cuenta_id": reversion_cuenta_id,
            },
            ip_origen=ip_origen,
        )
        return {**actualizado, "terminal_id": terminal_id, "usuario_username": username}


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
