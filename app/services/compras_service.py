from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
from typing import Any

from app.config import get_settings
from app.database import get_db_cursor
from app.schemas.compras import CompraCreate, LoteDesposteCreate


class CompraNotFoundError(Exception):
    pass


class CompraValidationError(Exception):
    pass


def _q2(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _redondear_multiplo(precio: Decimal, multiplo: int) -> Decimal:
    if multiplo <= 1:
        return _q2(precio)
    factor = Decimal(multiplo)
    return (precio / factor).to_integral_value(rounding=ROUND_CEILING) * factor


def registrar_compra(datos: CompraCreate, usuario_id: int) -> dict[str, Any]:
    """Registra una compra fiscal, suma stock, actualiza costos y audita historial_precios."""
    settings = get_settings()

    with get_db_cursor() as cur:
        # Factor de prorrateo para trasladar descuentos e impuestos al costo real unitario
        factor_ajuste = Decimal("1.00")
        if datos.subtotal_neto > 0:
            factor_ajuste = datos.total_factura / datos.subtotal_neto

        cur.execute(
            """
            INSERT INTO compras (
                proveedor_id, usuario_id, tipo_comprobante, numero_comprobante,
                fecha_compra, subtotal_neto, descuento_global,
                percepciones_iva_iibb, impuestos_internos, total_factura, estado
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'activa')
            RETURNING id, proveedor_id, usuario_id, tipo_comprobante, numero_comprobante,
                      fecha_compra, total_factura, estado, creado_en;
            """,
            (
                datos.proveedor_id,
                usuario_id,
                datos.tipo_comprobante,
                datos.numero_comprobante,
                datos.fecha_compra,
                datos.subtotal_neto,
                datos.descuento_global,
                datos.percepciones_iva_iibb,
                datos.impuestos_internos,
                datos.total_factura,
            ),
        )
        compra_row = cur.fetchone()
        compra_id = compra_row["id"]

        for item in datos.items:
            cur.execute(
                """
                SELECT id, nombre, costo_unitario_actual, margen_objetivo_pct,
                       alicuota_iva, precio_minorista
                FROM productos
                WHERE id = %s FOR UPDATE;
                """,
                (item.producto_id,),
            )
            prod = cur.fetchone()
            if not prod:
                raise CompraNotFoundError(f"Producto id={item.producto_id} no encontrado.")

            costo_real = _q2(item.costo_unitario_facturado * factor_ajuste)
            cur.execute(
                """
                INSERT INTO detalle_compras (
                    compra_id, producto_id, cantidad,
                    costo_unitario_facturado, costo_real_calculado
                ) VALUES (%s, %s, %s, %s, %s);
                """,
                (compra_id, item.producto_id, item.cantidad, item.costo_unitario_facturado, costo_real),
            )

            nuevo_precio_minorista = Decimal(prod["precio_minorista"])
            if datos.actualizar_precios_venta:
                margen = Decimal(prod["margen_objetivo_pct"]) / Decimal("100")
                iva = Decimal(prod["alicuota_iva"]) / Decimal("100")
                precio_teorico = costo_real * (Decimal("1") + margen) * (Decimal("1") + iva)
                nuevo_precio_minorista = _redondear_multiplo(precio_teorico, settings.rounding_multiple)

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
                    motivo
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    item.producto_id,
                    usuario_id,
                    compra_id,
                    prod["costo_unitario_actual"],
                    costo_real,
                    prod["precio_minorista"],
                    nuevo_precio_minorista,
                    f"Compra #{compra_id}",
                ),
            )

        return compra_row


def registrar_lote_desposte(datos: LoteDesposteCreate, usuario_id: int) -> dict[str, Any]:
    """Registra un lote de desposte de media res, absorbe la merma y actualiza stock/precios."""
    settings = get_settings()
    peso_limpio_total = sum((c.peso_obtenido_kg for c in datos.cortes), Decimal("0.000"))

    if peso_limpio_total <= 0:
        raise CompraValidationError("El peso limpio total obtenido debe ser mayor a cero.")
    if peso_limpio_total > datos.peso_bruto_factura_kg:
        raise CompraValidationError(
            f"El peso limpio ({peso_limpio_total} kg) no puede superar el peso bruto facturado ({datos.peso_bruto_factura_kg} kg)."
        )

    with get_db_cursor() as cur:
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
        lote_id = lote["id"]
        costo_kg_limpio = Decimal(lote["costo_real_kg_limpio"])

        cortes_resp: list[dict[str, Any]] = []
        for corte in datos.cortes:
            cur.execute(
                """
                SELECT id, costo_unitario_actual, precio_minorista, alicuota_iva
                FROM productos
                WHERE id = %s FOR UPDATE;
                """,
                (corte.producto_id,),
            )
            prod = cur.fetchone()
            if not prod:
                raise CompraNotFoundError(f"Corte producto_id={corte.producto_id} no encontrado.")

            margen = corte.margen_aplicado_pct / Decimal("100")
            iva = Decimal(prod["alicuota_iva"]) / Decimal("100")
            precio_teorico = costo_kg_limpio * (Decimal("1") + margen) * (Decimal("1") + iva)
            precio_sugerido = _redondear_multiplo(precio_teorico, settings.rounding_multiple)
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
                    motivo
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    corte.producto_id,
                    usuario_id,
                    datos.compra_id,
                    prod["costo_unitario_actual"],
                    costo_kg_limpio,
                    prod["precio_minorista"],
                    precio_confirmado,
                    f"Desposte Lote #{lote_id}",
                ),
            )

            cortes_resp.append(
                {
                    "producto_id": corte.producto_id,
                    "peso_obtenido_kg": corte.peso_obtenido_kg,
                    "margen_aplicado_pct": corte.margen_aplicado_pct,
                    "precio_venta_kg_sugerido": precio_sugerido,
                    "precio_venta_kg_confirmado": precio_confirmado,
                }
            )

        return {**lote, "cortes": cortes_resp}
