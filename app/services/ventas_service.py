import hashlib
import json
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg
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
from app.schemas.ventas import (
    ItemVentaInput,
    PagoCotizacionInput,
    PagoVentaInput,
    VentaCotizarRequest,
    VentaCreate,
    VentaResponse,
)

_INTERNAL_LINE_KEYS = frozenset(
    {
        "costo_historico",
        "aplica_mp",
        "subtotal_lista",
        "promocion_nombre",
        "descuento_promocion_aplicado",
        "stock_disponible",
        "stock_suficiente",
    }
)


def _hash_payload_venta(datos: VentaCreate) -> str:
    canonico = json.dumps(
        datos.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def _q2(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _cargar_configs_medios_pago(
    cur: psycopg.Cursor[dict[str, Any]],
    pagos: Sequence[PagoVentaInput | PagoCotizacionInput],
) -> tuple[dict[str, dict[str, Any]], bool]:
    medios = sorted({p.medio_pago for p in pagos})
    if not medios:
        return {}, True
    cur.execute(
        """
        SELECT medio_pago, porcentaje_descuento, comision_bancaria_pct, permite_promociones
        FROM config_medios_pago
        WHERE medio_pago = ANY(%s) AND activo = TRUE;
        """,
        (medios,),
    )
    configs = {row["medio_pago"]: row for row in cur.fetchall()}

    if len(configs) != len(medios):
        faltantes = ", ".join(m for m in medios if m not in configs)
        raise BusinessRuleError(
            f"Medio(s) de pago inválidos o inactivos: {faltantes}.",
            code="INVALID_PAYMENT_METHOD",
        )

    permite_promos = all(bool(configs[m]["permite_promociones"]) for m in medios)
    return configs, permite_promos


def _agrupar_items(items: list[ItemVentaInput]) -> list[tuple[int, Decimal]]:
    acumulados: dict[int, Decimal] = {}
    for item in items:
        acumulados[item.producto_id] = (
            acumulados.get(item.producto_id, Decimal("0.000")) + item.cantidad
        )
    return list(acumulados.items())


def _calcular_mejor_promo(
    promos: list[dict[str, Any]],
    cantidad: Decimal,
    precio_lista: Decimal,
    subtotal_lista: Decimal,
) -> tuple[int | None, Decimal]:
    mejor_id: int | None = None
    mejor_subtotal = subtotal_lista

    for promo in promos:
        cant_req = Decimal(promo["cantidad_requerida"])
        if cantidad < cant_req:
            continue

        if promo["tipo_promo"] == "cantidad_mismo_producto":
            if promo["precio_promocional_total"] is None:
                continue
            grupos = int(cantidad // cant_req)
            resto = cantidad - (cant_req * grupos)
            candidato = _q2(
                (grupos * Decimal(promo["precio_promocional_total"])) + (resto * precio_lista)
            )
        elif promo["tipo_promo"] == "descuento_porcentaje":
            if promo["descuento_porcentaje"] is None:
                continue
            pct = Decimal(promo["descuento_porcentaje"]) / Decimal("100")
            candidato = subtotal_lista - _q2(subtotal_lista * pct)
        else:
            continue

        if candidato < mejor_subtotal:
            mejor_subtotal = candidato
            mejor_id = int(promo["promocion_id"])

    return mejor_id, mejor_subtotal


def _distribuir_descuento_en_lineas(
    lineas: list[dict[str, Any]],
    descuento_total: Decimal,
) -> None:
    elegibles = [ln for ln in lineas if ln["aplica_mp"] and ln["promocion_id"] is None]
    if descuento_total <= 0 or not elegibles:
        return

    base_elegible = sum((ln["subtotal"] for ln in elegibles), Decimal("0.00"))
    restante = descuento_total

    for idx, ln in enumerate(elegibles):
        if idx == len(elegibles) - 1:
            desc_linea = restante
        else:
            desc_linea = _q2(descuento_total * (ln["subtotal"] / base_elegible))
            restante -= desc_linea

        ln["descuento_medio_pago_aplicado"] = desc_linea
        ln["subtotal"] = _q2(ln["subtotal"] - desc_linea)
        ln["precio_unitario_aplicado"] = _q2(ln["subtotal"] / ln["cantidad"])


def _cargar_promociones_por_producto(
    cur: psycopg.Cursor[dict[str, Any]],
    ids_productos: list[int],
    tipo_precio: str,
) -> dict[int, list[dict[str, Any]]]:
    promos_por_prod: dict[int, list[dict[str, Any]]] = {}
    cur.execute(
        """
        SELECT p.id AS promocion_id,
               p.nombre AS promocion_nombre,
               p.tipo_promo,
               p.aplica_tipo_precio,
               dp.producto_id,
               dp.cantidad_requerida,
               p.precio_promocional_total,
               p.descuento_porcentaje,
               COALESCE(
                   ARRAY_AGG(DISTINCT pmp.medio_pago::TEXT ORDER BY pmp.medio_pago::TEXT)
                   FILTER (WHERE pmp.medio_pago IS NOT NULL),
                   ARRAY[]::TEXT[]
               ) AS medios_pago
        FROM promociones p
        JOIN detalle_promociones dp ON dp.promocion_id = p.id
        LEFT JOIN promocion_medios_pago pmp ON pmp.promocion_id = p.id
        WHERE p.activa = TRUE
          AND p.tipo_promo IN ('cantidad_mismo_producto', 'descuento_porcentaje')
          AND p.aplica_tipo_precio IN (%s, 'ambos')
          AND dp.producto_id = ANY(%s)
          AND p.fecha_inicio <= NOW()
          AND (p.fecha_fin IS NULL OR p.fecha_fin >= NOW())
        GROUP BY p.id, p.nombre, p.tipo_promo, p.aplica_tipo_precio,
                 dp.producto_id, dp.cantidad_requerida,
                 p.precio_promocional_total, p.descuento_porcentaje
        ORDER BY p.id ASC;
        """,
        (tipo_precio, ids_productos),
    )
    for row in cur.fetchall():
        promos_por_prod.setdefault(row["producto_id"], []).append(row)
    return promos_por_prod

def _filtrar_promos_elegibles(
    promos: list[dict[str, Any]],
    *,
    tipo_precio: str,
    medios_pago: set[str],
) -> list[dict[str, Any]]:
    elegibles: list[dict[str, Any]] = []
    for promo in promos:
        alcance_lista = promo.get("aplica_tipo_precio", "ambos")
        if alcance_lista not in (tipo_precio, "ambos"):
            continue

        medios_promo = {str(m) for m in (promo.get("medios_pago") or ())}
        if not medios_promo:
            continue
        if medios_pago and not medios_pago.issubset(medios_promo):
            continue

        elegibles.append(promo)
    return elegibles


def _calcular_lineas_y_descuentos(
    *,
    items_agrupados: list[tuple[int, Decimal]],
    tipo_precio: str,
    productos_db: dict[int, dict[str, Any]],
    promos_por_prod: dict[int, list[dict[str, Any]]],
    pagos: Sequence[PagoVentaInput | PagoCotizacionInput],
    configs_mp: dict[str, dict[str, Any]],
    permite_promos: bool,
    validar_stock: bool,
    modo_cotizacion: bool,
) -> dict[str, Any]:
    montos = [p.monto if p.monto is not None else Decimal("0.00") for p in pagos]
    suma_pagos = _q2(sum(montos, Decimal("0.00")))
    tasas_distintas = {
        Decimal(configs_mp[p.medio_pago]["porcentaje_descuento"]) for p in pagos
    }

    if not tasas_distintas:
        tasa_unica: Decimal | None = Decimal("0.00")
    elif len(tasas_distintas) == 1:
        tasa_unica = next(iter(tasas_distintas))
    else:
        tasa_unica = None

    requiere_montos_mixto = (
        modo_cotizacion and tasa_unica is None and any(p.monto is None for p in pagos)
    )
    if tasa_unica is not None:
        pct_ref_promo = tasa_unica
    elif requiere_montos_mixto or suma_pagos <= 0:
        pct_ref_promo = Decimal("0.00")
    else:
        pct_ref_promo = (
            sum(
                (m * Decimal(configs_mp[p.medio_pago]["porcentaje_descuento"]))
                for p, m in zip(pagos, montos, strict=True)
            )
            / suma_pagos
        )

    lineas: list[dict[str, Any]] = []
    medios_pago_set = {p.medio_pago for p in pagos}
    for prod_id, cantidad in items_agrupados:
        prod = productos_db.get(prod_id)
        if not prod or not prod["activo"]:
            raise NotFoundError(
                f"Producto id={prod_id} no encontrado o inactivo.",
                code="PRODUCT_NOT_FOUND",
            )

        stock_disp = Decimal(prod["stock_actual"])
        stock_ok = stock_disp >= cantidad
        if validar_stock and not stock_ok:
            raise BusinessRuleError(
                f"Stock insuficiente para '{prod['nombre']}'. "
                f"Disponible: {prod['stock_actual']}, solicitado: {cantidad}.",
                code="INSUFFICIENT_STOCK",
            )

        precio_lista = Decimal(
            prod["precio_mayorista"]
            if tipo_precio == "mayorista" and prod["precio_mayorista"] is not None
            else prod["precio_minorista"]
        )
        subtotal_lista = _q2(precio_lista * cantidad)
        aplica_mp = bool(prod["aplica_descuento_medio_pago"])

        subtotal_con_mp_ref = subtotal_lista
        desc_mp_linea = Decimal("0.00")
        if tasa_unica is not None and aplica_mp and tasa_unica > 0:
            desc_mp_linea = _q2(subtotal_lista * (tasa_unica / Decimal("100")))
            subtotal_con_mp_ref = subtotal_lista - desc_mp_linea
        elif tasa_unica is None and aplica_mp and pct_ref_promo > 0:
            subtotal_con_mp_ref = subtotal_lista - _q2(
                subtotal_lista * (pct_ref_promo / Decimal("100"))
            )

        promo_id: int | None = None
        promo_nombre: str | None = None
        subtotal_linea = subtotal_lista
        desc_promo_linea = Decimal("0.00")
        if permite_promos:
            promos_elegibles = _filtrar_promos_elegibles(
                promos_por_prod.get(prod_id, []),
                tipo_precio=tipo_precio,
                medios_pago=medios_pago_set,
            )
            cand_id, cand_sub = _calcular_mejor_promo(
                promos_elegibles,
                cantidad,
                precio_lista,
                subtotal_lista,
            )
            if cand_id is not None and cand_sub <= subtotal_con_mp_ref:
                promo_id = cand_id
                subtotal_linea = cand_sub
                desc_mp_linea = Decimal("0.00")
                desc_promo_linea = _q2(subtotal_lista - cand_sub)
                promo_nombre = next(
                    (
                        pr["promocion_nombre"]
                        for pr in promos_elegibles
                        if int(pr["promocion_id"]) == cand_id
                    ),
                    None,
                )


        if tasa_unica is not None and promo_id is None:
            subtotal_linea = _q2(subtotal_lista - desc_mp_linea)

        lineas.append(
            {
                "producto_id": prod["id"],
                "nombre": prod["nombre"],
                "cantidad": cantidad,
                "precio_lista_unitario": _q2(precio_lista),
                "precio_unitario_aplicado": _q2(subtotal_linea / cantidad),
                "subtotal_lista": subtotal_lista,
                "costo_historico": _q2(Decimal(prod["costo_unitario_actual"])),
                "promocion_id": promo_id,
                "promocion_nombre": promo_nombre,
                "descuento_promocion_aplicado": desc_promo_linea,
                "descuento_medio_pago_aplicado": desc_mp_linea,
                "subtotal": subtotal_linea,
                "aplica_mp": aplica_mp,
                "stock_disponible": stock_disp,
                "stock_suficiente": stock_ok,
            }
        )

    descuentos_por_pago: list[Decimal] = []
    montos_exceden_total = False

    if tasa_unica is not None:
        descuento_total = _q2(
            sum((ln["descuento_medio_pago_aplicado"] for ln in lineas), Decimal("0.00"))
        )
        restante_desc = descuento_total
        for idx, monto in enumerate(montos):
            if idx == len(montos) - 1:
                desc_p = restante_desc
            else:
                desc_p = (
                    _q2(descuento_total * (monto / suma_pagos))
                    if suma_pagos > 0
                    else Decimal("0.00")
                )
                restante_desc -= desc_p
            descuentos_por_pago.append(desc_p)
        total_venta = _q2(sum((ln["subtotal"] for ln in lineas), Decimal("0.00")))
    elif requiere_montos_mixto:
        descuentos_por_pago = [Decimal("0.00")] * len(pagos)
        descuento_total = Decimal("0.00")
        total_venta = _q2(sum((ln["subtotal"] for ln in lineas), Decimal("0.00")))
    else:
        total_sin_desc = sum((ln["subtotal"] for ln in lineas), Decimal("0.00"))
        base_elegible = sum(
            (ln["subtotal"] for ln in lineas if ln["aplica_mp"] and ln["promocion_id"] is None),
            Decimal("0.00"),
        )
        ratio_elegible = (
            base_elegible / total_sin_desc if total_sin_desc > 0 else Decimal("0")
        )
        for pago, monto in zip(pagos, montos, strict=True):
            d_p = Decimal(configs_mp[pago.medio_pago]["porcentaje_descuento"]) / Decimal("100")
            d_eff = d_p * ratio_elegible
            if d_eff >= Decimal("1"):
                raise BusinessRuleError(
                    "Descuento del 100% no soportado en pagos mixtos.",
                    code="INVALID_MIXED_DISCOUNT",
                )
            desc_p = (
                _q2(monto * d_eff / (Decimal("1") - d_eff))
                if d_eff > 0
                else Decimal("0.00")
            )
            descuentos_por_pago.append(desc_p)
        descuento_total = _q2(sum(descuentos_por_pago, Decimal("0.00")))
        if modo_cotizacion and descuento_total > base_elegible:
            montos_exceden_total = True
            descuento_total = Decimal("0.00")
            descuentos_por_pago = [Decimal("0.00")] * len(pagos)
            total_venta = _q2(total_sin_desc)
        else:
            total_venta = _q2(total_sin_desc - descuento_total)
            _distribuir_descuento_en_lineas(lineas, descuento_total)

    subtotal_lista_total = _q2(
        sum((ln["subtotal_lista"] for ln in lineas), Decimal("0.00"))
    )
    descuento_promociones = _q2(
        sum((ln["descuento_promocion_aplicado"] for ln in lineas), Decimal("0.00"))
    )
    return {
        "lineas": lineas,
        "descuentos_por_pago": descuentos_por_pago,
        "subtotal_lista": subtotal_lista_total,
        "descuento_promociones": descuento_promociones,
        "descuento_medio_pago": descuento_total,
        "total_venta": total_venta,
        "suma_pagos": suma_pagos,
        "requiere_montos_pago_mixto": requiere_montos_mixto,
        "montos_exceden_total": montos_exceden_total,
    }


def registrar_venta(
    datos: VentaCreate,
    usuario_id: int,
    ip_origen: str | None = None,
    idempotency_key: str | None = None,
    *,
    es_admin: bool = False,
) -> tuple[dict[str, Any], bool]:
    items_agrupados = _agrupar_items(datos.items)

    with get_db_cursor() as cur:
        # 0. Idempotencia opcional por (clave, usuario_id, endpoint)
        if idempotency_key is not None:
            req_hash = _hash_payload_venta(datos)
            cur.execute(
                """
                INSERT INTO idempotency_keys (clave, usuario_id, endpoint, request_hash)
                VALUES (%s, %s, 'POST /ventas', %s)
                ON CONFLICT (clave, usuario_id, endpoint) DO NOTHING
                RETURNING clave;
                """,
                (idempotency_key, usuario_id, req_hash),
            )
            if cur.fetchone() is None:
                cur.execute(
                    """
                    SELECT request_hash, response_json
                    FROM idempotency_keys
                    WHERE clave = %s AND usuario_id = %s AND endpoint = 'POST /ventas';
                    """,
                    (idempotency_key, usuario_id),
                )
                existente = cur.fetchone()
                if existente is None:
                    raise ConflictError(
                        "No se pudo verificar la clave de idempotencia. Reintenta.",
                        code="IDEMPOTENCY_KEY_STATE_ERROR",
                    )
                if existente["request_hash"] != req_hash:
                    raise ConflictError(
                        "La Idempotency-Key ya fue usada con una venta diferente.",
                        code="IDEMPOTENCY_KEY_PAYLOAD_MISMATCH",
                    )
                if existente["response_json"] is None:
                    raise ConflictError(
                        "La solicitud con esta Idempotency-Key sigue en proceso.",
                        code="IDEMPOTENCY_KEY_IN_PROGRESS",
                    )
                return dict(existente["response_json"]), True

        # 1. Validar turno abierto, propiedad y bloqueo compartido contra cierre simultáneo
        cur.execute(
            """
            SELECT id, terminal_id, usuario_id, estado
            FROM turnos_caja
            WHERE id = %s FOR SHARE;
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
                "No podés registrar ventas en un turno abierto por otro operador.",
                code="SHIFT_OWNERSHIP_REQUIRED",
            )
        if turno["estado"] != "abierta":
            raise BusinessRuleError(
                "El turno de caja seleccionado se encuentra cerrado.",
                code="SHIFT_CLOSED",
            )

        # 2. Leer reglas de medios de pago
        configs_mp, permite_promos = _cargar_configs_medios_pago(cur, datos.pagos)

        # 3. Bloquear productos ordenados por ID (evita deadlocks)
        ids_productos = sorted(prod_id for prod_id, _ in items_agrupados)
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

        # 4. Cargar promociones activas soportadas
        promos_por_prod = (
            _cargar_promociones_por_producto(cur, ids_productos, datos.tipo_precio)
            if permite_promos
            else {}
        )

        # 5 y 6. Calcular líneas y descuentos por pago
        calculo = _calcular_lineas_y_descuentos(
            items_agrupados=items_agrupados,
            tipo_precio=datos.tipo_precio,
            productos_db=productos_db,
            promos_por_prod=promos_por_prod,
            pagos=datos.pagos,
            configs_mp=configs_mp,
            permite_promos=permite_promos,
            validar_stock=True,
            modo_cotizacion=False,
        )
        lineas = calculo["lineas"]
        descuentos_por_pago = calculo["descuentos_por_pago"]
        descuento_total = calculo["descuento_medio_pago"]
        total_venta = calculo["total_venta"]
        suma_pagos = calculo["suma_pagos"]

        if suma_pagos != total_venta:
            raise BusinessRuleError(
                f"La suma de pagos (${suma_pagos}) no coincide con el total (${total_venta}).",
                code="PAYMENT_AMOUNT_MISMATCH",
            )

        # 7. Insertar cabecera de venta
        cur.execute(
            """
            INSERT INTO ventas (
                turno_caja_id, usuario_id, cliente_id, tipo_precio, total_venta, estado
            )
            VALUES (%s, %s, %s, %s, %s, 'completada')
            RETURNING id, turno_caja_id, usuario_id, cliente_id,
                      tipo_precio, total_venta, estado, fecha_hora;
            """,
            (datos.turno_caja_id, usuario_id, datos.cliente_id, datos.tipo_precio, total_venta),
        )
        venta_row = cur.fetchone()
        if venta_row is None:
            raise AppError("No se pudo recuperar la venta recién registrada.")
        venta_id = venta_row["id"]

        # 8. Insertar detalle y descontar stock
        for ln in lineas:
            cur.execute(
                """
                INSERT INTO detalle_ventas (
                    venta_id, producto_id, promocion_id, cantidad,
                    precio_lista_unitario, descuento_medio_pago,
                    precio_unitario_aplicado, costo_historico, subtotal
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    venta_id,
                    ln["producto_id"],
                    ln["promocion_id"],
                    ln["cantidad"],
                    ln["precio_lista_unitario"],
                    ln["descuento_medio_pago_aplicado"],
                    ln["precio_unitario_aplicado"],
                    ln["costo_historico"],
                    ln["subtotal"],
                ),
            )
            cur.execute(
                """
                UPDATE productos
                SET stock_actual = stock_actual - %s, actualizado_en = NOW()
                WHERE id = %s;
                """,
                (ln["cantidad"], ln["producto_id"]),
            )

        # 9. Insertar pagos y actualizar cuenta corriente / saldo a favor
        for pago, desc_pago in zip(datos.pagos, descuentos_por_pago, strict=True):
            comision_pct = Decimal(configs_mp[pago.medio_pago]["comision_bancaria_pct"])
            cur.execute(
                """
                INSERT INTO pagos_venta (
                    venta_id, medio_pago, monto, descuento_aplicado,
                    comision_pct_aplicada, referencia_posnet
                )
                VALUES (%s, %s, %s, %s, %s, %s);
                """,
                (
                    venta_id,
                    pago.medio_pago,
                    pago.monto,
                    desc_pago,
                    comision_pct,
                    pago.referencia_posnet,
                ),
            )

            if pago.medio_pago in ("cuenta_corriente", "saldo_a_favor"):
                cur.execute(
                    """
                    SELECT id, saldo_actual, nivel_confianza, limite_credito, activo
                    FROM clientes
                    WHERE id = %s FOR UPDATE;
                    """,
                    (datos.cliente_id,),
                )
                cliente = cur.fetchone()
                if not cliente:
                    raise NotFoundError(
                        f"Cliente id={datos.cliente_id} no encontrado.",
                        code="CLIENT_NOT_FOUND",
                    )
                if not cliente["activo"]:
                    raise BusinessRuleError(
                        "El cliente se encuentra inactivo.",
                        code="CLIENT_INACTIVE",
                    )

                saldo_prev = Decimal(cliente["saldo_actual"])
                if pago.medio_pago == "cuenta_corriente":
                    if cliente["nivel_confianza"] != "habilitado_fiado":
                        raise BusinessRuleError(
                            "El cliente no está habilitado para cuenta corriente (fiado).",
                            code="CREDIT_NOT_ALLOWED",
                        )
                    nuevo_saldo = _q2(saldo_prev + pago.monto)
                    if nuevo_saldo > Decimal(cliente["limite_credito"]):
                        raise BusinessRuleError(
                            "La operación supera el límite de crédito asignado al cliente.",
                            code="CREDIT_LIMIT_EXCEEDED",
                        )
                    tipo_mov = "cargo_fiado"
                else:
                    if cliente["nivel_confianza"] == "bloqueado":
                        raise BusinessRuleError(
                            "El cliente está bloqueado y no puede usar saldo a favor.",
                            code="CLIENT_BLOCKED",
                        )
                    saldo_favor_disp = -saldo_prev if saldo_prev < 0 else Decimal("0.00")
                    if pago.monto > saldo_favor_disp:
                        raise BusinessRuleError(
                            f"Saldo a favor insuficiente (disponible: ${saldo_favor_disp}).",
                            code="INSUFFICIENT_STORE_CREDIT",
                        )
                    nuevo_saldo = _q2(saldo_prev + pago.monto)
                    tipo_mov = "uso_saldo_favor"

                cur.execute(
                    "UPDATE clientes SET saldo_actual = %s WHERE id = %s;",
                    (nuevo_saldo, datos.cliente_id),
                )
                cur.execute(
                    """
                    INSERT INTO movimientos_cuenta_cliente (
                        cliente_id, venta_id, turno_caja_id, usuario_id,
                        tipo_movimiento, monto, saldo_resultante, observacion
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    (
                        datos.cliente_id,
                        venta_id,
                        datos.turno_caja_id,
                        usuario_id,
                        tipo_mov,
                        pago.monto,
                        nuevo_saldo,
                        f"Venta #{venta_id}",
                    ),
                )

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            terminal_id=turno["terminal_id"],
            accion="REGISTRAR_VENTA",
            tabla_afectada="ventas",
            registro_id=venta_id,
            detalle={
                "total_venta": str(total_venta),
                "descuento_total": str(descuento_total),
                "cantidad_items": len(lineas),
                "medios": [p.medio_pago for p in datos.pagos],
            },
            ip_origen=ip_origen,
        )

        items_resp = [
            {k: v for k, v in ln.items() if k not in _INTERNAL_LINE_KEYS}
            for ln in lineas
        ]
        resultado: dict[str, Any] = {
            **venta_row,
            "descuento_total_aplicado": descuento_total,
            "items": items_resp,
        }
        if idempotency_key is not None:
            respuesta_json = VentaResponse.model_validate(resultado).model_dump_json()
            cur.execute(
                """
                UPDATE idempotency_keys
                SET venta_id = %s, response_json = %s::jsonb
                WHERE clave = %s AND usuario_id = %s AND endpoint = 'POST /ventas';
                """,
                (venta_id, respuesta_json, idempotency_key, usuario_id),
            )
        return resultado, False


def cotizar_venta(datos: VentaCotizarRequest) -> dict[str, Any]:
    """Calcula una cotización exacta de solo lectura sin bloquear filas ni modificar stock."""
    items_agrupados = _agrupar_items(datos.items)
    ids_productos = sorted(prod_id for prod_id, _ in items_agrupados)

    with get_db_cursor() as cur:
        configs_mp, permite_promos = _cargar_configs_medios_pago(cur, datos.pagos)
        cur.execute(
            """
            SELECT id, nombre, precio_minorista, precio_mayorista,
                   costo_unitario_actual, stock_actual, aplica_descuento_medio_pago, activo
            FROM productos
            WHERE id = ANY(%s)
            ORDER BY id ASC;
            """,
            (ids_productos,),
        )
        productos_db = {row["id"]: row for row in cur.fetchall()}
        promos_por_prod = (
            _cargar_promociones_por_producto(cur, ids_productos, datos.tipo_precio)
            if permite_promos
            else {}
        )

    calculo = _calcular_lineas_y_descuentos(
        items_agrupados=items_agrupados,
        tipo_precio=datos.tipo_precio,
        productos_db=productos_db,
        promos_por_prod=promos_por_prod,
        pagos=datos.pagos,
        configs_mp=configs_mp,
        permite_promos=permite_promos,
        validar_stock=False,
        modo_cotizacion=True,
    )
    lineas = calculo["lineas"]
    items_resp = [
        {
            "producto_id": ln["producto_id"],
            "nombre": ln["nombre"],
            "cantidad": ln["cantidad"],
            "precio_lista_unitario": ln["precio_lista_unitario"],
            "precio_unitario_aplicado": ln["precio_unitario_aplicado"],
            "subtotal_lista": ln["subtotal_lista"],
            "promocion_id": ln["promocion_id"],
            "promocion_nombre": ln["promocion_nombre"],
            "descuento_promocion_aplicado": ln["descuento_promocion_aplicado"],
            "descuento_medio_pago_aplicado": ln["descuento_medio_pago_aplicado"],
            "subtotal": ln["subtotal"],
            "aplica_descuento_medio_pago": ln["aplica_mp"],
            "stock_disponible": ln["stock_disponible"],
            "stock_suficiente": ln["stock_suficiente"],
        }
        for ln in lineas
    ]
    pagos_resp = [
        {
            "medio_pago": pago.medio_pago,
            "porcentaje_descuento": Decimal(configs_mp[pago.medio_pago]["porcentaje_descuento"]),
            "permite_promociones": bool(configs_mp[pago.medio_pago]["permite_promociones"]),
            "monto": _q2(pago.monto) if pago.monto is not None else None,
            "descuento_aplicado": desc_p,
        }
        for pago, desc_p in zip(datos.pagos, calculo["descuentos_por_pago"], strict=True)
    ]

    total_venta = calculo["total_venta"]
    suma_pagos = calculo["suma_pagos"]
    descuento_total = _q2(calculo["descuento_promociones"] + calculo["descuento_medio_pago"])

    return {
        "tipo_precio": datos.tipo_precio,
        "subtotal_lista": calculo["subtotal_lista"],
        "descuento_promociones": calculo["descuento_promociones"],
        "descuento_medio_pago": calculo["descuento_medio_pago"],
        "descuento_total": descuento_total,
        "total_venta": total_venta,
        "suma_pagos": suma_pagos,
        "diferencia_pagos": _q2(suma_pagos - total_venta),
        "permite_promociones": permite_promos,
        "requiere_montos_pago_mixto": calculo["requiere_montos_pago_mixto"],
        "montos_exceden_total": calculo["montos_exceden_total"],
        "tiene_stock_insuficiente": any(not ln["stock_suficiente"] for ln in lineas),
        "items": items_resp,
        "pagos": pagos_resp,
    }


def listar_ventas(
    *,
    solicitante_id: int,
    es_admin: bool,
    turno_caja_id: int | None = None,
    usuario_id: int | None = None,
    cliente_id: int | None = None,
    terminal_id: str | None = None,
    tipo_precio: str | None = None,
    estado: str | None = None,
    medio_pago: str | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """Lista ventas paginadas aplicando scope RBAC (cajero solo ve las suyas)."""
    if fecha_desde is not None and fecha_hasta is not None and fecha_desde > fecha_hasta:
        raise BusinessRuleError(
            "fecha_desde no puede ser mayor que fecha_hasta.",
            code="INVALID_DATE_RANGE",
        )

    if not es_admin:
        if usuario_id is not None and usuario_id != solicitante_id:
            raise ForbiddenError(
                "No tenés permiso para consultar ventas de otro operador.",
                code="SALE_SCOPE_FORBIDDEN",
            )
        usuario_filtro: int | None = solicitante_id
    else:
        usuario_filtro = usuario_id

    condiciones: list[sql.Composable] = []
    params: list[Any] = []

    if usuario_filtro is not None:
        condiciones.append(sql.SQL("v.usuario_id = %s"))
        params.append(usuario_filtro)
    if turno_caja_id is not None:
        condiciones.append(sql.SQL("v.turno_caja_id = %s"))
        params.append(turno_caja_id)
    if cliente_id is not None:
        condiciones.append(sql.SQL("v.cliente_id = %s"))
        params.append(cliente_id)
    if terminal_id is not None:
        condiciones.append(sql.SQL("tc.terminal_id = %s"))
        params.append(terminal_id.strip().upper())
    if tipo_precio is not None:
        condiciones.append(sql.SQL("v.tipo_precio = %s"))
        params.append(tipo_precio)
    if estado is not None:
        condiciones.append(sql.SQL("v.estado = %s"))
        params.append(estado)
    if medio_pago is not None:
        condiciones.append(
            sql.SQL(
                "EXISTS ("
                "SELECT 1 FROM pagos_venta pv_f "
                "WHERE pv_f.venta_id = v.id AND pv_f.medio_pago = %s"
                ")"
            )
        )
        params.append(medio_pago.strip().lower())
    if fecha_desde is not None:
        inicio_ar = datetime.combine(fecha_desde, time.min, tzinfo=_TZ_AR)
        condiciones.append(sql.SQL("v.fecha_hora >= %s"))
        params.append(inicio_ar)
    if fecha_hasta is not None:
        fin_ar = datetime.combine(fecha_hasta + timedelta(days=1), time.min, tzinfo=_TZ_AR)
        condiciones.append(sql.SQL("v.fecha_hora < %s"))
        params.append(fin_ar)

    where_sql = (
        sql.SQL("WHERE {}").format(sql.SQL(" AND ").join(condiciones))
        if condiciones
        else sql.SQL("")
    )

    count_query = sql.SQL(
        """
        SELECT COUNT(*) AS total
        FROM ventas v
        JOIN turnos_caja tc ON tc.id = v.turno_caja_id
        {where};
        """
    ).format(where=where_sql)

    data_query = sql.SQL(
        """
        SELECT
            v.id,
            v.turno_caja_id,
            tc.terminal_id,
            v.usuario_id,
            u.username AS usuario_username,
            v.cliente_id,
            c.nombre AS cliente_nombre,
            v.fecha_hora,
            v.tipo_precio,
            v.total_venta,
            COALESCE(pv_agg.descuento_total_aplicado, 0.00) AS descuento_total_aplicado,
            COALESCE(pv_agg.medios_pago, ARRAY[]::TEXT[]) AS medios_pago,
            (
                SELECT COUNT(*)::INT
                FROM detalle_ventas dv
                WHERE dv.venta_id = v.id
            ) AS cantidad_items,
            v.estado
        FROM ventas v
        JOIN turnos_caja tc ON tc.id = v.turno_caja_id
        JOIN usuarios u ON u.id = v.usuario_id
        LEFT JOIN clientes c ON c.id = v.cliente_id
        LEFT JOIN LATERAL (
            SELECT
                COALESCE(SUM(pv.descuento_aplicado), 0.00) AS descuento_total_aplicado,
                ARRAY_AGG(DISTINCT pv.medio_pago::TEXT ORDER BY pv.medio_pago::TEXT) AS medios_pago
            FROM pagos_venta pv
            WHERE pv.venta_id = v.id
        ) pv_agg ON TRUE
        {where}
        ORDER BY v.fecha_hora DESC, v.id DESC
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


def obtener_venta_detalle(
    venta_id: int,
    *,
    solicitante_id: int,
    es_admin: bool,
    incluir_costos: bool = False,
) -> dict[str, Any]:
    """Devuelve cabecera, ítems y pagos de una venta ocultando costos si no es vista Admin."""
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT
                v.id,
                v.turno_caja_id,
                tc.terminal_id,
                v.usuario_id,
                u.username AS usuario_username,
                v.cliente_id,
                c.nombre AS cliente_nombre,
                v.fecha_hora,
                v.tipo_precio,
                v.total_venta,
                v.estado,
                v.anulada_por,
                ua.username AS anulada_por_username,
                v.anulada_en,
                v.motivo_anulacion
            FROM ventas v
            JOIN turnos_caja tc ON tc.id = v.turno_caja_id
            JOIN usuarios u ON u.id = v.usuario_id
            LEFT JOIN clientes c ON c.id = v.cliente_id
            LEFT JOIN usuarios ua ON ua.id = v.anulada_por
            WHERE v.id = %s;
            """,
            (venta_id,),
        )
        venta = cur.fetchone()
        if not venta:
            raise NotFoundError(
                f"Venta id={venta_id} no encontrada.",
                code="SALE_NOT_FOUND",
            )
        if not es_admin and venta["usuario_id"] != solicitante_id:
            raise ForbiddenError(
                "No tenés permiso para consultar ventas de otro operador.",
                code="SALE_OWNERSHIP_REQUIRED",
            )

        col_costo = sql.SQL(", dv.costo_historico") if incluir_costos else sql.SQL("")
        items_query = sql.SQL(
            """
            SELECT
                dv.id,
                dv.producto_id,
                p.nombre AS producto_nombre,
                dv.promocion_id,
                pr.nombre AS promocion_nombre,
                dv.cantidad,
                dv.precio_lista_unitario,
                dv.descuento_medio_pago AS descuento_medio_pago_aplicado,
                dv.precio_unitario_aplicado,
                dv.subtotal{col_costo}
            FROM detalle_ventas dv
            JOIN productos p ON p.id = dv.producto_id
            LEFT JOIN promociones pr ON pr.id = dv.promocion_id
            WHERE dv.venta_id = %s
            ORDER BY dv.id ASC;
            """
        ).format(col_costo=col_costo)
        cur.execute(items_query, (venta_id,))
        items = cur.fetchall()

        col_comision = sql.SQL(", comision_pct_aplicada") if incluir_costos else sql.SQL("")
        pagos_query = sql.SQL(
            """
            SELECT id, medio_pago, monto, descuento_aplicado{col_comision}, referencia_posnet
            FROM pagos_venta
            WHERE venta_id = %s
            ORDER BY id ASC;
            """
        ).format(col_comision=col_comision)
        cur.execute(pagos_query, (venta_id,))
        pagos = cur.fetchall()

    descuento_total = sum(
        (Decimal(p["descuento_aplicado"]) for p in pagos), Decimal("0.00")
    ).quantize(Decimal("0.01"))
    return {
        **venta,
        "descuento_total_aplicado": descuento_total,
        "items": items,
        "pagos": pagos,
    }


def anular_venta(
    venta_id: int,
    motivo: str,
    *,
    usuario_id: int,
    ip_origen: str | None = None,
) -> dict[str, Any]:
    """Anula una venta, revierte stock y cuenta corriente, y audita la operación (solo Admin)."""
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, turno_caja_id, cliente_id, estado, total_venta
            FROM ventas
            WHERE id = %s
            FOR UPDATE;
            """,
            (venta_id,),
        )
        venta = cur.fetchone()
        if not venta:
            raise NotFoundError(
                f"Venta id={venta_id} no encontrada.",
                code="SALE_NOT_FOUND",
            )
        if venta["estado"] == "anulada":
            raise ConflictError(
                f"La venta id={venta_id} ya se encuentra anulada.",
                code="SALE_ALREADY_VOIDED",
            )

        cur.execute(
            """
            SELECT terminal_id, estado
            FROM turnos_caja
            WHERE id = %s
            FOR SHARE;
            """,
            (venta["turno_caja_id"],),
        )
        turno = cur.fetchone()
        turno_cerrado = bool(turno and turno["estado"] == "cerrada")
        terminal_id = turno["terminal_id"] if turno else None

        cur.execute(
            """
            SELECT producto_id, SUM(cantidad) AS cantidad_total
            FROM detalle_ventas
            WHERE venta_id = %s
            GROUP BY producto_id
            ORDER BY producto_id ASC;
            """,
            (venta_id,),
        )
        lineas = cur.fetchall()

        if lineas:
            ids = [int(linea["producto_id"]) for linea in lineas]
            cur.execute(
                "SELECT id FROM productos WHERE id = ANY(%s) ORDER BY id ASC FOR UPDATE;",
                (ids,),
            )
            for linea in lineas:
                cur.execute(
                    """
                    UPDATE productos
                    SET stock_actual = stock_actual + %s,
                        actualizado_en = NOW()
                    WHERE id = %s;
                    """,
                    (linea["cantidad_total"], linea["producto_id"]),
                )

        # Revertir impactos en cuenta corriente / saldo a favor si existieron
        cur.execute(
            """
            SELECT id, cliente_id, tipo_movimiento, monto
            FROM movimientos_cuenta_cliente
            WHERE venta_id = %s
              AND tipo_movimiento IN ('cargo_fiado', 'uso_saldo_favor')
            ORDER BY id ASC;
            """,
            (venta_id,),
        )
        movs_cuenta = cur.fetchall()
        total_revertido_cuenta = Decimal("0.00")

        if movs_cuenta:
            ids_clientes = sorted({int(m["cliente_id"]) for m in movs_cuenta})
            cur.execute(
                """
                SELECT id, saldo_actual
                FROM clientes
                WHERE id = ANY(%s)
                ORDER BY id ASC
                FOR UPDATE;
                """,
                (ids_clientes,),
            )
            saldos = {int(row["id"]): Decimal(row["saldo_actual"]) for row in cur.fetchall()}

            obs = f"Anulación Venta #{venta_id}: {motivo}"[:200]
            for mov in movs_cuenta:
                cid = int(mov["cliente_id"])
                monto = _q2(Decimal(mov["monto"]))
                nuevo_saldo = _q2(saldos[cid] - monto)
                saldos[cid] = nuevo_saldo
                total_revertido_cuenta = _q2(total_revertido_cuenta + monto)

                cur.execute(
                    "UPDATE clientes SET saldo_actual = %s WHERE id = %s;",
                    (nuevo_saldo, cid),
                )
                cur.execute(
                    """
                    INSERT INTO movimientos_cuenta_cliente (
                        cliente_id, venta_id, turno_caja_id, usuario_id,
                        tipo_movimiento, monto, saldo_resultante, observacion
                    ) VALUES (%s, %s, %s, %s, 'reversion_anulacion', %s, %s, %s);
                    """,
                    (cid, venta_id, venta["turno_caja_id"], usuario_id, monto, nuevo_saldo, obs),
                )

        cur.execute(
            """
            UPDATE ventas
            SET estado = 'anulada',
                anulada_por = %s,
                anulada_en = NOW(),
                motivo_anulacion = %s
            WHERE id = %s;
            """,
            (usuario_id, motivo, venta_id),
        )

        registrar_auditoria(
            cur,
            usuario_id=usuario_id,
            terminal_id=terminal_id,
            accion="ANULAR_VENTA",
            tabla_afectada="ventas",
            registro_id=venta_id,
            detalle={
                "estado_anterior": venta["estado"],
                "estado_nuevo": "anulada",
                "total_venta": str(venta["total_venta"]),
                "motivo": motivo,
                "items_revertidos": len(lineas),
                "cuenta_corriente_revertida": str(total_revertido_cuenta),
                "turno_estaba_cerrado": turno_cerrado,
            },
            ip_origen=ip_origen,
        )

    return {
        "id": venta_id,
        "estado": "anulada",
        "motivo": motivo,
        "stock_revertido_items": len(lineas),
        "anulada_por": usuario_id,
        "cuenta_corriente_revertida": total_revertido_cuenta,
        "turno_estaba_cerrado": turno_cerrado,
    }


def limpiar_idempotency_keys_expiradas(
    *,
    retencion_horas: int = 168,
    lote_max: int = 1000,
) -> int:
    """Elimina claves de idempotencia vencidas en lotes acotados sin bloquear ventas activas."""
    if retencion_horas < 24:
        raise ValueError("retencion_horas debe ser al menos 24 para proteger reintentos.")
    if lote_max < 1 or lote_max > 10000:
        raise ValueError("lote_max debe estar entre 1 y 10000.")

    with get_db_cursor() as cur:
        cur.execute(
            """
            WITH vencidas AS (
                SELECT ctid
                FROM idempotency_keys
                WHERE creado_en < NOW() - make_interval(hours => %s)
                ORDER BY creado_en ASC
                LIMIT %s
                FOR UPDATE SKIP LOCKED
            )
            DELETE FROM idempotency_keys ik
            USING vencidas v
            WHERE ik.ctid = v.ctid;
            """,
            (retencion_horas, lote_max),
        )
        return max(cur.rowcount, 0)
