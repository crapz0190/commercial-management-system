from decimal import ROUND_HALF_UP, Decimal
from typing import Any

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
from app.schemas.clientes import (
    AbonoClienteCreate,
    ClienteCreate,
    ClienteUpdate,
    DevolucionSaldoFavorCreate,
)


def _q2(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _escapar_like(valor: str) -> str:
    return valor.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def listar_clientes(
    *,
    buscar: str | None = None,
    nivel_confianza: str | None = None,
    con_deuda: bool | None = None,
    solo_activos: bool = True,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    condiciones: list[sql.Composable] = []
    params: list[Any] = []

    if solo_activos:
        condiciones.append(sql.SQL("activo = TRUE"))
    if nivel_confianza is not None:
        condiciones.append(sql.SQL("nivel_confianza = %s"))
        params.append(nivel_confianza)
    if con_deuda is True:
        condiciones.append(sql.SQL("saldo_actual > 0"))
    elif con_deuda is False:
        condiciones.append(sql.SQL("saldo_actual <= 0"))
    if buscar is not None:
        limpio = buscar.strip()
        if limpio:
            patron = f"%{_escapar_like(limpio)}%"
            condiciones.append(
                sql.SQL(
                    r"(nombre ILIKE %s ESCAPE '\' "
                    r"OR COALESCE(apodo_referencia, '') ILIKE %s ESCAPE '\' "
                    r"OR COALESCE(telefono, '') ILIKE %s ESCAPE '\')"
                )
            )
            params.extend([patron, patron, patron])    

    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )
    count_query = sql.SQL("SELECT COUNT(*) AS total FROM clientes {where};").format(
        where=where_sql
    )
    data_query = sql.SQL(
        """
        SELECT id, nombre, apodo_referencia, telefono, nivel_confianza,
               limite_credito, saldo_actual, activo, creado_en
        FROM clientes
        {where}
        ORDER BY nombre ASC, id ASC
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


def obtener_cliente(cliente_id: int) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, nombre, apodo_referencia, telefono, nivel_confianza,
                   limite_credito, saldo_actual, activo, creado_en
            FROM clientes
            WHERE id = %s;
            """,
            (cliente_id,),
        )
        cli = cur.fetchone()
        if not cli:
            raise NotFoundError(
                f"Cliente id={cliente_id} no encontrado.",
                code="CLIENT_NOT_FOUND",
            )
        return cli


def crear_cliente(
    datos: ClienteCreate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    try:
        with get_db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO clientes (
                    nombre, apodo_referencia, telefono, nivel_confianza, limite_credito
                ) VALUES (%s, %s, %s, %s, %s)
                RETURNING id, nombre, apodo_referencia, telefono, nivel_confianza,
                          limite_credito, saldo_actual, activo, creado_en;
                """,
                (
                    datos.nombre,
                    datos.apodo_referencia,
                    datos.telefono,
                    datos.nivel_confianza,
                    datos.limite_credito,
                ),
            )
            cli = cur.fetchone()
            if cli is None:
                raise AppError("No se pudo recuperar el cliente recién creado.")
            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="CREAR_CLIENTE",
                tabla_afectada="clientes",
                registro_id=cli["id"],
                detalle={
                    "nombre": cli["nombre"],
                    "nivel_confianza": cli["nivel_confianza"],
                    "limite_credito": str(cli["limite_credito"]),
                },
                ip_origen=ip_origen,
            )
            return cli
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            "Ya existe un cliente registrado con ese teléfono.",
            code="CLIENT_PHONE_EXISTS",
        ) from exc


def actualizar_cliente(
    cliente_id: int,
    datos: ClienteUpdate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    cambios = datos.model_dump(exclude_unset=True)
    set_cols: list[sql.Composable] = []
    params: list[Any] = []
    for col in (
        "nombre",
        "apodo_referencia",
        "telefono",
        "nivel_confianza",
        "limite_credito",
        "activo",
    ):
        if col in cambios:
            set_cols.append(sql.SQL("{} = %s").format(sql.Identifier(col)))
            params.append(cambios[col])

    query = sql.SQL(
        """
        UPDATE clientes
        SET {sets}
        WHERE id = %s
        RETURNING id, nombre, apodo_referencia, telefono, nivel_confianza,
                  limite_credito, saldo_actual, activo, creado_en;
        """
    ).format(sets=sql.SQL(", ").join(set_cols))

    try:
        with get_db_cursor() as cur:
            cur.execute("SELECT id FROM clientes WHERE id = %s FOR UPDATE;", (cliente_id,))
            if not cur.fetchone():
                raise NotFoundError(
                    f"Cliente id={cliente_id} no encontrado.",
                    code="CLIENT_NOT_FOUND",
                )
            cur.execute(query, [*params, cliente_id])
            cli = cur.fetchone()
            if cli is None:
                raise AppError("No se pudo actualizar el cliente.")
            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="ACTUALIZAR_CLIENTE",
                tabla_afectada="clientes",
                registro_id=cliente_id,
                detalle={k: str(v) if isinstance(v, Decimal) else v for k, v in cambios.items()},
                ip_origen=ip_origen,
            )
            return cli
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            "Ya existe otro cliente registrado con ese teléfono.",
            code="CLIENT_PHONE_EXISTS",
        ) from exc


def listar_movimientos_cliente(
    cliente_id: int,
    *,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute("SELECT id FROM clientes WHERE id = %s;", (cliente_id,))
        if not cur.fetchone():
            raise NotFoundError(
                f"Cliente id={cliente_id} no encontrado.",
                code="CLIENT_NOT_FOUND",
            )
        cur.execute(
            "SELECT COUNT(*) AS total FROM movimientos_cuenta_cliente WHERE cliente_id = %s;",
            (cliente_id,),
        )
        row_total = cur.fetchone()
        total = int(row_total["total"]) if row_total else 0

        cur.execute(
            """
            SELECT m.id, m.cliente_id, m.venta_id, m.turno_caja_id,
                   m.usuario_id, u.username AS usuario_username,
                   m.tipo_movimiento, m.monto, m.saldo_resultante,
                   m.observacion, m.fecha_hora
            FROM movimientos_cuenta_cliente m
            JOIN usuarios u ON u.id = m.usuario_id
            WHERE m.cliente_id = %s
            ORDER BY m.fecha_hora DESC, m.id DESC
            LIMIT %s OFFSET %s;
            """,
            (cliente_id, limit, offset),
        )
        items = cur.fetchall()

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + len(items)) < total,
    }


def registrar_abono_cliente(
    cliente_id: int,
    datos: AbonoClienteCreate,
    *,
    usuario_id: int,
    es_admin: bool = False,
    incluir_comisiones: bool = False,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Registra un cobro de fiado/entrega a cuenta e impacta caja con snapshot de comisión."""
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
                "No podés registrar cobros en un turno abierto por otro operador.",
                code="SHIFT_OWNERSHIP_REQUIRED",
            )
        if turno["estado"] != "abierta":
            raise BusinessRuleError(
                "El turno de caja seleccionado se encuentra cerrado.",
                code="SHIFT_CLOSED",
            )

        cur.execute(
            """
            SELECT medio_pago, comision_bancaria_pct
            FROM config_medios_pago
            WHERE medio_pago = %s 
                AND activo = TRUE 
                AND medio_pago NOT IN ('cuenta_corriente', 'saldo_a_favor');
            """,
            (datos.medio_pago,),
        )
        mp = cur.fetchone()
        if not mp:
            raise BusinessRuleError(
                f"Medio de pago inválido o inactivo: {datos.medio_pago}.",
                code="INVALID_PAYMENT_METHOD",
            )
        comision_pct = Decimal(mp["comision_bancaria_pct"])

        cur.execute(
            """
            SELECT id, nombre, saldo_actual, activo
            FROM clientes
            WHERE id = %s
            FOR UPDATE;
            """,
            (cliente_id,),
        )
        cli = cur.fetchone()
        if not cli:
            raise NotFoundError(
                f"Cliente id={cliente_id} no encontrado.",
                code="CLIENT_NOT_FOUND",
            )
        if not cli["activo"]:
            raise BusinessRuleError(
                "El cliente se encuentra inactivo.",
                code="CLIENT_INACTIVE",
            )

        saldo_prev = _q2(Decimal(cli["saldo_actual"]))
        monto = _q2(datos.monto)
        saldo_nuevo = _q2(saldo_prev - monto)
        obs = datos.observacion or f"Cobro cuenta corriente ({datos.medio_pago})"

        cur.execute(
            "UPDATE clientes SET saldo_actual = %s WHERE id = %s;",
            (saldo_nuevo, cliente_id),
        )
        cur.execute(
            """
            INSERT INTO movimientos_cuenta_cliente (
                cliente_id, venta_id, turno_caja_id, usuario_id,
                tipo_movimiento, monto, saldo_resultante, observacion
            ) VALUES (%s, NULL, %s, %s, 'abono_pago', %s, %s, %s)
            RETURNING id, fecha_hora;
            """,
            (cliente_id, datos.turno_caja_id, usuario_id, monto, saldo_nuevo, obs),
        )
        mov_cuenta = cur.fetchone()
        if mov_cuenta is None:
            raise AppError("No se pudo registrar el movimiento en cuenta corriente.")

        desc_caja = f"Cobro fiado: {cli['nombre']}"
        if datos.observacion:
            desc_caja = f"{desc_caja} ({datos.observacion})"
        desc_caja = desc_caja[:200]

        cur.execute(
            """
            INSERT INTO movimientos_caja (
                turno_caja_id, usuario_id, tipo_movimiento, categoria_gasto,
                descripcion, medio_pago, monto, estado,
                comision_pct_aplicada, movimiento_cuenta_id
            ) VALUES (%s, %s, 'cobro_fiado', NULL, %s, %s, %s, 'activa', %s, %s)
            RETURNING id;
            """,
            (
                datos.turno_caja_id,
                usuario_id,
                desc_caja,
                datos.medio_pago,
                monto,
                comision_pct,
                mov_cuenta["id"],
            ),
        )
        mov_caja = cur.fetchone()
        if mov_caja is None:
            raise AppError("No se pudo registrar el ingreso en caja.")

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            terminal_id=turno["terminal_id"],
            accion="REGISTRAR_ABONO_CLIENTE",
            tabla_afectada="movimientos_cuenta_cliente",
            registro_id=mov_cuenta["id"],
            detalle={
                "cliente_id": cliente_id,
                "medio_pago": datos.medio_pago,
                "monto": str(monto),
                "saldo_anterior": str(saldo_prev),
                "saldo_resultante": str(saldo_nuevo),
                "movimiento_caja_id": mov_caja["id"],
            },
            ip_origen=ip_origen,
        )

        respuesta: dict[str, Any] = {
            "movimiento_cuenta_id": mov_cuenta["id"],
            "movimiento_caja_id": mov_caja["id"],
            "cliente_id": cliente_id,
            "turno_caja_id": datos.turno_caja_id,
            "medio_pago": datos.medio_pago,
            "monto": monto,
            "saldo_anterior": saldo_prev,
            "saldo_resultante": saldo_nuevo,
            "fecha_hora": mov_cuenta["fecha_hora"],
        }
        if incluir_comisiones:
            respuesta["comision_pct_aplicada"] = comision_pct
        return respuesta


