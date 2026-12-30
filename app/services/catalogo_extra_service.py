from typing import Any

from psycopg import errors as pg_errors
from psycopg import sql

from app.core.exceptions import AppError, BusinessRuleError, ConflictError, NotFoundError
from app.core.security import registrar_auditoria
from app.database import get_db_cursor
from app.schemas.catalogo_extra import (
    CategoriaCreate,
    CategoriaUpdate,
    MedioPagoUpdate,
    PromocionCreate,
    PromocionUpdate,
    ProveedorCreate,
    ProveedorUpdate,
)


def _escapar_like(valor: str) -> str:
    return valor.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def listar_categorias(*, incluir_margenes: bool = False) -> list[dict[str, Any]]:
    cols = (
        sql.SQL("id, nombre, margen_default_pct")
        if incluir_margenes
        else sql.SQL("id, nombre")
    )
    query = sql.SQL("SELECT {cols} FROM categorias ORDER BY nombre ASC;").format(cols=cols)
    with get_db_cursor() as cur:
        cur.execute(query)
        return cur.fetchall()


def crear_categoria(
    datos: CategoriaCreate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    try:
        with get_db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO categorias (nombre, margen_default_pct)
                VALUES (%s, %s)
                RETURNING id, nombre, margen_default_pct;
                """,
                (datos.nombre, datos.margen_default_pct),
            )
            cat = cur.fetchone()
            if cat is None:
                raise AppError("No se pudo recuperar la categoría recién creada.")
            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="CREAR_CATEGORIA",
                tabla_afectada="categorias",
                registro_id=cat["id"],
                detalle={
                    "nombre": cat["nombre"],
                    "margen_default_pct": str(cat["margen_default_pct"]),
                },
                ip_origen=ip_origen,
            )
            return cat
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            f"Ya existe una categoría con el nombre '{datos.nombre}'.",
            code="CATEGORY_EXISTS",
        ) from exc


def actualizar_categoria(
    categoria_id: int,
    datos: CategoriaUpdate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    cambios = datos.model_dump(exclude_unset=True)
    set_cols: list[sql.Composable] = []
    params: list[Any] = []
    for col in ("nombre", "margen_default_pct"):
        if col in cambios:
            set_cols.append(sql.SQL("{} = %s").format(sql.Identifier(col)))
            params.append(cambios[col])

    query = sql.SQL(
        """
        UPDATE categorias
        SET {sets}
        WHERE id = %s
        RETURNING id, nombre, margen_default_pct;
        """
    ).format(sets=sql.SQL(", ").join(set_cols))

    try:
        with get_db_cursor() as cur:
            cur.execute("SELECT id FROM categorias WHERE id = %s FOR UPDATE;", (categoria_id,))
            if not cur.fetchone():
                raise NotFoundError(
                    f"Categoría id={categoria_id} no encontrada.",
                    code="CATEGORY_NOT_FOUND",
                )
            cur.execute(query, [*params, categoria_id])
            actualizada = cur.fetchone()
            if actualizada is None:
                raise AppError("No se pudo actualizar la categoría.")
            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="ACTUALIZAR_CATEGORIA",
                tabla_afectada="categorias",
                registro_id=categoria_id,
                detalle={k: str(v) for k, v in cambios.items()},
                ip_origen=ip_origen,
            )
            return actualizada
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            "Ya existe otra categoría con ese nombre.",
            code="CATEGORY_EXISTS",
        ) from exc


def listar_proveedores(
    *,
    buscar: str | None = None,
    solo_activos: bool = True,
) -> list[dict[str, Any]]:
    condiciones: list[sql.Composable] = []
    params: list[Any] = []
    if solo_activos:
        condiciones.append(sql.SQL("activo = TRUE"))
    if buscar is not None:
        limpio = buscar.strip()
        if limpio:
            patron = f"%{_escapar_like(limpio)}%"
            condiciones.append(
                sql.SQL(
                    r"(razon_social ILIKE %s ESCAPE '\' OR COALESCE(cuit, '') ILIKE %s ESCAPE '\')"
                )
            )
            params.extend([patron, patron])
    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )
    query = sql.SQL(
        """
        SELECT id, razon_social, cuit, telefono, activo
        FROM proveedores
        {where}
        ORDER BY razon_social ASC;
        """
    ).format(where=where_sql)
    with get_db_cursor() as cur:
        cur.execute(query, params)
        return cur.fetchall()


def crear_proveedor(
    datos: ProveedorCreate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    try:
        with get_db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO proveedores (razon_social, cuit, telefono)
                VALUES (%s, %s, %s)
                RETURNING id, razon_social, cuit, telefono, activo;
                """,
                (datos.razon_social, datos.cuit, datos.telefono),
            )
            prov = cur.fetchone()
            if prov is None:
                raise AppError("No se pudo recuperar el proveedor recién creado.")
            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="CREAR_PROVEEDOR",
                tabla_afectada="proveedores",
                registro_id=prov["id"],
                detalle={"razon_social": prov["razon_social"], "cuit": prov["cuit"]},
                ip_origen=ip_origen,
            )
            return prov
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            "Ya existe un proveedor registrado con ese CUIT.",
            code="SUPPLIER_CUIT_EXISTS",
        ) from exc


