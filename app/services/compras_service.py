from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Any

from psycopg import errors as pg_errors

from app.config import get_settings
from app.core.exceptions import AppError, BusinessRuleError, ConflictError, NotFoundError
from app.core.security import registrar_auditoria
from app.database import get_db_cursor
from app.schemas.compras import CompraCreate, LoteDesposteCreate


def _q2(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _redondear_multiplo(precio: Decimal, multiplo: int) -> Decimal:
    if multiplo <= 1:
        return _q2(precio)
    factor = Decimal(multiplo)
    return (precio / factor).to_integral_value(rounding=ROUND_CEILING) * factor


def _calcular_precio_venta_margen(
    costo_neto: Decimal,
    margen_pct: Decimal,
    alicuota_iva_pct: Decimal,
    multiplo_redondeo: int,
) -> Decimal:
    """Fórmula HU-06 (Margen sobre venta): (Costo / (1 - m)) * (1 + IVA), redondeado."""
    if margen_pct <= Decimal("-100") or margen_pct >= Decimal("100"):
        raise BusinessRuleError(
            f"Margen sobre venta fuera de rango (-100, 100): {margen_pct}%.",
            code="INVALID_MARGIN",
        )
    margen = margen_pct / Decimal("100")
    iva = alicuota_iva_pct / Decimal("100")
    precio_teorico = (costo_neto / (Decimal("1") - margen)) * (Decimal("1") + iva)
    return _redondear_multiplo(precio_teorico, multiplo_redondeo)


def registrar_compra(
    datos: CompraCreate,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Registra una compra fiscal, suma stock y recalcula precios con margen sobre venta."""
    settings = get_settings()

    try:
        with get_db_cursor() as cur:
            factor_ajuste = (
                datos.total_factura / datos.subtotal_neto
                if datos.subtotal_neto > 0
                else Decimal("1.00")
            )

            # Bloquear todos los productos ordenados por ID (evita deadlocks)
            ids_productos = sorted({item.producto_id for item in datos.items})
            cur.execute(
                """
                SELECT id, nombre, costo_unitario_actual, margen_objetivo_pct,
                       alicuota_iva, precio_minorista, precio_mayorista
                FROM productos
                WHERE id = ANY(%s)
                ORDER BY id ASC
                FOR UPDATE;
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
            if compra_row is None:
                raise AppError("No se pudo recuperar la compra recién registrada.")
            compra_id = compra_row["id"]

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

                nuevo_precio_minorista = Decimal(prod["precio_minorista"])
                if datos.actualizar_precios_venta:
                    nuevo_precio_minorista = _calcular_precio_venta_margen(
                        costo_real,
                        Decimal(prod["margen_objetivo_pct"]),
                        Decimal(prod["alicuota_iva"]),
                        settings.rounding_multiple,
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

            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="REGISTRAR_COMPRA",
                tabla_afectada="compras",
                registro_id=compra_id,
                detalle={
                    "proveedor_id": datos.proveedor_id,
                    "comprobante": f"{datos.tipo_comprobante}-{datos.numero_comprobante}",
                    "total_factura": str(datos.total_factura),
                },
                ip_origen=ip_origen,
            )
            return compra_row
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
            precio_sugerido = _calcular_precio_venta_margen(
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
