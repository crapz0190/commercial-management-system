from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from psycopg import errors as pg_errors
from psycopg import sql

from app.config import get_settings
from app.core.exceptions import AppError, BusinessRuleError, ConflictError, NotFoundError
from app.core.security import registrar_auditoria
from app.database import get_db_cursor
from app.schemas.productos import ProductoCreate, ProductoUpdate
from app.services.pricing_service import calcular_markup_equivalente, resolver_margen

_COLUMNAS_PUBLICAS = (
    "id",
    "codigo_barras",
    "plu_balanza",
    "nombre",
    "categoria_id",
    "proveedor_id",
    "tipo_unidad",
    "alicuota_iva",
    "precio_minorista",
    "precio_mayorista",
    "stock_actual",
    "stock_minimo",
    "aplica_descuento_medio_pago",
    "activo",
    "actualizado_en",
)
_COLUMNAS_ADMIN = (
    *_COLUMNAS_PUBLICAS,
    "costo_unitario_actual",
    "margen_objetivo_pct",
    "auto_actualizar_precio",
)
_CAMPOS_ACTUALIZABLES = frozenset(
    {
        "codigo_barras",
        "plu_balanza",
        "nombre",
        "categoria_id",
        "proveedor_id",
        "alicuota_iva",
        "margen_objetivo_pct",
        "auto_actualizar_precio",
        "precio_minorista",
        "precio_mayorista",
        "costo_unitario_actual",
        "stock_minimo",
        "aplica_descuento_medio_pago",
        "activo",
    }
)


def _escapar_like(valor: str) -> str:
    return valor.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _cols_sql(incluir_costos: bool, *, alias: str | None = None) -> sql.Composed:
    cols = _COLUMNAS_ADMIN if incluir_costos else _COLUMNAS_PUBLICAS
    if alias is not None:
        return sql.SQL(", ").join(sql.Identifier(alias, c) for c in cols)
    return sql.SQL(", ").join(sql.Identifier(c) for c in cols)


def _enriquecer_producto_admin(row: dict[str, Any]) -> dict[str, Any]:
    regla = resolver_margen(
        producto_margen_pct=(
            Decimal(row["margen_objetivo_pct"])
            if row["margen_objetivo_pct"] is not None
            else None
        ),
        categoria_margen_pct=Decimal(row["categoria_margen_default_pct"]),
    )
    return {
        **row,
        "margen_efectivo_pct": regla.margen_pct,
        "origen_margen": regla.origen,
        "recargo_equivalente_pct": calcular_markup_equivalente(regla.margen_pct),
    }


def _validar_digito_control_ean13(codigo: str) -> bool:
    digitos = [int(c) for c in codigo]
    suma = sum(d * (1 if idx % 2 == 0 else 3) for idx, d in enumerate(digitos[:12]))
    esperado = (10 - (suma % 10)) % 10
    return digitos[12] == esperado


def parsear_etiqueta_balanza(codigo: str) -> dict[str, Any] | None:
    """
    Decodifica códigos EAN-13 emitidos por balanzas comerciales (prefijo '20' o '21').
    Valida longitud, dígitos y dígito verificador EAN-13 (módulo 10).
    """
    limpio = codigo.strip()
    if len(limpio) != 13 or not limpio.isdigit():
        return None
    if not limpio.startswith(("20", "21")):
        return None
    if not _validar_digito_control_ean13(limpio):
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


