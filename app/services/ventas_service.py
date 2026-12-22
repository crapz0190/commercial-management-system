import hashlib
import json
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import psycopg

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
    PagoVentaInput,
    VentaCreate,
    VentaResponse,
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
    pagos: list[PagoVentaInput],
) -> tuple[dict[str, dict[str, Any]], bool]:
    medios = sorted({p.medio_pago for p in pagos})
    cur.execute(
        """
        SELECT medio_pago, porcentaje_descuento, permite_promociones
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
        tasas_distintas = {
            Decimal(configs_mp[p.medio_pago]["porcentaje_descuento"]) for p in datos.pagos
        }
        suma_pagos = _q2(sum((p.monto for p in datos.pagos), Decimal("0.00")))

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
        promos_por_prod: dict[int, list[dict[str, Any]]] = {}
        if permite_promos:
            cur.execute(
                """
                SELECT p.id AS promocion_id, p.tipo_promo, dp.producto_id,
                       dp.cantidad_requerida, p.precio_promocional_total,
                       p.descuento_porcentaje
                FROM promociones p
                JOIN detalle_promociones dp ON dp.promocion_id = p.id
                WHERE p.activa = TRUE
                  AND p.tipo_promo IN ('cantidad_mismo_producto', 'descuento_porcentaje')
                  AND dp.producto_id = ANY(%s)
                  AND p.fecha_inicio <= NOW()
                  AND (p.fecha_fin IS NULL OR p.fecha_fin >= NOW());
                """,
                (ids_productos,),
            )
            for row in cur.fetchall():
                promos_por_prod.setdefault(row["producto_id"], []).append(row)

        # 5. Calcular líneas
        tasa_unica = next(iter(tasas_distintas)) if len(tasas_distintas) == 1 else None
        pct_pond_promo = (
            sum(
                (p.monto * Decimal(configs_mp[p.medio_pago]["porcentaje_descuento"]))
                for p in datos.pagos
            )
            / suma_pagos
            if suma_pagos > 0
            else Decimal("0.00")
        )
        pct_ref_promo = tasa_unica if tasa_unica is not None else pct_pond_promo

        lineas: list[dict[str, Any]] = []
        for prod_id, cantidad in items_agrupados:
            prod = productos_db.get(prod_id)
            if not prod or not prod["activo"]:
                raise NotFoundError(
                    f"Producto id={prod_id} no encontrado o inactivo.",
                    code="PRODUCT_NOT_FOUND",
                )

            if Decimal(prod["stock_actual"]) < cantidad:
                raise BusinessRuleError(
                    f"Stock insuficiente para '{prod['nombre']}'. "
                    f"Disponible: {prod['stock_actual']}, solicitado: {cantidad}.",
                    code="INSUFFICIENT_STOCK",
                )

            precio_lista = Decimal(
                prod["precio_mayorista"]
                if datos.tipo_precio == "mayorista" and prod["precio_mayorista"] is not None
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
            subtotal_linea = subtotal_lista
            if permite_promos:
                cand_id, cand_sub = _calcular_mejor_promo(
                    promos_por_prod.get(prod_id, []),
                    cantidad,
                    precio_lista,
                    subtotal_lista,
                )
                if cand_id is not None and cand_sub <= subtotal_con_mp_ref:
                    promo_id = cand_id
                    subtotal_linea = cand_sub
                    desc_mp_linea = Decimal("0.00")

            if tasa_unica is not None and promo_id is None:
                subtotal_linea = _q2(subtotal_lista - desc_mp_linea)

            lineas.append(
                {
                    "producto_id": prod["id"],
                    "nombre": prod["nombre"],
                    "cantidad": cantidad,
                    "precio_lista_unitario": _q2(precio_lista),
                    "precio_unitario_aplicado": _q2(subtotal_linea / cantidad),
                    "costo_historico": _q2(Decimal(prod["costo_unitario_actual"])),
                    "promocion_id": promo_id,
                    "descuento_medio_pago_aplicado": desc_mp_linea,
                    "subtotal": subtotal_linea,
                    "aplica_mp": aplica_mp,
                }
            )

        # 6. Calcular descuentos por pago (exacto en tasa única o prorrateado en mixto)
        descuentos_por_pago: list[Decimal] = []
        if tasa_unica is not None:
            descuento_total = _q2(
                sum((ln["descuento_medio_pago_aplicado"] for ln in lineas), Decimal("0.00"))
            )
            restante_desc = descuento_total
            for idx, pago in enumerate(datos.pagos):
                if idx == len(datos.pagos) - 1:
                    desc_p = restante_desc
                else:
                    desc_p = (
                        _q2(descuento_total * (pago.monto / suma_pagos))
                        if suma_pagos > 0
                        else Decimal("0.00")
                    )
                    restante_desc -= desc_p
                descuentos_por_pago.append(desc_p)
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
            for pago in datos.pagos:
                d_p = Decimal(configs_mp[pago.medio_pago]["porcentaje_descuento"]) / Decimal("100")
                d_eff = d_p * ratio_elegible
                if d_eff >= Decimal("1"):
                    raise BusinessRuleError(
                        "Descuento del 100% no soportado en pagos mixtos.",
                        code="INVALID_MIXED_DISCOUNT",
                    )
                desc_p = (
                    _q2(pago.monto * d_eff / (Decimal("1") - d_eff))
                    if d_eff > 0
                    else Decimal("0.00")
                )
                descuentos_por_pago.append(desc_p)
            descuento_total = _q2(sum(descuentos_por_pago, Decimal("0.00")))
            total_venta = _q2(total_sin_desc - descuento_total)
            _distribuir_descuento_en_lineas(lineas, descuento_total)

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
                    precio_unitario_aplicado, costo_historico, subtotal
                ) VALUES (%s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    venta_id,
                    ln["producto_id"],
                    ln["promocion_id"],
                    ln["cantidad"],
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
            cur.execute(
                """
                INSERT INTO pagos_venta (
                    venta_id, medio_pago, monto, descuento_aplicado, referencia_posnet
                )
                VALUES (%s, %s, %s, %s, %s);
                """,
                (venta_id, pago.medio_pago, pago.monto, desc_pago, pago.referencia_posnet),
            )

            if pago.medio_pago in ("cuenta_corriente", "saldo_a_favor"):
                cur.execute(
                    """
                    SELECT id, saldo_actual, nivel_confianza, limite_credito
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
            {k: v for k, v in ln.items() if k not in ("costo_historico", "aplica_mp")}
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
