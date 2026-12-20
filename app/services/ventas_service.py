from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.database import get_db_cursor
from app.schemas.ventas import VentaCreate


class VentaValidationError(Exception):
    pass


class VentaNotFoundError(Exception):
    pass


def _q2(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _obtener_descuento_medio_pago_principal(cur, pagos) -> tuple[Decimal, bool]:
    """
    Si el pago es único o un medio habilita descuento, toma el porcentaje de config_medios_pago.
    En pagos mixtos conservamos el cálculo sobre el medio predominante si aplica.
    """
    medios = [p.medio_pago for p in pagos]
    cur.execute(
        """
        SELECT medio_pago, porcentaje_descuento, permite_promociones
        FROM config_medios_pago
        WHERE medio_pago = ANY(%s) AND activo = TRUE;
        """,
        (medios,),
    )
    configs = {row["medio_pago"]: row for row in cur.fetchall()}

    if len(configs) != len(set(medios)):
        faltantes = set(medios) - set(configs.keys())
        raise VentaValidationError(f"Medio(s) de pago inválidos o inactivos: {', '.join(faltantes)}.")

    # Tomamos el medio de mayor monto como referencia para descuento y elegibilidad de promos
    pago_principal = max(pagos, key=lambda p: p.monto).medio_pago
    cfg = configs[pago_principal]
    return Decimal(cfg["porcentaje_descuento"]), bool(cfg["permite_promociones"])


def registrar_venta(datos: VentaCreate, usuario_id: int) -> dict[str, Any]:
    with get_db_cursor() as cur:
        # 1. Validar que el turno de caja exista y esté abierto
        cur.execute(
            "SELECT id, estado FROM turnos_caja WHERE id = %s;",
            (datos.turno_caja_id,),
        )
        turno = cur.fetchone()
        if not turno:
            raise VentaNotFoundError(f"Turno de caja id={datos.turno_caja_id} no encontrado.")
        if turno["estado"] != "abierta":
            raise VentaValidationError("El turno de caja seleccionado se encuentra cerrado.")

        # 2. Leer reglas del medio de pago
        pct_desc_mp, permite_promos = _obtener_descuento_medio_pago_principal(cur, datos.pagos)

        # 3. Bloquear y validar productos (ordenados por ID para evitar deadlocks entre cajas)
        ids_productos = sorted({item.producto_id for item in datos.items})
        cur.execute(
            """
            SELECT id, nombre, precio_minorista, precio_mayorista,
                   costo_unitario_actual, stock_actual, aplica_descuento_medio_pago, activo
            FROM productos
            WHERE id = ANY(%s)
            ORDER BY id ASC
            FOR UPDATE;
            """,
            (ids_productos,),
        )
        productos_db = {row["id"]: row for row in cur.fetchall()}

        # 4. Cargar promociones activas por cantidad del mismo producto
        promos_por_prod: dict[int, dict[str, Any]] = {}
        if permite_promos:
            cur.execute(
                """
                SELECT p.id AS promocion_id, dp.producto_id, dp.cantidad_requerida, p.precio_promocional_total
                FROM promociones p
                JOIN detalle_promociones dp ON dp.promocion_id = p.id
                WHERE p.activa = TRUE
                  AND p.tipo_promo = 'cantidad_mismo_producto'
                  AND dp.producto_id = ANY(%s)
                  AND p.fecha_inicio <= NOW()
                  AND (p.fecha_fin IS NULL OR p.fecha_fin >= NOW());
                """,
                (ids_productos,),
            )
            for row in cur.fetchall():
                promos_por_prod[row["producto_id"]] = row

        # 5. Calcular líneas con regla de mayor beneficio (Promo vs. Descuento por medio de pago)
        lineas_calculadas: list[dict[str, Any]] = []
        total_venta = Decimal("0.00")
        descuento_total = Decimal("0.00")

        for item in datos.items:
            prod = productos_db.get(item.producto_id)
            if not prod or not prod["activo"]:
                raise VentaNotFoundError(f"Producto id={item.producto_id} no encontrado o inactivo.")

            if Decimal(prod["stock_actual"]) < item.cantidad:
                raise VentaValidationError(
                    f"Stock insuficiente para '{prod['nombre']}'. Disponible: {prod['stock_actual']}, solicitado: {item.cantidad}."
                )

            precio_lista = Decimal(
                prod["precio_mayorista"]
                if datos.tipo_precio == "mayorista" and prod["precio_mayorista"] is not None
                else prod["precio_minorista"]
            )
            subtotal_lista = _q2(precio_lista * item.cantidad)

            # Opción A: descuento por medio de pago (si el producto lo permite)
            subtotal_con_mp = subtotal_lista
            desc_mp = Decimal("0.00")
            if prod["aplica_descuento_medio_pago"] and pct_desc_mp > 0:
                desc_mp = _q2(subtotal_lista * (pct_desc_mp / Decimal("100")))
                subtotal_con_mp = subtotal_lista - desc_mp

            # Opción B: promoción fija por cantidad del mismo producto (sin acumular con MP)
            promo_id = None
            subtotal_final = subtotal_con_mp
            desc_aplicado_linea = desc_mp

            promo = promos_por_prod.get(item.producto_id)
            if promo and item.cantidad >= Decimal(promo["cantidad_requerida"]):
                cant_req = Decimal(promo["cantidad_requerida"])
                grupos_promo = int(item.cantidad // cant_req)
                resto = item.cantidad - (cant_req * grupos_promo)
                subtotal_promo = _q2(
                    (grupos_promo * Decimal(promo["precio_promocional_total"]))
                    + (resto * precio_lista)
                )
                if subtotal_promo <= subtotal_con_mp:
                    subtotal_final = subtotal_promo
                    promo_id = promo["promocion_id"]
                    desc_aplicado_linea = Decimal("0.00")  # El beneficio ya viene dado por el combo

            precio_unit_aplicado = _q2(subtotal_final / item.cantidad)
            total_venta += subtotal_final
            descuento_total += desc_aplicado_linea

            lineas_calculadas.append(
                {
                    "producto_id": prod["id"],
                    "nombre": prod["nombre"],
                    "cantidad": item.cantidad,
                    "precio_lista_unitario": _q2(precio_lista),
                    "precio_unitario_aplicado": precio_unit_aplicado,
                    "costo_historico": _q2(Decimal(prod["costo_unitario_actual"])),
                    "promocion_id": promo_id,
                    "descuento_medio_pago_aplicado": desc_aplicado_linea,
                    "subtotal": subtotal_final,
                }
            )

        # 6. Validar que la suma de pagos cubra exactamente el total calculado
        suma_pagos = _q2(sum((p.monto for p in datos.pagos), Decimal("0.00")))
        if suma_pagos != _q2(total_venta):
            raise VentaValidationError(
                f"La suma de pagos (${suma_pagos}) no coincide con el total de la venta (${_q2(total_venta)})."
            )

        # 7. Insertar cabecera de venta
        cur.execute(
            """
            INSERT INTO ventas (turno_caja_id, usuario_id, cliente_id, tipo_precio, total_venta, estado)
            VALUES (%s, %s, %s, %s, %s, 'completada')
            RETURNING id, turno_caja_id, usuario_id, cliente_id, tipo_precio, total_venta, estado, fecha_hora;
            """,
            (datos.turno_caja_id, usuario_id, datos.cliente_id, datos.tipo_precio, total_venta),
        )
        venta_row = cur.fetchone()
        venta_id = venta_row["id"]

        # 8. Insertar detalle y descontar stock
        for linea in lineas_calculadas:
            cur.execute(
                """
                INSERT INTO detalle_ventas (
                    venta_id, producto_id, promocion_id, cantidad,
                    precio_unitario_aplicado, costo_historico, subtotal
                ) VALUES (%s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    venta_id,
                    linea["producto_id"],
                    linea["promocion_id"],
                    linea["cantidad"],
                    linea["precio_unitario_aplicado"],
                    linea["costo_historico"],
                    linea["subtotal"],
                ),
            )
            cur.execute(
                "UPDATE productos SET stock_actual = stock_actual - %s, actualizado_en = NOW() WHERE id = %s;",
                (linea["cantidad"], linea["producto_id"]),
            )

        # 9. Insertar pagos (atribuyendo descuento_aplicado al pago principal si corresponde)
        for idx, pago in enumerate(datos.pagos):
            desc_pago = descuento_total if idx == 0 else Decimal("0.00")
            cur.execute(
                """
                INSERT INTO pagos_venta (venta_id, medio_pago, monto, descuento_aplicado, referencia_posnet)
                VALUES (%s, %s, %s, %s, %s);
                """,
                (venta_id, pago.medio_pago, pago.monto, desc_pago, pago.referencia_posnet),
            )

            # Si hay pago en cuenta corriente, registrar deuda y movimiento
            if pago.medio_pago == "cuenta_corriente":
                cur.execute(
                    """
                    UPDATE clientes
                    SET saldo_actual = saldo_actual + %s
                    WHERE id = %s
                    RETURNING saldo_actual, nivel_confianza, limite_credito;
                    """,
                    (pago.monto, datos.cliente_id),
                )
                cliente = cur.fetchone()
                if not cliente:
                    raise VentaNotFoundError(f"Cliente id={datos.cliente_id} no encontrado.")
                if cliente["nivel_confianza"] != "habilitado_fiado":
                    raise VentaValidationError("El cliente no está habilitado para cuenta corriente (fiado).")
                if cliente["limite_credito"] > 0 and cliente["saldo_actual"] > cliente["limite_credito"]:
                    raise VentaValidationError("La operación supera el límite de crédito asignado al cliente.")

                cur.execute(
                    """
                    INSERT INTO movimientos_cuenta_cliente (
                        cliente_id, venta_id, turno_caja_id, usuario_id,
                        tipo_movimiento, monto, saldo_resultante, observacion
                    ) VALUES (%s, %s, %s, %s, 'cargo_fiado', %s, %s, %s);
                    """,
                    (
                        datos.cliente_id,
                        venta_id,
                        datos.turno_caja_id,
                        usuario_id,
                        pago.monto,
                        cliente["saldo_actual"],
                        f"Venta #{venta_id}",
                    ),
                )

        return {
            **venta_row,
            "descuento_total_aplicado": _q2(descuento_total),
            "items": lineas_calculadas,
        }