def escanear_codigo(
    codigo: str,
    tipo_precio: str = "minorista",
    *,
    incluir_costos: bool = False,
) -> dict[str, Any]:
    """Resuelve un escaneo en caja: EAN-13, código interno (INT-xxx) o etiqueta de balanza."""
    limpio = codigo.strip()
    balanza = parsear_etiqueta_balanza(limpio)
    settings = get_settings()

    with get_db_cursor() as cur:
        if balanza:
            if incluir_costos:
                query = sql.SQL(
                    "SELECT {cols}, c.margen_default_pct AS categoria_margen_default_pct "
                    "FROM productos p "
                    "JOIN categorias c ON c.id = p.categoria_id "
                    "WHERE p.activo = TRUE AND p.plu_balanza = ANY(%s) LIMIT 1;"
                ).format(cols=_cols_sql(True, alias="p"))
            else:
                query = sql.SQL(
                    "SELECT {cols} FROM productos "
                    "WHERE activo = TRUE AND plu_balanza = ANY(%s) LIMIT 1;"
                ).format(cols=_cols_sql(False))
            cur.execute(query, (list(balanza["plu_candidatos"]),))
            producto = cur.fetchone()
            if not producto:
                raise NotFoundError(
                    f"No se encontró producto activo para PLU '{balanza['plu_raw']}'.",
                    code="PRODUCT_NOT_FOUND",
                )
            if incluir_costos:
                producto = _enriquecer_producto_admin(producto)

            precio_kg = Decimal(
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
                valor = Decimal(balanza["valor_raw"])
                subtotal = (
                    (valor / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    if settings.balanza_importe_en_centavos
                    else valor.quantize(Decimal("0.01"))
                )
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

        if incluir_costos:
            query_directa = sql.SQL(
                "SELECT {cols}, c.margen_default_pct AS categoria_margen_default_pct "
                "FROM productos p "
                "JOIN categorias c ON c.id = p.categoria_id "
                "WHERE p.activo = TRUE AND (p.codigo_barras = %s OR p.plu_balanza = %s) LIMIT 1;"
            ).format(cols=_cols_sql(True, alias="p"))
        else:
            query_directa = sql.SQL(
                "SELECT {cols} FROM productos "
                "WHERE activo = TRUE AND (codigo_barras = %s OR plu_balanza = %s) LIMIT 1;"
            ).format(cols=_cols_sql(False))
        cur.execute(query_directa, (limpio, limpio))
        producto = cur.fetchone()
        if not producto:
            raise NotFoundError(
                f"Producto no encontrado para el código '{limpio}'.",
                code="PRODUCT_NOT_FOUND",
            )
        if incluir_costos:
            producto = _enriquecer_producto_admin(producto)

        precio_unit = Decimal(
            producto["precio_mayorista"]
            if tipo_precio == "mayorista" and producto["precio_mayorista"] is not None
            else producto["precio_minorista"]
        )
        return {
            "origen": "ean13_o_interno",
            "codigo_leido": limpio,
            "producto": producto,
            "cantidad_detectada": Decimal("1.000"),
            "subtotal_estimado": precio_unit.quantize(Decimal("0.01")),
        }


def listar_productos(
    buscar: str | None = None,
    solo_activos: bool = True,
    limite: int = 50,
    *,
    incluir_costos: bool = False,
) -> list[dict[str, Any]]:
    condiciones: list[sql.Composable] = []
    params: list[Any] = []

    if solo_activos:
        condiciones.append(sql.SQL("p.activo = TRUE"))
    if buscar:
        limpio = buscar.strip()
        if limpio:
            condiciones.append(
                sql.SQL(
                    r"(p.nombre ILIKE %s ESCAPE '\' OR p.codigo_barras = %s OR p.plu_balanza = %s)"
                )
            )
            params.extend([f"%{_escapar_like(limpio)}%", limpio, limpio])

    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )
    if incluir_costos:
        query = sql.SQL(
            "SELECT {cols}, c.margen_default_pct AS categoria_margen_default_pct "
            "FROM productos p "
            "JOIN categorias c ON c.id = p.categoria_id "
            "{where} ORDER BY p.nombre ASC LIMIT %s;"
        ).format(cols=_cols_sql(True, alias="p"), where=where_sql)
    else:
        query = sql.SQL(
            "SELECT {cols} FROM productos p {where} ORDER BY p.nombre ASC LIMIT %s;"
        ).format(cols=_cols_sql(False, alias="p"), where=where_sql)
    params.append(limite)

    with get_db_cursor() as cur:
        cur.execute(query, params)
        filas = cur.fetchall()
        if incluir_costos:
            return [_enriquecer_producto_admin(fila) for fila in filas]
        return filas


def obtener_producto(
    producto_id: int,
    *,
    solo_activo: bool = False,
    incluir_costos: bool = False,
) -> dict[str, Any]:
    filtro_activo = sql.SQL(" AND p.activo = TRUE") if solo_activo else sql.SQL("")
    if incluir_costos:
        query = sql.SQL(
            "SELECT {cols}, c.margen_default_pct AS categoria_margen_default_pct "
            "FROM productos p "
            "JOIN categorias c ON c.id = p.categoria_id "
            "WHERE p.id = %s{filtro};"
        ).format(cols=_cols_sql(True, alias="p"), filtro=filtro_activo)
    else:
        query = sql.SQL(
            "SELECT {cols} FROM productos p WHERE p.id = %s{filtro};"
        ).format(cols=_cols_sql(False, alias="p"), filtro=filtro_activo)
    with get_db_cursor() as cur:
        cur.execute(query, (producto_id,))
        producto = cur.fetchone()
    if not producto:
        raise NotFoundError(
            f"Producto id={producto_id} no encontrado.",
            code="PRODUCT_NOT_FOUND",
        )
    if incluir_costos:
        return _enriquecer_producto_admin(producto)
    return producto


def crear_producto(
    datos: ProductoCreate,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    cols = _cols_sql(True)
    try:
        with get_db_cursor() as cur:
            cur.execute(
                "SELECT margen_default_pct FROM categorias WHERE id = %s FOR SHARE;",
                (datos.categoria_id,),
            )
            cat = cur.fetchone()
            if not cat:
                raise NotFoundError(
                    f"Categoría id={datos.categoria_id} no encontrada.",
                    code="CATEGORY_NOT_FOUND",
                )

            query = sql.SQL(
                """
                INSERT INTO productos (
                    codigo_barras, plu_balanza, nombre, categoria_id, proveedor_id,
                    tipo_unidad, costo_unitario_actual, alicuota_iva, margen_objetivo_pct,
                    auto_actualizar_precio, precio_minorista, precio_mayorista,
                    stock_actual, stock_minimo, aplica_descuento_medio_pago
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING {cols};
                """
            ).format(cols=cols)
            cur.execute(
                query,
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
                    datos.auto_actualizar_precio,
                    datos.precio_minorista,
                    datos.precio_mayorista,
                    datos.stock_actual,
                    datos.stock_minimo,
                    datos.aplica_descuento_medio_pago,
                ),
            )
            creado = cur.fetchone()
            if creado is None:
                raise AppError("No se pudo recuperar el producto recién creado.")
            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="ALTA_PRODUCTO",
                tabla_afectada="productos",
                registro_id=creado["id"],
                detalle={
                    "nombre": creado["nombre"],
                    "codigo_barras": creado["codigo_barras"],
                    "plu_balanza": creado["plu_balanza"],
                    "margen_objetivo_pct": _valor_auditoria(creado["margen_objetivo_pct"]),
                    "auto_actualizar_precio": creado["auto_actualizar_precio"],
                },
                ip_origen=ip_origen,
            )
            return _enriquecer_producto_admin(
                {**creado, "categoria_margen_default_pct": cat["margen_default_pct"]}
            )
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            "Ya existe un producto con ese codigo_barras o plu_balanza.",
            code="PRODUCT_ALREADY_EXISTS",
        ) from exc


