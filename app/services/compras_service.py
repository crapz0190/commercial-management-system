from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from psycopg import errors as pg_errors
from psycopg import sql

from app.config import get_settings
from app.core.dates import hoy_ar
from app.core.exceptions import AppError, BusinessRuleError, ConflictError, NotFoundError
from app.core.security import registrar_auditoria
from app.database import get_db_cursor
from app.schemas.compras import CompraCreate, LoteDesposteCreate, PagoCompraCreate
from app.services.pricing_service import (
    calcular_precio_venta_margen,
    evaluar_actualizacion_precio,
)


def _q2(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _calcular_estado_pago(
    estado: str,
    total_factura: Decimal,
    monto_pagado: Decimal,
) -> str:
    if estado == "anulada":
        return "no_aplica"
    if total_factura == Decimal("0.00") or monto_pagado >= total_factura:
        return "pagada"
    if monto_pagado > Decimal("0.00"):
        return "parcial"
    return "pendiente"


def registrar_compra(
    datos: CompraCreate,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Registra una compra (importes netos sin IVA en v1.9.0), suma stock y recalcula precios."""
    settings = get_settings()
    total_factura_q2 = _q2(datos.total_factura)
    pago_inicial_q2: Decimal | None = None
    if datos.pago_inicial is not None:
        pago_inicial_q2 = _q2(datos.pago_inicial.monto)
        if total_factura_q2 == Decimal("0.00"):
            raise BusinessRuleError(
                "No se puede registrar pago inicial en una factura con total 0.",
                code="INVALID_INITIAL_PAYMENT",
            )
        if pago_inicial_q2 > total_factura_q2:
            raise BusinessRuleError(
                f"El pago inicial ({pago_inicial_q2:.2f}) "
                f"supera el total ({total_factura_q2:.2f}).",
                code="PAYMENT_EXCEEDS_BALANCE",
            )

    try:
        with get_db_cursor() as cur:
            factor_ajuste = (
                datos.total_factura / datos.subtotal_neto
                if datos.subtotal_neto > 0
                else Decimal("1.00")
            )

            # Bloquear solo filas de productos ordenadas por ID (evita deadlocks
            # y no serializa compras concurrentes de la misma categoría)
            ids_productos = sorted({item.producto_id for item in datos.items})
            cur.execute(
                """
                SELECT
                    p.id,
                    p.nombre,
                    p.costo_unitario_actual,
                    p.margen_objetivo_pct,
                    c.margen_default_pct AS categoria_margen_default_pct,
                    p.auto_actualizar_precio,
                    p.alicuota_iva,
                    p.precio_minorista,
                    p.precio_mayorista
                FROM productos p
                JOIN categorias c ON c.id = p.categoria_id
                WHERE p.id = ANY(%s)
                ORDER BY p.id ASC
                FOR UPDATE OF p;
                """,
                (ids_productos,),
            )
            productos_db = {row["id"]: row for row in cur.fetchall()}

            faltantes = [pid for pid in ids_productos if pid not in productos_db]
            if faltantes:
                raise NotFoundError(
                    f"Producto(s) no encontrado(s): {faltantes}.",
                    code="PRODUCT_NOT_FOUND",
                )

            cur.execute(
                """
                INSERT INTO compras (
                    proveedor_id, usuario_id, tipo_comprobante, numero_comprobante,
                    fecha_compra, fecha_vencimiento, subtotal_neto, descuento_global,
                    percepciones_iva_iibb, impuestos_internos, total_factura, estado
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'activa')
                RETURNING id, proveedor_id, usuario_id, tipo_comprobante, numero_comprobante,
                          fecha_compra, fecha_vencimiento, total_factura, estado, creado_en;
                """,
                (
                    datos.proveedor_id,
                    usuario_id,
                    datos.tipo_comprobante,
                    datos.numero_comprobante,
                    datos.fecha_compra,
                    datos.fecha_vencimiento,
                    datos.subtotal_neto,
                    datos.descuento_global,
                    datos.percepciones_iva_iibb,
                    datos.impuestos_internos,
                    total_factura_q2,
                ),
            )
            compra_row = cur.fetchone()
            if compra_row is None:
                raise AppError("No se pudo recuperar la compra recién registrada.")
            compra_id = compra_row["id"]

            precios_audit: list[dict[str, Any]] = []
            for item in datos.items:
                prod = productos_db[item.producto_id]
                costo_real = _q2(item.costo_unitario_facturado * factor_ajuste)

                cur.execute(
                    """
                    INSERT INTO detalle_compras (
                        compra_id, producto_id, cantidad,
                        costo_unitario_facturado, costo_real_calculado
                    ) VALUES (%s, %s, %s, %s, %s);
                    """,
                    (
                        compra_id,
                        item.producto_id,
                        item.cantidad,
                        item.costo_unitario_facturado,
                        costo_real,
                    ),
                )

                evaluacion = evaluar_actualizacion_precio(
                    costo_neto=costo_real,
                    alicuota_iva_pct=Decimal(prod["alicuota_iva"]),
                    precio_minorista_actual=Decimal(prod["precio_minorista"]),
                    producto_margen_pct=(
                        Decimal(prod["margen_objetivo_pct"])
                        if prod["margen_objetivo_pct"] is not None
                        else None
                    ),
                    categoria_margen_pct=Decimal(prod["categoria_margen_default_pct"]),
                    auto_actualizar_precio=bool(prod["auto_actualizar_precio"]),
                    actualizar_en_compra=datos.actualizar_precios_venta,
                    multiplo_redondeo=settings.rounding_multiple,
                    permitir_baja_auto=settings.auto_price_allow_decrease,
                )
                nuevo_precio_minorista = evaluacion.precio_minorista_resultante
                precios_audit.append(
                    {
                        "producto_id": item.producto_id,
                        "costo_nuevo": str(costo_real),
                        "margen_aplicado_pct": str(evaluacion.margen_aplicado_pct),
                        "origen_margen": evaluacion.origen_margen,
                        "recargo_equivalente_pct": str(evaluacion.recargo_equivalente_pct),
                        "precio_anterior": str(prod["precio_minorista"]),
                        "precio_nuevo": str(nuevo_precio_minorista),
                        "actualizado": evaluacion.actualizado,
                        "motivo_sin_cambio": evaluacion.motivo_sin_cambio,
                    }
                )

                cur.execute(
                    """
                    UPDATE productos
                    SET stock_actual = stock_actual + %s,
                        costo_unitario_actual = %s,
                        precio_minorista = %s,
                        actualizado_en = NOW()
                    WHERE id = %s;
                    """,
                    (item.cantidad, costo_real, nuevo_precio_minorista, item.producto_id),
                )

                cur.execute(
                    """
                    INSERT INTO historial_precios (
                        producto_id, usuario_id, compra_id,
                        costo_anterior, costo_nuevo,
                        precio_minorista_anterior, precio_minorista_nuevo,
                        precio_mayorista_anterior, precio_mayorista_nuevo,
                        motivo
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    (
                        item.producto_id,
                        usuario_id,
                        compra_id,
                        prod["costo_unitario_actual"],
                        costo_real,
                        prod["precio_minorista"],
                        nuevo_precio_minorista,
                        prod["precio_mayorista"],
                        prod["precio_mayorista"],
                        f"Compra #{compra_id}",
                    ),
                )

                productos_db[item.producto_id] = {
                    **prod,
                    "costo_unitario_actual": costo_real,
                    "precio_minorista": nuevo_precio_minorista,
                }

            monto_pagado = Decimal("0.00")
            pago_inicial_id: int | None = None
            if datos.pago_inicial is not None and pago_inicial_q2 is not None:
                cur.execute(
                    """
                    INSERT INTO pagos_compra (
                        compra_id, usuario_id, fecha_pago,
                        medio_pago, monto, referencia, observacion
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        compra_id,
                        usuario_id,
                        datos.pago_inicial.fecha_pago,
                        datos.pago_inicial.medio_pago,
                        pago_inicial_q2,
                        datos.pago_inicial.referencia,
                        datos.pago_inicial.observacion,
                    ),
                )
                pago_row = cur.fetchone()
                if pago_row is None:
                    raise AppError("No se pudo recuperar el pago inicial registrado.")
                pago_inicial_id = int(pago_row["id"])
                monto_pagado = pago_inicial_q2

            saldo_pendiente = _q2(max(total_factura_q2 - monto_pagado, Decimal("0.00")))
            estado_pago = _calcular_estado_pago("activa", total_factura_q2, monto_pagado)

            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="REGISTRAR_COMPRA",
                tabla_afectada="compras",
                registro_id=compra_id,
                detalle={
                    "proveedor_id": datos.proveedor_id,
                    "comprobante": f"{datos.tipo_comprobante}-{datos.numero_comprobante}",
                    "total_factura": str(total_factura_q2),
                    "fecha_vencimiento": (
                        datos.fecha_vencimiento.isoformat()
                        if datos.fecha_vencimiento is not None
                        else None
                    ),
                    "estado_pago": estado_pago,
                    "pago_inicial_id": pago_inicial_id,
                    "pago_inicial_monto": (
                        str(pago_inicial_q2) if pago_inicial_q2 is not None else None
                    ),
                    "precios_evaluados": precios_audit,
                },
                ip_origen=ip_origen,
            )
            return {
                **compra_row,
                "monto_pagado": monto_pagado,
                "saldo_pendiente": saldo_pendiente,
                "estado_pago": estado_pago,
            }
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            "Ya existe una compra activa con ese proveedor, tipo y número de comprobante.",
            code="DUPLICATE_INVOICE",
        ) from exc


def registrar_lote_desposte(
    datos: LoteDesposteCreate,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Registra un lote de desposte, absorbe merma y aplica margen sobre venta."""
    settings = get_settings()
    peso_limpio_total = sum((c.peso_obtenido_kg for c in datos.cortes), Decimal("0.000"))

    if peso_limpio_total <= 0:
        raise BusinessRuleError(
            "El peso limpio total obtenido debe ser mayor a cero.",
            code="DESPOSTE_INVALID_WEIGHT",
        )
    if peso_limpio_total > datos.peso_bruto_factura_kg:
        raise BusinessRuleError(
            f"El peso limpio ({peso_limpio_total} kg) no puede superar el peso bruto "
            f"facturado ({datos.peso_bruto_factura_kg} kg).",
            code="DESPOSTE_WEIGHT_EXCEEDED",
        )

    with get_db_cursor() as cur:
        if datos.compra_id is not None:
            cur.execute(
                "SELECT id, estado FROM compras WHERE id = %s FOR SHARE;",
                (datos.compra_id,),
            )
            compra_origen = cur.fetchone()
            if not compra_origen:
                raise NotFoundError(
                    f"Compra id={datos.compra_id} no encontrada.",
                    code="PURCHASE_NOT_FOUND",
                )
            if compra_origen["estado"] == "anulada":
                raise BusinessRuleError(
                    "No se puede asociar un desposte a una compra anulada.",
                    code="PURCHASE_VOIDED",
                )

        # Bloquear cortes ordenados por ID (evita deadlocks)
        ids_cortes = sorted({c.producto_id for c in datos.cortes})
        cur.execute(
            """
            SELECT id, costo_unitario_actual, precio_minorista, precio_mayorista, alicuota_iva
            FROM productos
            WHERE id = ANY(%s)
            ORDER BY id ASC
            FOR UPDATE;
            """,
            (ids_cortes,),
        )
        productos_db = {row["id"]: row for row in cur.fetchall()}

        faltantes = [pid for pid in ids_cortes if pid not in productos_db]
        if faltantes:
            raise NotFoundError(
                f"Corte(s) no encontrado(s): {faltantes}.",
                code="PRODUCT_NOT_FOUND",
            )

        cur.execute(
            """
            INSERT INTO lotes_desposte (
                compra_id, usuario_id, fecha_desposte,
                peso_bruto_factura_kg, costo_total_lote, peso_limpio_vendible_kg
            ) VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, compra_id, fecha_desposte, peso_bruto_factura_kg,
                      peso_limpio_vendible_kg, merma_kg, costo_real_kg_limpio;
            """,
            (
                datos.compra_id,
                usuario_id,
                datos.fecha_desposte,
                datos.peso_bruto_factura_kg,
                datos.costo_total_lote,
                peso_limpio_total,
            ),
        )
        lote = cur.fetchone()
        if lote is None:
            raise AppError("No se pudo recuperar el lote de desposte recién creado.")
        lote_id = lote["id"]
        costo_kg_limpio = Decimal(lote["costo_real_kg_limpio"])

        cortes_resp: list[dict[str, Any]] = []
        for corte in datos.cortes:
            prod = productos_db[corte.producto_id]
            _, precio_sugerido = calcular_precio_venta_margen(
                costo_kg_limpio,
                corte.margen_aplicado_pct,
                Decimal(prod["alicuota_iva"]),
                settings.rounding_multiple,
            )
            precio_confirmado = (
                _q2(corte.precio_venta_kg_confirmado)
                if corte.precio_venta_kg_confirmado is not None
                else precio_sugerido
            )

            cur.execute(
                """
                INSERT INTO detalle_desposte (
                    lote_id, producto_id, peso_obtenido_kg, cantidad_piezas,
                    margen_aplicado_pct, precio_venta_kg_sugerido, precio_venta_kg_confirmado
                ) VALUES (%s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    lote_id,
                    corte.producto_id,
                    corte.peso_obtenido_kg,
                    corte.cantidad_piezas,
                    corte.margen_aplicado_pct,
                    precio_sugerido,
                    precio_confirmado,
                ),
            )

            cur.execute(
                """
                UPDATE productos
                SET stock_actual = stock_actual + %s,
                    costo_unitario_actual = %s,
                    precio_minorista = %s,
                    actualizado_en = NOW()
                WHERE id = %s;
                """,
                (corte.peso_obtenido_kg, costo_kg_limpio, precio_confirmado, corte.producto_id),
            )

            cur.execute(
                """
                INSERT INTO historial_precios (
                    producto_id, usuario_id, compra_id,
                    costo_anterior, costo_nuevo,
                    precio_minorista_anterior, precio_minorista_nuevo,
                    precio_mayorista_anterior, precio_mayorista_nuevo,
                    motivo
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    corte.producto_id,
                    usuario_id,
                    datos.compra_id,
                    prod["costo_unitario_actual"],
                    costo_kg_limpio,
                    prod["precio_minorista"],
                    precio_confirmado,
                    prod["precio_mayorista"],
                    prod["precio_mayorista"],
                    f"Desposte Lote #{lote_id}",
                ),
            )

            productos_db[corte.producto_id] = {
                **prod,
                "costo_unitario_actual": costo_kg_limpio,
                "precio_minorista": precio_confirmado,
            }

            cortes_resp.append(
                {
                    "producto_id": corte.producto_id,
                    "peso_obtenido_kg": corte.peso_obtenido_kg,
                    "margen_aplicado_pct": corte.margen_aplicado_pct,
                    "precio_venta_kg_sugerido": precio_sugerido,
                    "precio_venta_kg_confirmado": precio_confirmado,
                }
            )

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            accion="REGISTRAR_DESPOSTE",
            tabla_afectada="lotes_desposte",
            registro_id=lote_id,
            detalle={
                "peso_bruto_kg": str(datos.peso_bruto_factura_kg),
                "peso_limpio_kg": str(peso_limpio_total),
                "costo_kg_limpio": str(costo_kg_limpio),
            },
            ip_origen=ip_origen,
        )
        return {**lote, "cortes": cortes_resp}


def _validar_rango_fechas(fecha_desde: date | None, fecha_hasta: date | None) -> None:
    if fecha_desde is not None and fecha_hasta is not None and fecha_desde > fecha_hasta:
        raise BusinessRuleError(
            "fecha_desde no puede ser mayor que fecha_hasta.",
            code="INVALID_DATE_RANGE",
        )


def _escapar_like(valor: str) -> str:
    return valor.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def listar_compras(
    *,
    proveedor_id: int | None = None,
    tipo_comprobante: str | None = None,
    estado: str | None = None,
    estado_pago: str | None = None,
    solo_vencidas: bool = False,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    buscar: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista compras paginadas con filtros operativos y estado de pago derivado."""
    _validar_rango_fechas(fecha_desde, fecha_hasta)
    hoy = hoy_ar()

    condiciones: list[sql.Composable] = []
    params: list[Any] = []

    if proveedor_id is not None:
        condiciones.append(sql.SQL("c.proveedor_id = %s"))
        params.append(proveedor_id)
    if tipo_comprobante is not None:
        condiciones.append(sql.SQL("c.tipo_comprobante = %s"))
        params.append(tipo_comprobante.strip().upper())
    if estado is not None:
        condiciones.append(sql.SQL("c.estado = %s"))
        params.append(estado)
    if estado_pago is not None:
        if estado_pago == "pendiente":
            condiciones.append(
                sql.SQL(
                    "c.estado = 'activa' AND c.total_factura > 0 AND pg.monto_pagado = 0"
                )
            )
        elif estado_pago == "parcial":
            condiciones.append(
                sql.SQL(
                    "c.estado = 'activa' AND pg.monto_pagado > 0 "
                    "AND pg.monto_pagado < c.total_factura"
                )
            )
        elif estado_pago == "pagada":
            condiciones.append(
                sql.SQL(
                    "c.estado = 'activa' AND "
                    "(c.total_factura = 0 OR pg.monto_pagado >= c.total_factura)"
                )
            )
        else:
            raise BusinessRuleError(
                f"estado_pago inválido: '{estado_pago}'.",
                code="INVALID_PAYMENT_STATUS",
            )
    if solo_vencidas:
        condiciones.append(
            sql.SQL(
                "c.estado = 'activa' AND c.fecha_vencimiento IS NOT NULL "
                "AND c.fecha_vencimiento < %s AND c.total_factura > 0 "
                "AND pg.monto_pagado < c.total_factura"
            )
        )
        params.append(hoy)
    if fecha_desde is not None:
        condiciones.append(sql.SQL("c.fecha_compra >= %s"))
        params.append(fecha_desde)
    if fecha_hasta is not None:
        condiciones.append(sql.SQL("c.fecha_compra <= %s"))
        params.append(fecha_hasta)
    if buscar is not None:
        patron = f"%{_escapar_like(buscar.strip())}%"
        condiciones.append(
            sql.SQL(
                r"(c.numero_comprobante ILIKE %s ESCAPE '\' "
                r"OR pr.razon_social ILIKE %s ESCAPE '\')"
            )
        )
        params.extend([patron, patron])

    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )

    lateral_pagos = sql.SQL(
        """
        LEFT JOIN LATERAL (
            SELECT
                COALESCE(SUM(pc.monto), 0.00)::NUMERIC(12,2) AS monto_pagado,
                COUNT(*)::INT AS cantidad_pagos
            FROM pagos_compra pc
            WHERE pc.compra_id = c.id AND pc.estado = 'activo'
        ) pg ON TRUE
        """
    )

    count_query = sql.SQL(
        """
        SELECT COUNT(*) AS total
        FROM compras c
        JOIN proveedores pr ON pr.id = c.proveedor_id
        {lateral}
        {where};
        """
    ).format(lateral=lateral_pagos, where=where_sql)

    data_query = sql.SQL(
        """
        SELECT
            c.id,
            c.proveedor_id,
            pr.razon_social AS proveedor_razon_social,
            c.usuario_id,
            u.username AS usuario_username,
            c.tipo_comprobante,
            c.numero_comprobante,
            c.fecha_compra,
            c.fecha_vencimiento,
            c.subtotal_neto,
            c.descuento_global,
            c.percepciones_iva_iibb,
            c.impuestos_internos,
            c.total_factura,
            pg.monto_pagado,
            CASE
                WHEN c.estado = 'anulada' THEN 0.00::NUMERIC(12,2)
                ELSE GREATEST(c.total_factura - pg.monto_pagado, 0.00)::NUMERIC(12,2)
            END AS saldo_pendiente,
            CASE
                WHEN c.estado = 'anulada' THEN 'no_aplica'
                WHEN c.total_factura = 0 OR pg.monto_pagado >= c.total_factura THEN 'pagada'
                WHEN pg.monto_pagado > 0 THEN 'parcial'
                ELSE 'pendiente'
            END AS estado_pago,
            (
                c.estado = 'activa'
                AND c.fecha_vencimiento IS NOT NULL
                AND c.fecha_vencimiento < %s
                AND c.total_factura > 0
                AND pg.monto_pagado < c.total_factura
            ) AS esta_vencida,
            pg.cantidad_pagos,
            c.estado,
            (
                SELECT COUNT(*)::INT
                FROM detalle_compras dc
                WHERE dc.compra_id = c.id
            ) AS cantidad_items,
            c.creado_en
        FROM compras c
        JOIN proveedores pr ON pr.id = c.proveedor_id
        JOIN usuarios u ON u.id = c.usuario_id
        {lateral}
        {where}
        ORDER BY c.fecha_compra DESC, c.id DESC
        LIMIT %s OFFSET %s;
        """
    ).format(lateral=lateral_pagos, where=where_sql)

    with get_db_cursor() as cur:
        cur.execute(count_query, params)
        row_total = cur.fetchone()
        total = int(row_total["total"]) if row_total else 0

        cur.execute(data_query, [hoy, *params, limit, offset])
        items = cur.fetchall()

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + len(items)) < total,
    }


def obtener_resumen_pagos_compras() -> dict[str, Any]:
    """Totales globales de deuda con proveedores sobre compras activas."""
    hoy = hoy_ar()
    with get_db_cursor() as cur:
        cur.execute(
            """
            WITH activas AS (
                SELECT
                    c.total_factura,
                    c.fecha_vencimiento,
                    COALESCE(pg.monto_pagado, 0.00)::NUMERIC(12,2) AS monto_pagado,
                    GREATEST(
                        c.total_factura - COALESCE(pg.monto_pagado, 0.00),
                        0.00
                    )::NUMERIC(12,2) AS saldo_pendiente
                FROM compras c
                LEFT JOIN (
                    SELECT compra_id, SUM(monto)::NUMERIC(12,2) AS monto_pagado
                    FROM pagos_compra
                    WHERE estado = 'activo'
                    GROUP BY compra_id
                ) pg ON pg.compra_id = c.id
                WHERE c.estado = 'activa'
            )
            SELECT
                COALESCE(SUM(saldo_pendiente), 0.00)::NUMERIC(12,2) AS total_saldo_pendiente,
                COUNT(*) FILTER (
                    WHERE total_factura > 0 AND monto_pagado = 0
                )::INT AS cantidad_pendientes,
                COUNT(*) FILTER (
                    WHERE monto_pagado > 0 AND monto_pagado < total_factura
                )::INT AS cantidad_parciales,
                COUNT(*) FILTER (
                    WHERE total_factura > 0 AND monto_pagado < total_factura
                )::INT AS cantidad_con_saldo,
                COALESCE(
                    SUM(saldo_pendiente) FILTER (
                        WHERE fecha_vencimiento IS NOT NULL
                          AND fecha_vencimiento < %s
                          AND total_factura > 0
                          AND monto_pagado < total_factura
                    ),
                    0.00
                )::NUMERIC(12,2) AS total_vencido,
                COUNT(*) FILTER (
                    WHERE fecha_vencimiento IS NOT NULL
                      AND fecha_vencimiento < %s
                      AND total_factura > 0
                      AND monto_pagado < total_factura
                )::INT AS cantidad_vencidas
            FROM activas;
            """,
            (hoy, hoy),
        )
        resumen = cur.fetchone()
        if resumen is None:
            return {
                "total_saldo_pendiente": Decimal("0.00"),
                "cantidad_pendientes": 0,
                "cantidad_parciales": 0,
                "cantidad_con_saldo": 0,
                "total_vencido": Decimal("0.00"),
                "cantidad_vencidas": 0,
            }
        return resumen


def obtener_compra_detalle(compra_id: int) -> dict[str, Any]:
    """Devuelve el detalle fiscal, los ítems y el historial de pagos de una compra."""
    hoy = hoy_ar()
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT
                c.id,
                c.proveedor_id,
                pr.razon_social AS proveedor_razon_social,
                c.usuario_id,
                u.username AS usuario_username,
                c.tipo_comprobante,
                c.numero_comprobante,
                c.fecha_compra,
                c.fecha_vencimiento,
                c.subtotal_neto,
                c.descuento_global,
                c.percepciones_iva_iibb,
                c.impuestos_internos,
                c.total_factura,
                pg.monto_pagado,
                CASE
                    WHEN c.estado = 'anulada' THEN 0.00::NUMERIC(12,2)
                    ELSE GREATEST(c.total_factura - pg.monto_pagado, 0.00)::NUMERIC(12,2)
                END AS saldo_pendiente,
                CASE
                    WHEN c.estado = 'anulada' THEN 'no_aplica'
                    WHEN c.total_factura = 0 OR pg.monto_pagado >= c.total_factura THEN 'pagada'
                    WHEN pg.monto_pagado > 0 THEN 'parcial'
                    ELSE 'pendiente'
                END AS estado_pago,
                (
                    c.estado = 'activa'
                    AND c.fecha_vencimiento IS NOT NULL
                    AND c.fecha_vencimiento < %s
                    AND c.total_factura > 0
                    AND pg.monto_pagado < c.total_factura
                ) AS esta_vencida,
                pg.cantidad_pagos,
                c.estado,
                c.anulada_por,
                ua.username AS anulada_por_username,
                c.anulada_en,
                c.motivo_anulacion,
                c.creado_en
            FROM compras c
            JOIN proveedores pr ON pr.id = c.proveedor_id
            JOIN usuarios u ON u.id = c.usuario_id
            LEFT JOIN usuarios ua ON ua.id = c.anulada_por
            LEFT JOIN LATERAL (
                SELECT
                    COALESCE(SUM(pc.monto), 0.00)::NUMERIC(12,2) AS monto_pagado,
                    COUNT(*)::INT AS cantidad_pagos
                FROM pagos_compra pc
                WHERE pc.compra_id = c.id AND pc.estado = 'activo'
            ) pg ON TRUE
            WHERE c.id = %s;
            """,
            (hoy, compra_id),
        )
        compra = cur.fetchone()
        if not compra:
            raise NotFoundError(
                f"Compra id={compra_id} no encontrada.",
                code="PURCHASE_NOT_FOUND",
            )

        cur.execute(
            """
            SELECT
                dc.id,
                dc.producto_id,
                p.nombre AS producto_nombre,
                dc.cantidad,
                dc.costo_unitario_facturado,
                dc.costo_real_calculado
            FROM detalle_compras dc
            JOIN productos p ON p.id = dc.producto_id
            WHERE dc.compra_id = %s
            ORDER BY dc.id ASC;
            """,
            (compra_id,),
        )
        items = cur.fetchall()

        cur.execute(
            """
            SELECT
                pc.id,
                pc.compra_id,
                pc.usuario_id,
                up.username AS usuario_username,
                pc.fecha_pago,
                pc.medio_pago,
                pc.monto,
                pc.referencia,
                pc.observacion,
                pc.estado,
                pc.anulado_por,
                upa.username AS anulado_por_username,
                pc.anulado_en,
                pc.motivo_anulacion,
                pc.creado_en
            FROM pagos_compra pc
            JOIN usuarios up ON up.id = pc.usuario_id
            LEFT JOIN usuarios upa ON upa.id = pc.anulado_por
            WHERE pc.compra_id = %s
            ORDER BY pc.fecha_pago DESC, pc.id DESC;
            """,
            (compra_id,),
        )
        pagos = cur.fetchall()

    return {**compra, "cantidad_items": len(items), "items": items, "pagos": pagos}


def registrar_pago_compra(
    compra_id: int,
    datos: PagoCompraCreate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Registra un pago total o parcial sobre una compra activa sin permitir sobrepago."""
    monto_nuevo = _q2(datos.monto)

    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, estado, total_factura
            FROM compras
            WHERE id = %s
            FOR UPDATE;
            """,
            (compra_id,),
        )
        compra = cur.fetchone()
        if not compra:
            raise NotFoundError(
                f"Compra id={compra_id} no encontrada.",
                code="PURCHASE_NOT_FOUND",
            )
        if compra["estado"] == "anulada":
            raise ConflictError(
                "No se pueden registrar pagos en una compra anulada.",
                code="PURCHASE_VOIDED",
            )

        cur.execute(
            """
            SELECT COALESCE(SUM(monto), 0.00)::NUMERIC(12,2) AS monto_pagado
            FROM pagos_compra
            WHERE compra_id = %s AND estado = 'activo';
            """,
            (compra_id,),
        )
        pago_agg = cur.fetchone()
        monto_pagado_actual = _q2(
            Decimal(pago_agg["monto_pagado"]) if pago_agg else Decimal("0.00")
        )
        total_factura = _q2(Decimal(compra["total_factura"]))
        saldo_pendiente_actual = _q2(
            max(total_factura - monto_pagado_actual, Decimal("0.00"))
        )

        if saldo_pendiente_actual <= Decimal("0.00"):
            raise ConflictError(
                f"La compra id={compra_id} ya se encuentra totalmente pagada.",
                code="PURCHASE_ALREADY_PAID",
            )
        if monto_nuevo > saldo_pendiente_actual:
            raise ConflictError(
                f"El pago ({monto_nuevo:.2f}) supera el saldo pendiente "
                f"({saldo_pendiente_actual:.2f}).",
                code="PAYMENT_EXCEEDS_BALANCE",
            )

        cur.execute(
            "SELECT username FROM usuarios WHERE id = %s;",
            (usuario_id,),
        )
        usuario_row = cur.fetchone()
        usuario_username = usuario_row["username"] if usuario_row else str(usuario_id)

        cur.execute(
            """
            INSERT INTO pagos_compra (
                compra_id, usuario_id, fecha_pago,
                medio_pago, monto, referencia, observacion
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, compra_id, usuario_id, fecha_pago, medio_pago,
                      monto, referencia, observacion, estado, anulado_por,
                      anulado_en, motivo_anulacion, creado_en;
            """,
            (
                compra_id,
                usuario_id,
                datos.fecha_pago,
                datos.medio_pago,
                monto_nuevo,
                datos.referencia,
                datos.observacion,
            ),
        )
        pago = cur.fetchone()
        if pago is None:
            raise AppError("No se pudo recuperar el pago recién registrado.")

        nuevo_monto_pagado = _q2(monto_pagado_actual + monto_nuevo)
        nuevo_saldo = _q2(max(total_factura - nuevo_monto_pagado, Decimal("0.00")))
        nuevo_estado_pago = _calcular_estado_pago(
            "activa", total_factura, nuevo_monto_pagado
        )

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            accion="REGISTRAR_PAGO_COMPRA",
            tabla_afectada="pagos_compra",
            registro_id=int(pago["id"]),
            detalle={
                "compra_id": compra_id,
                "monto": str(monto_nuevo),
                "medio_pago": datos.medio_pago,
                "fecha_pago": datos.fecha_pago.isoformat(),
                "referencia": datos.referencia,
                "saldo_anterior": str(saldo_pendiente_actual),
                "saldo_resultante": str(nuevo_saldo),
                "estado_pago_resultante": nuevo_estado_pago,
            },
            ip_origen=ip_origen,
        )

        return {
            **pago,
            "usuario_username": usuario_username,
            "anulado_por_username": None,
            "monto_pagado_compra": nuevo_monto_pagado,
            "saldo_pendiente_compra": nuevo_saldo,
            "estado_pago_compra": nuevo_estado_pago,
        }


def anular_pago_compra(
    compra_id: int,
    pago_id: int,
    motivo: str,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Anula lógicamente un pago de compra y deja traza inmutable en auditoría."""
    with get_db_cursor() as cur:
        # Bloquear primero compras (mismo orden que registrar_pago_compra y anular_compra)
        cur.execute(
            """
            SELECT id, estado, total_factura
            FROM compras
            WHERE id = %s
            FOR UPDATE;
            """,
            (compra_id,),
        )
        compra = cur.fetchone()
        if not compra:
            raise NotFoundError(
                f"Compra id={compra_id} no encontrada.",
                code="PURCHASE_NOT_FOUND",
            )

        cur.execute(
            """
            SELECT id, compra_id, monto, medio_pago, estado
            FROM pagos_compra
            WHERE id = %s AND compra_id = %s
            FOR UPDATE;
            """,
            (pago_id, compra_id),
        )
        pago = cur.fetchone()
        if not pago:
            raise NotFoundError(
                f"Pago id={pago_id} no encontrado para la compra id={compra_id}.",
                code="PURCHASE_PAYMENT_NOT_FOUND",
            )
        if pago["estado"] == "anulado":
            raise ConflictError(
                f"El pago id={pago_id} ya se encuentra anulado.",
                code="PURCHASE_PAYMENT_ALREADY_VOIDED",
            )

        cur.execute(
            """
            UPDATE pagos_compra
            SET estado = 'anulado',
                anulado_por = %s,
                anulado_en = NOW(),
                motivo_anulacion = %s
            WHERE id = %s;
            """,
            (usuario_id, motivo, pago_id),
        )

        cur.execute(
            """
            SELECT COALESCE(SUM(monto), 0.00)::NUMERIC(12,2) AS monto_pagado
            FROM pagos_compra
            WHERE compra_id = %s AND estado = 'activo';
            """,
            (compra_id,),
        )
        pago_agg = cur.fetchone()
        nuevo_monto_pagado = _q2(
            Decimal(pago_agg["monto_pagado"]) if pago_agg else Decimal("0.00")
        )
        total_factura = _q2(Decimal(compra["total_factura"]))
        nuevo_saldo = _q2(max(total_factura - nuevo_monto_pagado, Decimal("0.00")))
        nuevo_estado_pago = _calcular_estado_pago(
            compra["estado"], total_factura, nuevo_monto_pagado
        )

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            accion="ANULAR_PAGO_COMPRA",
            tabla_afectada="pagos_compra",
            registro_id=pago_id,
            detalle={
                "compra_id": compra_id,
                "monto_anulado": str(pago["monto"]),
                "medio_pago": pago["medio_pago"],
                "motivo": motivo,
                "saldo_resultante": str(nuevo_saldo),
                "estado_pago_resultante": nuevo_estado_pago,
            },
            ip_origen=ip_origen,
        )

        return {
            "id": pago_id,
            "compra_id": compra_id,
            "estado": "anulado",
            "anulado_por": usuario_id,
            "motivo_anulacion": motivo,
            "monto_pagado_compra": nuevo_monto_pagado,
            "saldo_pendiente_compra": nuevo_saldo,
            "estado_pago_compra": nuevo_estado_pago,
        }


def listar_lotes_desposte(
    *,
    compra_id: int | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista lotes de desposte paginados con métricas de merma y costo limpio."""
    _validar_rango_fechas(fecha_desde, fecha_hasta)

    condiciones: list[sql.Composable] = []
    params: list[Any] = []

    if compra_id is not None:
        condiciones.append(sql.SQL("ld.compra_id = %s"))
        params.append(compra_id)
    if fecha_desde is not None:
        condiciones.append(sql.SQL("ld.fecha_desposte >= %s"))
        params.append(fecha_desde)
    if fecha_hasta is not None:
        condiciones.append(sql.SQL("ld.fecha_desposte <= %s"))
        params.append(fecha_hasta)

    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )

    count_query = sql.SQL(
        "SELECT COUNT(*) AS total FROM lotes_desposte ld {where};"
    ).format(where=where_sql)

    data_query = sql.SQL(
        """
        SELECT
            ld.id,
            ld.compra_id,
            ld.usuario_id,
            u.username AS usuario_username,
            ld.fecha_desposte,
            ld.peso_bruto_factura_kg,
            ld.peso_limpio_vendible_kg,
            ld.merma_kg,
            ld.costo_total_lote,
            ld.costo_real_kg_limpio,
            (
                SELECT COUNT(*)::INT
                FROM detalle_desposte dd
                WHERE dd.lote_id = ld.id
            ) AS cantidad_cortes
        FROM lotes_desposte ld
        JOIN usuarios u ON u.id = ld.usuario_id
        {where}
        ORDER BY ld.fecha_desposte DESC, ld.id DESC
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


def obtener_lote_desposte_detalle(lote_id: int) -> dict[str, Any]:
    """Devuelve el detalle de un lote de desposte junto con sus cortes."""
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT
                ld.id,
                ld.compra_id,
                ld.usuario_id,
                u.username AS usuario_username,
                ld.fecha_desposte,
                ld.peso_bruto_factura_kg,
                ld.peso_limpio_vendible_kg,
                ld.merma_kg,
                ld.costo_total_lote,
                ld.costo_real_kg_limpio
            FROM lotes_desposte ld
            JOIN usuarios u ON u.id = ld.usuario_id
            WHERE ld.id = %s;
            """,
            (lote_id,),
        )
        lote = cur.fetchone()
        if not lote:
            raise NotFoundError(
                f"Lote de desposte id={lote_id} no encontrado.",
                code="DESPOSTE_NOT_FOUND",
            )

        cur.execute(
            """
            SELECT
                dd.id,
                dd.producto_id,
                p.nombre AS producto_nombre,
                dd.peso_obtenido_kg,
                dd.cantidad_piezas,
                dd.margen_aplicado_pct,
                dd.precio_venta_kg_sugerido,
                dd.precio_venta_kg_confirmado
            FROM detalle_desposte dd
            JOIN productos p ON p.id = dd.producto_id
            WHERE dd.lote_id = %s
            ORDER BY dd.id ASC;
            """,
            (lote_id,),
        )
        cortes = cur.fetchall()

    return {**lote, "cantidad_cortes": len(cortes), "cortes": cortes}


def anular_compra(
    compra_id: int,
    motivo: str,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Anula una compra activa si no tiene despostes ni pagos activos."""
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, estado, total_factura
            FROM compras
            WHERE id = %s
            FOR UPDATE;
            """,
            (compra_id,),
        )
        compra = cur.fetchone()
        if not compra:
            raise NotFoundError(
                f"Compra id={compra_id} no encontrada.",
                code="PURCHASE_NOT_FOUND",
            )
        if compra["estado"] == "anulada":
            raise ConflictError(
                f"La compra id={compra_id} ya se encuentra anulada.",
                code="PURCHASE_ALREADY_VOIDED",
            )

        cur.execute(
            "SELECT id FROM lotes_desposte WHERE compra_id = %s LIMIT 1;",
            (compra_id,),
        )
        if cur.fetchone():
            raise ConflictError(
                "No se puede anular la compra porque tiene lotes de desposte asociados.",
                code="PURCHASE_HAS_DESPOSTE",
            )

        cur.execute(
            """
            SELECT id FROM pagos_compra
            WHERE compra_id = %s AND estado = 'activo'
            LIMIT 1;
            """,
            (compra_id,),
        )
        if cur.fetchone():
            raise ConflictError(
                "No se puede anular la compra porque tiene pagos activos registrados. "
                "Anulá los pagos primero.",
                code="PURCHASE_HAS_ACTIVE_PAYMENTS",
            )

        cur.execute(
            """
            SELECT producto_id, SUM(cantidad) AS cantidad_total
            FROM detalle_compras
            WHERE compra_id = %s
            GROUP BY producto_id
            ORDER BY producto_id ASC;
            """,
            (compra_id,),
        )
        lineas = cur.fetchall()

        precios_revertidos = 0
        precios_no_revertidos_ids: list[int] = []

        if lineas:
            ids = [int(linea["producto_id"]) for linea in lineas]
            cur.execute(
                """
                SELECT id, nombre, stock_actual, costo_unitario_actual,
                       precio_minorista, precio_mayorista
                FROM productos
                WHERE id = ANY(%s)
                ORDER BY id ASC
                FOR UPDATE;
                """,
                (ids,),
            )
            productos_db = {int(row["id"]): row for row in cur.fetchall()}

            for linea in lineas:
                pid = int(linea["producto_id"])
                prod = productos_db[pid]
                if prod["stock_actual"] < linea["cantidad_total"]:
                    raise BusinessRuleError(
                        f"Stock insuficiente en '{prod['nombre']}' para anular la compra.",
                        code="INSUFFICIENT_STOCK_TO_VOID",
                    )

            motivo_compra = f"Compra #{compra_id}"
            for linea in lineas:
                pid = int(linea["producto_id"])
                prod = productos_db[pid]

                cur.execute(
                    """
                    SELECT id, costo_anterior, precio_minorista_anterior, precio_mayorista_anterior
                    FROM historial_precios
                    WHERE producto_id = %s AND compra_id = %s AND motivo = %s
                    ORDER BY id ASC;
                    """,
                    (pid, compra_id, motivo_compra),
                )
                hist_compra = cur.fetchall()

                revertir = False
                primero: dict[str, Any] | None = None
                if hist_compra:
                    primero = hist_compra[0]
                    max_id_compra = int(hist_compra[-1]["id"])
                    cur.execute(
                        "SELECT MAX(id) AS max_id FROM historial_precios WHERE producto_id = %s;",
                        (pid,),
                    )
                    max_global_row = cur.fetchone()
                    max_global = (
                        int(max_global_row["max_id"])
                        if max_global_row and max_global_row["max_id"] is not None
                        else 0
                    )
                    revertir = max_global == max_id_compra

                if revertir and primero is not None:
                    cur.execute(
                        """
                        UPDATE productos
                        SET stock_actual = stock_actual - %s,
                            costo_unitario_actual = %s,
                            precio_minorista = %s,
                            precio_mayorista = %s,
                            actualizado_en = NOW()
                        WHERE id = %s;
                        """,
                        (
                            linea["cantidad_total"],
                            primero["costo_anterior"],
                            primero["precio_minorista_anterior"],
                            primero["precio_mayorista_anterior"],
                            pid,
                        ),
                    )
                    cur.execute(
                        """
                        INSERT INTO historial_precios (
                            producto_id, usuario_id, compra_id,
                            costo_anterior, costo_nuevo,
                            precio_minorista_anterior, precio_minorista_nuevo,
                            precio_mayorista_anterior, precio_mayorista_nuevo,
                            motivo
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                        """,
                        (
                            pid,
                            usuario_id,
                            compra_id,
                            prod["costo_unitario_actual"],
                            primero["costo_anterior"],
                            prod["precio_minorista"],
                            primero["precio_minorista_anterior"],
                            prod["precio_mayorista"],
                            primero["precio_mayorista_anterior"],
                            f"Anulación Compra #{compra_id}",
                        ),
                    )
                    precios_revertidos += 1
                else:
                    cur.execute(
                        """
                        UPDATE productos
                        SET stock_actual = stock_actual - %s,
                            actualizado_en = NOW()
                        WHERE id = %s;
                        """,
                        (linea["cantidad_total"], pid),
                    )
                    if hist_compra:
                        precios_no_revertidos_ids.append(pid)

        cur.execute(
            """
            UPDATE compras
            SET estado = 'anulada',
                anulada_por = %s,
                anulada_en = NOW(),
                motivo_anulacion = %s
            WHERE id = %s;
            """,
            (usuario_id, motivo, compra_id),
        )

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            accion="ANULAR_COMPRA",
            tabla_afectada="compras",
            registro_id=compra_id,
            detalle={
                "estado_anterior": compra["estado"],
                "estado_nuevo": "anulada",
                "total_factura": str(compra["total_factura"]),
                "motivo": motivo,
                "items_revertidos": len(lineas),
                "precios_revertidos": precios_revertidos,
                "precios_no_revertidos_ids": precios_no_revertidos_ids,
            },
            ip_origen=ip_origen,
        )

    return {
        "id": compra_id,
        "estado": "anulada",
        "anulada_por": usuario_id,
        "motivo_anulacion": motivo,
        "stock_descontado_items": len(lineas),
        "precios_revertidos_items": precios_revertidos,
        "precios_no_revertidos_ids": precios_no_revertidos_ids,
    }