def actualizar_proveedor(
    proveedor_id: int,
    datos: ProveedorUpdate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    cambios = datos.model_dump(exclude_unset=True)
    set_cols: list[sql.Composable] = []
    params: list[Any] = []
    for col in ("razon_social", "cuit", "telefono", "activo"):
        if col in cambios:
            set_cols.append(sql.SQL("{} = %s").format(sql.Identifier(col)))
            params.append(cambios[col])
    query = sql.SQL(
        """
        UPDATE proveedores
        SET {sets}
        WHERE id = %s
        RETURNING id, razon_social, cuit, telefono, activo;
        """
    ).format(sets=sql.SQL(", ").join(set_cols))
    try:
        with get_db_cursor() as cur:
            cur.execute("SELECT id FROM proveedores WHERE id = %s FOR UPDATE;", (proveedor_id,))
            if not cur.fetchone():
                raise NotFoundError(
                    f"Proveedor id={proveedor_id} no encontrado.",
                    code="SUPPLIER_NOT_FOUND",
                )
            cur.execute(query, [*params, proveedor_id])
            actualizado = cur.fetchone()
            if actualizado is None:
                raise AppError("No se pudo actualizar el proveedor.")
            registrar_auditoria(
                cur,
                usuario_id=usuario_id,
                accion="ACTUALIZAR_PROVEEDOR",
                tabla_afectada="proveedores",
                registro_id=proveedor_id,
                detalle=cambios,
                ip_origen=ip_origen,
            )
            return actualizado
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            "Ya existe otro proveedor registrado con ese CUIT.",
            code="SUPPLIER_CUIT_EXISTS",
        ) from exc


def listar_medios_pago(
    *,
    solo_activos: bool = True,
    incluir_comisiones: bool = False,
) -> list[dict[str, Any]]:
    cols = (
        sql.SQL(
            "medio_pago, descripcion, comision_bancaria_pct, porcentaje_descuento, "
            "dias_acreditacion, permite_promociones, activo"
        )
        if incluir_comisiones
        else sql.SQL(
            "medio_pago, descripcion, porcentaje_descuento, permite_promociones, activo"
        )
    )
    where_sql = sql.SQL("WHERE activo = TRUE") if solo_activos else sql.SQL("")
    query = sql.SQL(
        "SELECT {cols} FROM config_medios_pago {where} ORDER BY medio_pago ASC;"
    ).format(cols=cols, where=where_sql)
    with get_db_cursor() as cur:
        cur.execute(query)
        return cur.fetchall()