def _valor_auditoria(valor: Any) -> Any:
    return str(valor) if isinstance(valor, Decimal) else valor


def actualizar_producto(
    producto_id: int,
    datos: ProductoUpdate,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Actualiza un producto y audita cambios en historial_precios y logs_auditoria."""
    cols = _cols_sql(True)
    try:
        with get_db_cursor() as cur:
            select_query = sql.SQL(
                "SELECT {cols}, c.margen_default_pct AS categoria_margen_default_pct "
                "FROM productos p "
                "JOIN categorias c ON c.id = p.categoria_id "
                "WHERE p.id = %s FOR UPDATE OF p;"
            ).format(cols=_cols_sql(True, alias="p"))
            cur.execute(select_query, (producto_id,))
            actual = cur.fetchone()
            if not actual:
                raise NotFoundError(
                    f"Producto id={producto_id} no encontrado.",
                    code="PRODUCT_NOT_FOUND",
                )

            raw_campos = datos.model_dump(exclude_unset=True, exclude={"motivo_cambio"})
            campos = {k: v for k, v in raw_campos.items() if k in _CAMPOS_ACTUALIZABLES}
            if not campos:
                return _enriquecer_producto_admin(actual)

            categoria_margen_pct = actual["categoria_margen_default_pct"]
            if "categoria_id" in campos:
                cur.execute(
                    "SELECT margen_default_pct FROM categorias WHERE id = %s FOR SHARE;",
                    (campos["categoria_id"],),
                )
                cat = cur.fetchone()
                if not cat:
                    raise NotFoundError(
                        f"Categoría id={campos['categoria_id']} no encontrada.",
                        code="CATEGORY_NOT_FOUND",
                    )
                categoria_margen_pct = cat["margen_default_pct"]

            codigo_final = (
                campos["codigo_barras"] if "codigo_barras" in campos else actual["codigo_barras"]
            )
            plu_final = (
                campos["plu_balanza"] if "plu_balanza" in campos else actual["plu_balanza"]
            )
            if not codigo_final and not plu_final:
                raise BusinessRuleError(
                    "El producto debe conservar al menos un codigo_barras o un plu_balanza.",
                    code="PRODUCT_IDENTIFIER_REQUIRED",
                )

            asignaciones: list[sql.Composable] = [
                sql.SQL("{} = %s").format(sql.Identifier(col)) for col in campos
            ]
            asignaciones.append(sql.SQL("actualizado_en = NOW()"))
            valores = [*campos.values(), producto_id]

            update_query = sql.SQL(
                "UPDATE productos SET {sets} WHERE id = %s RETURNING {cols};"
            ).format(sets=sql.SQL(", ").join(asignaciones), cols=cols)
            cur.execute(update_query, valores)
            actualizado = cur.fetchone()
            if actualizado is None:
                raise AppError(f"No se pudo recuperar el producto actualizado id={producto_id}.")

            cambio_costo = actual["costo_unitario_actual"] != actualizado["costo_unitario_actual"]
            cambio_min = actual["precio_minorista"] != actualizado["precio_minorista"]
            cambio_may = actual["precio_mayorista"] != actualizado["precio_mayorista"]

            if cambio_costo or cambio_min or cambio_may:
                cur.execute(
                    """
                    INSERT INTO historial_precios (
                        producto_id, usuario_id, compra_id,
                        costo_anterior, costo_nuevo,
                        precio_minorista_anterior, precio_minorista_nuevo,
                        precio_mayorista_anterior, precio_mayorista_nuevo,
                        motivo
                    ) VALUES (%s, %s, NULL, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    (
                        producto_id,
                        usuario_id,
                        actual["costo_unitario_actual"],
                        actualizado["costo_unitario_actual"],
                        actual["precio_minorista"],
                        actualizado["precio_minorista"],
                        actual["precio_mayorista"],
                        actualizado["precio_mayorista"],
                        datos.motivo_cambio or "Ajuste manual desde catálogo",
                    ),
                )

            cambios = {
                k: {
                    "antes": _valor_auditoria(actual[k]),
                    "despues": _valor_auditoria(actualizado[k]),
                }
                for k in sorted(campos.keys())
                if actual[k] != actualizado[k]
            }
            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="ACTUALIZAR_PRODUCTO",
                tabla_afectada="productos",
                registro_id=producto_id,
                detalle={
                    "campos": sorted(campos.keys()),
                    "cambios": cambios,
                    "motivo": datos.motivo_cambio,
                },
                ip_origen=ip_origen,
            )
            return _enriquecer_producto_admin(
                {**actualizado, "categoria_margen_default_pct": categoria_margen_pct}
            )
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            "Ya existe un producto con ese codigo_barras o plu_balanza.",
            code="PRODUCT_ALREADY_EXISTS",
        ) from exc
        