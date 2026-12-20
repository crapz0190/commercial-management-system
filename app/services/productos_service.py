from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from psycopg import errors

from app.database import get_db_cursor
from app.schemas.productos import ProductoCreate, ProductoUpdate


class ProductoNotFoundError(Exception):
    pass


class ProductoConflictError(Exception):
    pass


def parsear_etiqueta_balanza(codigo: str) -> dict[str, Any] | None:
    """
    Decodifica códigos EAN-13 emitidos por balanzas comerciales (prefijo '20' o '21').
    Formato estándar (13 dígitos):
      - Prefijo (2): '20' = peso en gramos | '21' = importe total
      - PLU (5):     dígitos [2:7] (se recorta con lstrip('0') si hace falta para cruzar)
      - Valor (5):   dígitos [7:12] (gramos o centavos/pesos según balanza)
      - Dígito control (1): dígito [12]
    """
    limpio = codigo.strip()
    if len(limpio) != 13 or not limpio.isdigit():
        return None
    if not limpio.startswith(("20", "21")):
        return None

    tipo = "peso" if limpio.startswith("20") else "importe"
    plu_raw = limpio[2:7]
    plu_normalizado = plu_raw.lstrip("0") or "0"
    valor_raw = int(limpio[7:12])

    return {
        "tipo": tipo,
        "plu_raw": plu_raw,
        "plu_candidatos": (plu_raw, plu_normalizado, plu_raw[-4:]),
        "valor_raw": valor_raw,
    }


def escanear_codigo(codigo: str, tipo_precio: str = "minorista") -> dict[str, Any]:
    """Resuelve un escaneo en caja: EAN-13, código interno (INT-xxx) o etiqueta de balanza."""
    limpio = codigo.strip()
    balanza = parsear_etiqueta_balanza(limpio)

    with get_db_cursor() as cur:
        if balanza:
            cur.execute(
                """
                SELECT * FROM productos
                WHERE activo = TRUE AND plu_balanza = ANY(%s)
                LIMIT 1;
                """,
                (list(balanza["plu_candidatos"]),),
            )
            producto = cur.fetchone()
            if not producto:
                raise ProductoNotFoundError(
                    f"No se encontró producto activo para el PLU de balanza '{balanza['plu_raw']}'."
                )

            precio_kg = (
                producto["precio_mayorista"]
                if tipo_precio == "mayorista" and producto["precio_mayorista"] is not None
                else producto["precio_minorista"]
            )

            if balanza["tipo"] == "peso":
                cantidad = (Decimal(balanza["valor_raw"]) / Decimal("1000")).quantize(
                    Decimal("0.001"), rounding=ROUND_HALF_UP
                )
                subtotal = (cantidad * precio_kg).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                origen = "balanza_peso"
            else:
                subtotal = Decimal(balanza["valor_raw"]).quantize(Decimal("0.01"))
                cantidad = (
                    (subtotal / precio_kg).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
                    if precio_kg > 0
                    else Decimal("0.000")
                )
                origen = "balanza_importe"

            return {
                "origen": origen,
                "codigo_leido": limpio,
                "producto": producto,
                "cantidad_detectada": cantidad,
                "subtotal_estimado": subtotal,
            }

        # Búsqueda normal: EAN-13, código interno o PLU directo tipeado
        cur.execute(
            """
            SELECT * FROM productos
            WHERE activo = TRUE
              AND (codigo_barras = %s OR plu_balanza = %s)
            LIMIT 1;
            """,
            (limpio, limpio),
        )
        producto = cur.fetchone()
        if not producto:
            raise ProductoNotFoundError(f"Producto no encontrado para el código '{limpio}'.")

        precio_unit = (
            producto["precio_mayorista"]
            if tipo_precio == "mayorista" and producto["precio_mayorista"] is not None
            else producto["precio_minorista"]
        )
        return {
            "origen": "ean13_o_interno",
            "codigo_leido": limpio,
            "producto": producto,
            "cantidad_detectada": Decimal("1.000"),
            "subtotal_estimado": Decimal(precio_unit).quantize(Decimal("0.01")),
        }