def actualizar_medio_pago(
    medio_pago: str,
    datos: MedioPagoUpdate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    clave = medio_pago.strip().lower()
    cambios = datos.model_dump(exclude_unset=True)
    set_cols: list[sql.Composable] = []
    params: list[Any] = []
    for col in (
        "descripcion",
        "comision_bancaria_pct",
        "porcentaje_descuento",
        "dias_acreditacion",
        "permite_promociones",
        "activo",
    ):
        if col in cambios:
            set_cols.append(sql.SQL("{} = %s").format(sql.Identifier(col)))
            params.append(cambios[col])

    query = sql.SQL(
        """
        UPDATE config_medios_pago
        SET {sets}
        WHERE medio_pago = %s
        RETURNING medio_pago, descripcion, comision_bancaria_pct,
                  porcentaje_descuento, dias_acreditacion, permite_promociones, activo;
        """
    ).format(sets=sql.SQL(", ").join(set_cols))

    with get_db_cursor() as cur:
        cur.execute(
            "SELECT medio_pago FROM config_medios_pago WHERE medio_pago = %s FOR UPDATE;",
            (clave,),
        )
        if not cur.fetchone():
            raise NotFoundError(
                f"Medio de pago '{clave}' no encontrado.",
                code="PAYMENT_METHOD_NOT_FOUND",
            )
        cur.execute(query, [*params, clave])
        actualizado = cur.fetchone()
        if actualizado is None:
            raise AppError("No se pudo actualizar el medio de pago.")
        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            accion="ACTUALIZAR_MEDIO_PAGO",
            tabla_afectada="config_medios_pago",
            registro_id=None,
            detalle={"medio_pago": clave, **{k: str(v) for k, v in cambios.items()}},
            ip_origen=ip_origen,
        )
        return actualizado


def _cargar_detalles_promociones(
    cur: Any,
    promo_ids: list[int],
) -> dict[int, list[dict[str, Any]]]:
    if not promo_ids:
        return {}
    cur.execute(
        """
        SELECT dp.id, dp.promocion_id, dp.producto_id,
               p.nombre AS producto_nombre, dp.cantidad_requerida
        FROM detalle_promociones dp
        JOIN productos p ON p.id = dp.producto_id
        WHERE dp.promocion_id = ANY(%s)
        ORDER BY dp.id ASC;
        """,
        (promo_ids,),
    )
    agrupado: dict[int, list[dict[str, Any]]] = {}
    for row in cur.fetchall():
        pid = int(row["promocion_id"])
        agrupado.setdefault(pid, []).append(
            {
                "id": row["id"],
                "producto_id": row["producto_id"],
                "producto_nombre": row["producto_nombre"],
                "cantidad_requerida": row["cantidad_requerida"],
            }
        )
    return agrupado


def _cargar_medios_pago_promociones(
    cur: Any,
    promo_ids: list[int],
) -> dict[int, list[str]]:
    if not promo_ids:
        return {}
    cur.execute(
        """
        SELECT promocion_id, medio_pago
        FROM promocion_medios_pago
        WHERE promocion_id = ANY(%s)
        ORDER BY promocion_id ASC, medio_pago ASC;
        """,
        (promo_ids,),
    )
    agrupado: dict[int, list[str]] = {}
    for row in cur.fetchall():
        pid = int(row["promocion_id"])
        agrupado.setdefault(pid, []).append(str(row["medio_pago"]))
    return agrupado


def _validar_medios_pago_promo(cur: Any, medios_pago: list[str]) -> list[str]:
    medios_ordenados = sorted(set(medios_pago))
    cur.execute(
        """
        SELECT medio_pago, activo, permite_promociones
        FROM config_medios_pago
        WHERE medio_pago = ANY(%s)
        ORDER BY medio_pago ASC
        FOR SHARE;
        """,
        (medios_ordenados,),
    )
    filas = {str(row["medio_pago"]): row for row in cur.fetchall()}

    faltantes = [m for m in medios_ordenados if m not in filas]
    if faltantes:
        raise BusinessRuleError(
            f"Medio(s) de pago inexistente(s): {', '.join(faltantes)}.",
            code="INVALID_PAYMENT_METHOD",
        )

    inactivos = [m for m in medios_ordenados if not filas[m]["activo"]]
    if inactivos:
        raise BusinessRuleError(
            f"Medio(s) de pago inactivo(s): {', '.join(inactivos)}.",
            code="PAYMENT_METHOD_INACTIVE",
        )

    no_habilitados = [m for m in medios_ordenados if not filas[m]["permite_promociones"]]
    if no_habilitados:
        raise BusinessRuleError(
            "Medio(s) de pago no habilitado(s) para promociones: "
            f"{', '.join(no_habilitados)}.",
            code="PAYMENT_METHOD_PROMOS_DISABLED",
        )

    return medios_ordenados