def registrar_devolucion_saldo_favor(
    cliente_id: int,
    datos: DevolucionSaldoFavorCreate,
    *,
    usuario_id: int,
    es_admin: bool = False,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Devuelve saldo a favor al cliente e impacta caja y cuenta corriente de forma atómica."""
    if not es_admin:
        raise ForbiddenError(
            "Solo un Administrador puede registrar devoluciones de saldo a favor.",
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
              AND medio_pago IN ('efectivo', 'transferencia');
            """,
            (datos.medio_pago,),
        )
        if not cur.fetchone():
            raise BusinessRuleError(
                f"Medio de pago inválido o inactivo para devolución: {datos.medio_pago}.",
                code="INVALID_PAYMENT_METHOD",
            )

        cur.execute(
            """
            SELECT id, nombre, saldo_actual, activo
            FROM clientes
            WHERE id = %s
            FOR UPDATE;
            """,
            (cliente_id,),
        )
        cli = cur.fetchone()
        if not cli:
            raise NotFoundError(
                f"Cliente id={cliente_id} no encontrado.",
                code="CLIENT_NOT_FOUND",
            )
        if not cli["activo"]:
            raise BusinessRuleError(
                "El cliente se encuentra inactivo.",
                code="CLIENT_INACTIVE",
            )

        saldo_prev = _q2(Decimal(cli["saldo_actual"]))
        saldo_favor_disp = -saldo_prev if saldo_prev < 0 else Decimal("0.00")
        monto = _q2(datos.monto)
        if monto > saldo_favor_disp:
            raise BusinessRuleError(
                f"Saldo a favor insuficiente (disponible: ${saldo_favor_disp}).",
                code="INSUFFICIENT_STORE_CREDIT",
            )
        saldo_nuevo = _q2(saldo_prev + monto)
        obs = (datos.observacion or f"Devolución saldo a favor ({datos.medio_pago})")[:200]

        cur.execute(
            "UPDATE clientes SET saldo_actual = %s WHERE id = %s;",
            (saldo_nuevo, cliente_id),
        )
        cur.execute(
            """
            INSERT INTO movimientos_cuenta_cliente (
                cliente_id, venta_id, turno_caja_id, usuario_id,
                tipo_movimiento, monto, saldo_resultante, observacion
            ) VALUES (%s, NULL, %s, %s, 'saldo_favor_devolucion', %s, %s, %s)
            RETURNING id, fecha_hora;
            """,
            (cliente_id, datos.turno_caja_id, usuario_id, monto, saldo_nuevo, obs),
        )
        mov_cuenta = cur.fetchone()
        if mov_cuenta is None:
            raise AppError("No se pudo registrar el movimiento en cuenta corriente.")

        desc_caja = f"Devolución saldo a favor: {cli['nombre']}"
        if datos.observacion:
            desc_caja = f"{desc_caja} ({datos.observacion})"
        desc_caja = desc_caja[:200]

        cur.execute(
            """
            INSERT INTO movimientos_caja (
                turno_caja_id, usuario_id, tipo_movimiento, categoria_gasto,
                descripcion, medio_pago, monto, estado,
                comision_pct_aplicada, movimiento_cuenta_id
            ) VALUES (%s, %s, 'saldo_favor_devolucion', NULL, %s, %s, %s, 'activa', 0.00, %s)
            RETURNING id;
            """,
            (
                datos.turno_caja_id,
                usuario_id,
                desc_caja,
                datos.medio_pago,
                monto,
                mov_cuenta["id"],
            ),
        )
        mov_caja = cur.fetchone()
        if mov_caja is None:
            raise AppError("No se pudo registrar el egreso en caja.")

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            terminal_id=turno["terminal_id"],
            accion="REGISTRAR_DEVOLUCION_SALDO_FAVOR",
            tabla_afectada="movimientos_cuenta_cliente",
            registro_id=mov_cuenta["id"],
            detalle={
                "cliente_id": cliente_id,
                "medio_pago": datos.medio_pago,
                "monto": str(monto),
                "saldo_anterior": str(saldo_prev),
                "saldo_resultante": str(saldo_nuevo),
                "movimiento_caja_id": mov_caja["id"],
            },
            ip_origen=ip_origen,
        )

        return {
            "movimiento_cuenta_id": mov_cuenta["id"],
            "movimiento_caja_id": mov_caja["id"],
            "cliente_id": cliente_id,
            "turno_caja_id": datos.turno_caja_id,
            "medio_pago": datos.medio_pago,
            "monto": monto,
            "saldo_anterior": saldo_prev,
            "saldo_resultante": saldo_nuevo,
            "fecha_hora": mov_cuenta["fecha_hora"],
        }