def listar_productos(buscar: str | None = None, solo_activos: bool = True, limite: int = 50) -> list[dict[str, Any]]:
    condiciones = []
    params: list[Any] = []

    if solo_activos:
        condiciones.append("activo = TRUE")
    if buscar:
        condiciones.append("(nombre ILIKE %s OR codigo_barras = %s OR plu_balanza = %s)")
        params.extend([f"%{buscar}%", buscar, buscar])

    where_sql = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
    params.append(limite)

    with get_db_cursor() as cur:
        cur.execute(
            f"SELECT * FROM productos {where_sql} ORDER BY nombre ASC LIMIT %s;",
            params,
        )
        return cur.fetchall()


def crear_producto(datos: ProductoCreate) -> dict[str, Any]:
    try:
        with get_db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO productos (
                    codigo_barras, plu_balanza, nombre, categoria_id, proveedor_id,
                    tipo_unidad, costo_unitario_actual, alicuota_iva, margen_objetivo_pct,
                    precio_minorista, precio_mayorista, stock_actual, stock_minimo,
                    aplica_descuento_medio_pago
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING *;
                """,
                (
                    datos.codigo_barras,
                    datos.plu_balanza,
                    datos.nombre,
                    datos.categoria_id,
                    datos.proveedor_id,
                    datos.tipo_unidad,
                    datos.costo_unitario_actual,
                    datos.alicuota_iva,
                    datos.margen_objetivo_pct,
                    datos.precio_minorista,
                    datos.precio_mayorista,
                    datos.stock_actual,
                    datos.stock_minimo,
                    datos.aplica_descuento_medio_pago,
                ),
            )
            return cur.fetchone()
    except errors.UniqueViolation as exc:
        raise ProductoConflictError("Ya existe un producto con ese codigo_barras o plu_balanza.") from exc


def actualizar_producto(producto_id: int, datos: ProductoUpdate, usuario_id: int) -> dict[str, Any]:
    """Actualiza un producto y registra historial_precios si cambia costo o precio minorista."""
    with get_db_cursor() as cur:
        cur.execute("SELECT * FROM productos WHERE id = %s FOR UPDATE;", (producto_id,))
        actual = cur.fetchone()
        if not actual:
            raise ProductoNotFoundError(f"Producto id={producto_id} no encontrado.")

        campos = datos.model_dump(exclude_unset=True, exclude={"motivo_cambio"})
        if not campos:
            return actual

        set_clauses = [f"{col} = %s" for col in campos]
        set_clauses.append("actualizado_en = NOW()")
        valores = list(campos.values()) + [producto_id]

        cur.execute(
            f"UPDATE productos SET {', '.join(set_clauses)} WHERE id = %s RETURNING *;",
            valores,
        )
        actualizado = cur.fetchone()

        cambio_costo = actual["costo_unitario_actual"] != actualizado["costo_unitario_actual"]
        cambio_precio = actual["precio_minorista"] != actualizado["precio_minorista"]
        if cambio_costo or cambio_precio:
            cur.execute(
                """
                INSERT INTO historial_precios (
                    producto_id, usuario_id, compra_id,
                    costo_anterior, costo_nuevo,
                    precio_minorista_anterior, precio_minorista_nuevo,
                    motivo
                ) VALUES (%s, %s, NULL, %s, %s, %s, %s, %s);
                """,
                (
                    producto_id,
                    usuario_id,
                    actual["costo_unitario_actual"],
                    actualizado["costo_unitario_actual"],
                    actual["precio_minorista"],
                    actualizado["precio_minorista"],
                    datos.motivo_cambio or "Ajuste manual desde catálogo",
                ),
            )

        return actualizado