def _reemplazar_medios_pago_promo(
    cur: Any,
    promo_id: int,
    medios_pago: list[str],
) -> None:
    cur.execute("DELETE FROM promocion_medios_pago WHERE promocion_id = %s;", (promo_id,))
    if medios_pago:
        cur.executemany(
            """
            INSERT INTO promocion_medios_pago (promocion_id, medio_pago)
            VALUES (%s, %s);
            """,
            [(promo_id, medio) for medio in medios_pago],
        )


def listar_promociones(
    *,
    solo_activas: bool = True,
    vigentes_ahora: bool = False,
) -> list[dict[str, Any]]:
    condiciones: list[sql.Composable] = []
    if solo_activas:
        condiciones.append(sql.SQL("activa = TRUE"))
    if vigentes_ahora:
        condiciones.append(sql.SQL("fecha_inicio <= NOW()"))
        condiciones.append(sql.SQL("(fecha_fin IS NULL OR fecha_fin >= NOW())"))
    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )
    query = sql.SQL(
        """
        SELECT id, nombre, tipo_promo, precio_promocional_total, descuento_porcentaje,
               aplica_tipo_precio, solo_efectivo_transferencia,
               fecha_inicio, fecha_fin, activa
        FROM promociones
        {where}
        ORDER BY activa DESC, id DESC;
        """
    ).format(where=where_sql)

    with get_db_cursor() as cur:
        cur.execute(query)
        promos = cur.fetchall()
        promo_ids = [int(p["id"]) for p in promos]
        detalles_map = _cargar_detalles_promociones(cur, promo_ids)
        medios_map = _cargar_medios_pago_promociones(cur, promo_ids)
    return [
        {
            **p,
            "detalles": detalles_map.get(int(p["id"]), []),
            "medios_pago": medios_map.get(int(p["id"]), []),
        }
        for p in promos
    ]


def crear_promocion(
    datos: PromocionCreate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    ids_prods = sorted(d.producto_id for d in datos.detalles)
    with get_db_cursor() as cur:
        cur.execute(
            "SELECT id FROM productos WHERE id = ANY(%s) ORDER BY id ASC;",
            (ids_prods,),
        )
        existentes = {int(row["id"]) for row in cur.fetchall()}
        faltantes = [pid for pid in ids_prods if pid not in existentes]
        if faltantes:
            raise NotFoundError(
                f"Producto(s) no encontrado(s): {faltantes}.",
                code="PRODUCT_NOT_FOUND",
            )

        medios_validos = _validar_medios_pago_promo(cur, datos.medios_pago)

        if datos.fecha_inicio is not None:
            cur.execute(
                """
                INSERT INTO promociones (
                    nombre, tipo_promo, precio_promocional_total, descuento_porcentaje,
                    aplica_tipo_precio, solo_efectivo_transferencia,
                    fecha_inicio, fecha_fin, activa
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, nombre, tipo_promo, precio_promocional_total,
                          descuento_porcentaje, aplica_tipo_precio,
                          solo_efectivo_transferencia, fecha_inicio, fecha_fin, activa;
                """,
                (
                    datos.nombre,
                    datos.tipo_promo,
                    datos.precio_promocional_total,
                    datos.descuento_porcentaje,
                    datos.aplica_tipo_precio,
                    datos.solo_efectivo_transferencia,
                    datos.fecha_inicio,
                    datos.fecha_fin,
                    datos.activa,
                ),
            )
        else:
            cur.execute(
                """
                INSERT INTO promociones (
                    nombre, tipo_promo, precio_promocional_total, descuento_porcentaje,
                    aplica_tipo_precio, solo_efectivo_transferencia,
                    fecha_fin, activa
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, nombre, tipo_promo, precio_promocional_total,
                          descuento_porcentaje, aplica_tipo_precio,
                          solo_efectivo_transferencia, fecha_inicio, fecha_fin, activa;
                """,
                (
                    datos.nombre,
                    datos.tipo_promo,
                    datos.precio_promocional_total,
                    datos.descuento_porcentaje,
                    datos.aplica_tipo_precio,
                    datos.solo_efectivo_transferencia,
                    datos.fecha_fin,
                    datos.activa,
                ),
            )
        promo = cur.fetchone()
        if promo is None:
            raise AppError("No se pudo recuperar la promoción recién creada.")
        promo_id = int(promo["id"])

        for det in datos.detalles:
            cur.execute(
                """
                INSERT INTO detalle_promociones (promocion_id, producto_id, cantidad_requerida)
                VALUES (%s, %s, %s);
                """,
                (promo_id, det.producto_id, det.cantidad_requerida),
            )

        cur.executemany(
            """
            INSERT INTO promocion_medios_pago (promocion_id, medio_pago)
            VALUES (%s, %s);
            """,
            [(promo_id, medio) for medio in medios_validos],
        )

        detalles = _cargar_detalles_promociones(cur, [promo_id]).get(promo_id, [])
        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            accion="CREAR_PROMOCION",
            tabla_afectada="promociones",
            registro_id=promo_id,
            detalle={
                "nombre": promo["nombre"],
                "tipo_promo": promo["tipo_promo"],
                "aplica_tipo_precio": promo["aplica_tipo_precio"],
                "medios_pago": medios_validos,
            },
            ip_origen=ip_origen,
        )
        return {**promo, "detalles": detalles, "medios_pago": medios_validos}


def actualizar_promocion(
    promocion_id: int,
    datos: PromocionUpdate,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    cambios = datos.model_dump(exclude_unset=True)
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, nombre, tipo_promo, precio_promocional_total, descuento_porcentaje,
                   aplica_tipo_precio, solo_efectivo_transferencia,
                   fecha_inicio, fecha_fin, activa
            FROM promociones
            WHERE id = %s
            FOR UPDATE;
            """,
            (promocion_id,),
        )
        actual = cur.fetchone()
        if not actual:
            raise NotFoundError(
                f"Promoción id={promocion_id} no encontrada.",
                code="PROMO_NOT_FOUND",
            )

        tipo = actual["tipo_promo"]
        precio_nuevo = (
            cambios["precio_promocional_total"]
            if "precio_promocional_total" in cambios
            else actual["precio_promocional_total"]
        )
        desc_nuevo = (
            cambios["descuento_porcentaje"]
            if "descuento_porcentaje" in cambios
            else actual["descuento_porcentaje"]
        )
        inicio_nuevo = cambios.get("fecha_inicio", actual["fecha_inicio"])
        fin_nuevo = cambios.get("fecha_fin", actual["fecha_fin"])

        if tipo == "cantidad_mismo_producto":
            if precio_nuevo is None or desc_nuevo is not None:
                raise BusinessRuleError(
                    "cantidad_mismo_producto exige precio_promocional_total "
                    "y descuento_porcentaje nulo.",
                    code="PROMO_INVALID_BENEFIT",
                )
            if datos.detalles is not None and len(datos.detalles) != 1:
                raise BusinessRuleError(
                    "cantidad_mismo_producto debe incluir exactamente 1 producto.",
                    code="PROMO_INVALID_PRODUCTS",
                )
        elif tipo == "descuento_porcentaje":
            if desc_nuevo is None or precio_nuevo is not None:
                raise BusinessRuleError(
                    "descuento_porcentaje exige descuento_porcentaje "
                    "y precio_promocional_total nulo.",
                    code="PROMO_INVALID_BENEFIT",
                )
        elif cambios.get("activa") is True:
            raise BusinessRuleError(
                f"El tipo de promoción '{tipo}' aún no está soportado en checkout.",
                code="PROMO_TYPE_NOT_SUPPORTED",
            )

        if inicio_nuevo is not None and fin_nuevo is not None and fin_nuevo <= inicio_nuevo:
            raise BusinessRuleError(
                "fecha_fin debe ser posterior a fecha_inicio.",
                code="PROMO_INVALID_DATES",
            )

        medios_validos: list[str] | None = None
        medios_anteriores: list[str] | None = None
        if datos.medios_pago is not None:
            medios_validos = _validar_medios_pago_promo(cur, datos.medios_pago)
            medios_anteriores = _cargar_medios_pago_promociones(cur, [promocion_id]).get(
                promocion_id, []
            )

        set_cols: list[sql.Composable] = []
        params: list[Any] = []
        for col in (
            "nombre",
            "precio_promocional_total",
            "descuento_porcentaje",
            "aplica_tipo_precio",
            "solo_efectivo_transferencia",
            "fecha_inicio",
            "fecha_fin",
            "activa",
        ):
            if col in cambios:
                set_cols.append(sql.SQL("{} = %s").format(sql.Identifier(col)))
                params.append(cambios[col])

        if set_cols:
            query = sql.SQL(
                """
                UPDATE promociones
                SET {sets}
                WHERE id = %s
                RETURNING id, nombre, tipo_promo, precio_promocional_total,
                          descuento_porcentaje, aplica_tipo_precio,
                          solo_efectivo_transferencia, fecha_inicio, fecha_fin, activa;
                """
            ).format(sets=sql.SQL(", ").join(set_cols))
            cur.execute(query, [*params, promocion_id])
            promo = cur.fetchone()
            if promo is None:
                raise AppError("No se pudo actualizar la promoción.")
        else:
            promo = actual

        if datos.detalles is not None:
            ids_prods = sorted(d.producto_id for d in datos.detalles)
            cur.execute(
                "SELECT id FROM productos WHERE id = ANY(%s) ORDER BY id ASC;",
                (ids_prods,),
            )
            existentes = {int(row["id"]) for row in cur.fetchall()}
            faltantes = [pid for pid in ids_prods if pid not in existentes]
            if faltantes:
                raise NotFoundError(
                    f"Producto(s) no encontrado(s): {faltantes}.",
                    code="PRODUCT_NOT_FOUND",
                )
            cur.execute("DELETE FROM detalle_promociones WHERE promocion_id = %s;", (promocion_id,))
            for det in datos.detalles:
                cur.execute(
                    """
                    INSERT INTO detalle_promociones (promocion_id, producto_id, cantidad_requerida)
                    VALUES (%s, %s, %s);
                    """,
                    (promocion_id, det.producto_id, det.cantidad_requerida),
                )

        if medios_validos is not None:
            _reemplazar_medios_pago_promo(cur, promocion_id, medios_validos)
            medios_pago_resp = medios_validos
        else:
            medios_pago_resp = _cargar_medios_pago_promociones(cur, [promocion_id]).get(
                promocion_id, []
            )

        detalles = _cargar_detalles_promociones(cur, [promocion_id]).get(promocion_id, [])
        detalle_audit: dict[str, Any] = {"campos": sorted(cambios.keys())}
        if "aplica_tipo_precio" in cambios:
            detalle_audit["aplica_tipo_precio_anterior"] = actual["aplica_tipo_precio"]
            detalle_audit["aplica_tipo_precio_nuevo"] = promo["aplica_tipo_precio"]
        if medios_validos is not None:
            detalle_audit["medios_pago_anteriores"] = medios_anteriores or []
            detalle_audit["medios_pago_nuevos"] = medios_validos

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            accion="ACTUALIZAR_PROMOCION",
            tabla_afectada="promociones",
            registro_id=promocion_id,
            detalle=detalle_audit,
            ip_origen=ip_origen,
        )
        return {**promo, "detalles": detalles, "medios_pago": medios_pago_resp}
