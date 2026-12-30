from contextlib import contextmanager
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.schemas.ventas import (
    ItemVentaInput,
    PagoCotizacionInput,
    PagoVentaInput,
    VentaCotizacionResponse,
    VentaCotizarRequest,
)
from app.services import ventas_service


def _prod(
    prod_id: int,
    minorista: str,
    *,
    mayorista: str | None = None,
    stock: str = "10.000",
    aplica_mp: bool = True,
    activo: bool = True,
    nombre: str | None = None,
) -> dict[str, Any]:
    return {
        "id": prod_id,
        "nombre": nombre or f"Producto {prod_id}",
        "precio_minorista": Decimal(minorista),
        "precio_mayorista": Decimal(mayorista) if mayorista is not None else None,
        "costo_unitario_actual": Decimal("400.00"),
        "stock_actual": Decimal(stock),
        "aplica_descuento_medio_pago": aplica_mp,
        "activo": activo,
    }


def _mp(
    medio: str,
    descuento: str,
    *,
    permite_promos: bool = True,
    comision: str = "0.00",
) -> dict[str, Any]:
    return {
        "medio_pago": medio,
        "porcentaje_descuento": Decimal(descuento),
        "comision_bancaria_pct": Decimal(comision),
        "permite_promociones": permite_promos,
    }


class _FakeCursor:
    def __init__(
        self,
        *,
        productos: list[dict[str, Any]],
        configs_mp: list[dict[str, Any]] | None = None,
        promos: list[dict[str, Any]] | None = None,
    ) -> None:
        self._productos = productos
        self._configs_mp = configs_mp or []
        self._promos = promos or []
        self._rows: list[dict[str, Any]] = []
        self.queries: list[str] = []

    def execute(self, query: str, params: Any = None) -> None:
        self.queries.append(query)
        if "FROM config_medios_pago" in query:
            medios = set(params[0]) if params else set()
            self._rows = [r for r in self._configs_mp if r["medio_pago"] in medios]
        elif "FROM productos" in query:
            ids = set(params[0]) if params else set()
            self._rows = [r for r in self._productos if r["id"] in ids]
        elif "FROM promociones" in query:
            tipo_precio = params[0]
            ids = set(params[1])
            self._rows = [
                r
                for r in self._promos
                if r["producto_id"] in ids
                and r.get("aplica_tipo_precio", "ambos") in (tipo_precio, "ambos")
            ]
        else:
            raise AssertionError(f"Query inesperada en cotizar_venta: {query}")

    def fetchall(self) -> list[dict[str, Any]]:
        return list(self._rows)


def _patch_cursor(
    monkeypatch: pytest.MonkeyPatch,
    *,
    productos: list[dict[str, Any]],
    configs_mp: list[dict[str, Any]] | None = None,
    promos: list[dict[str, Any]] | None = None,
) -> _FakeCursor:
    cursor = _FakeCursor(productos=productos, configs_mp=configs_mp, promos=promos)

    @contextmanager
    def _fake_get_db_cursor():
        yield cursor

    monkeypatch.setattr(ventas_service, "get_db_cursor", _fake_get_db_cursor)
    return cursor


def test_schema_cotizar_normaliza_medio_pago_y_valida_bordes() -> None:
    req = VentaCotizarRequest(
        items=[ItemVentaInput(producto_id=1, cantidad=Decimal("1"))],
        pagos=[PagoCotizacionInput(medio_pago="  Efectivo ", monto=None)],
    )
    assert req.tipo_precio == "minorista"
    assert req.pagos[0].medio_pago == "efectivo"
    assert req.pagos[0].monto is None

    with pytest.raises(ValidationError):
        VentaCotizarRequest(items=[])

    with pytest.raises(ValidationError):
        PagoCotizacionInput(medio_pago="efectivo", monto=Decimal("0"))


def test_cotizar_tasa_unica_sin_monto_y_sin_bloqueos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cur = _patch_cursor(
        monkeypatch,
        productos=[_prod(1, "1000.00", stock="10.000")],
        configs_mp=[_mp("efectivo", "10.00")],
    )
    req = VentaCotizarRequest(
        items=[ItemVentaInput(producto_id=1, cantidad=Decimal("2"))],
        pagos=[PagoCotizacionInput(medio_pago="efectivo", monto=None)],
    )

    resp = VentaCotizacionResponse.model_validate(ventas_service.cotizar_venta(req))

    assert resp.subtotal_lista == Decimal("2000.00")
    assert resp.descuento_promociones == Decimal("0.00")
    assert resp.descuento_medio_pago == Decimal("200.00")
    assert resp.descuento_total == Decimal("200.00")
    assert resp.total_venta == Decimal("1800.00")
    assert resp.suma_pagos == Decimal("0.00")
    assert resp.diferencia_pagos == Decimal("-1800.00")
    assert resp.pagos[0].monto is None
    assert resp.pagos[0].descuento_aplicado == Decimal("200.00")
    assert resp.items[0].precio_unitario_aplicado == Decimal("900.00")
    assert all("FOR UPDATE" not in q.upper() for q in cur.queries)


def test_cotizar_agrupa_items_elige_promo_y_respeta_permite_promociones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    promo = {
        "promocion_id": 7,
        "promocion_nombre": "2x1500",
        "tipo_promo": "cantidad_mismo_producto",
        "aplica_tipo_precio": "ambos",
        "medios_pago": ["efectivo"],
        "producto_id": 10,
        "cantidad_requerida": Decimal("2"),
        "precio_promocional_total": Decimal("1500.00"),
        "descuento_porcentaje": None,
    }
    _patch_cursor(
        monkeypatch,
        productos=[_prod(10, "1000.00", stock="5.000")],
        configs_mp=[
            _mp("efectivo", "10.00", permite_promos=True),
            _mp("tarjeta", "0.00", permite_promos=False),
        ],
        promos=[promo],
    )
    items = [
        ItemVentaInput(producto_id=10, cantidad=Decimal("1")),
        ItemVentaInput(producto_id=10, cantidad=Decimal("2")),
    ]

    con_promo = VentaCotizacionResponse.model_validate(
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                items=items,
                pagos=[PagoCotizacionInput(medio_pago="efectivo")],
            )
        )
    )
    assert con_promo.subtotal_lista == Decimal("3000.00")
    assert con_promo.descuento_promociones == Decimal("500.00")
    assert con_promo.descuento_medio_pago == Decimal("0.00")
    assert con_promo.descuento_total == Decimal("500.00")
    assert con_promo.total_venta == Decimal("2500.00")
    assert con_promo.items[0].promocion_id == 7
    assert con_promo.items[0].promocion_nombre == "2x1500"
    assert con_promo.items[0].precio_unitario_aplicado == Decimal("833.33")

    sin_promo = VentaCotizacionResponse.model_validate(
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                items=items,
                pagos=[PagoCotizacionInput(medio_pago="tarjeta")],
            )
        )
    )
    assert sin_promo.permite_promociones is False
    assert sin_promo.descuento_promociones == Decimal("0.00")
    assert sin_promo.total_venta == Decimal("3000.00")
    assert sin_promo.items[0].promocion_id is None


def test_cotizar_elige_mejor_promo_porcentaje_sobre_combo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_cursor(
        monkeypatch,
        productos=[_prod(1, "1000.00")],
        configs_mp=[_mp("debito", "0.00")],
        promos=[
            {
                "promocion_id": 1,
                "promocion_nombre": "25% OFF",
                "tipo_promo": "descuento_porcentaje",
                "aplica_tipo_precio": "ambos",
                "medios_pago": ["debito"],
                "producto_id": 1,
                "cantidad_requerida": Decimal("1"),
                "precio_promocional_total": None,
                "descuento_porcentaje": Decimal("25.00"),
            },
            {
                "promocion_id": 2,
                "promocion_nombre": "2x1600",
                "tipo_promo": "cantidad_mismo_producto",
                "aplica_tipo_precio": "ambos",
                "medios_pago": ["debito"],
                "producto_id": 1,
                "cantidad_requerida": Decimal("2"),
                "precio_promocional_total": Decimal("1600.00"),
                "descuento_porcentaje": None,
            },
        ],
    )
    req = VentaCotizarRequest(
        items=[ItemVentaInput(producto_id=1, cantidad=Decimal("2"))],
        pagos=[PagoCotizacionInput(medio_pago="debito")],
    )

    resp = VentaCotizacionResponse.model_validate(ventas_service.cotizar_venta(req))
    assert resp.items[0].promocion_id == 1
    assert resp.descuento_promociones == Decimal("500.00")
    assert resp.total_venta == Decimal("1500.00")


def test_cotizar_pago_mixto_paridad_con_registrar_venta(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    p1 = _prod(1, "1000.00", aplica_mp=True)
    p2 = _prod(2, "1000.00", aplica_mp=False)
    mp_ef = _mp("efectivo", "10.00")
    mp_db = _mp("debito", "0.00")
    _patch_cursor(monkeypatch, productos=[p1, p2], configs_mp=[mp_ef, mp_db])

    req = VentaCotizarRequest(
        items=[
            ItemVentaInput(producto_id=1, cantidad=Decimal("1")),
            ItemVentaInput(producto_id=2, cantidad=Decimal("1")),
        ],
        pagos=[
            PagoCotizacionInput(medio_pago="efectivo", monto=Decimal("950.00")),
            PagoCotizacionInput(medio_pago="debito", monto=Decimal("1000.00")),
        ],
    )
    resp = VentaCotizacionResponse.model_validate(ventas_service.cotizar_venta(req))

    venta_calc = ventas_service._calcular_lineas_y_descuentos(
        items_agrupados=[(1, Decimal("1")), (2, Decimal("1"))],
        tipo_precio="minorista",
        productos_db={1: p1, 2: p2},
        promos_por_prod={},
        pagos=[
            PagoVentaInput(medio_pago="efectivo", monto=Decimal("950.00")),
            PagoVentaInput(medio_pago="debito", monto=Decimal("1000.00")),
        ],
        configs_mp={"efectivo": mp_ef, "debito": mp_db},
        permite_promos=True,
        validar_stock=True,
        modo_cotizacion=False,
    )

    assert resp.descuento_medio_pago == Decimal("50.00")
    assert resp.total_venta == Decimal("1950.00")
    assert resp.diferencia_pagos == Decimal("0.00")
    assert resp.total_venta == venta_calc["total_venta"]
    assert resp.descuento_medio_pago == venta_calc["descuento_medio_pago"]
    assert [p.descuento_aplicado for p in resp.pagos] == venta_calc["descuentos_por_pago"]
    assert resp.items[0].descuento_medio_pago_aplicado == Decimal("50.00")
    assert resp.items[1].descuento_medio_pago_aplicado == Decimal("0.00")


def test_cotizar_pago_mixto_incompleto_y_excedido(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_cursor(
        monkeypatch,
        productos=[_prod(1, "1000.00")],
        configs_mp=[_mp("efectivo", "10.00"), _mp("debito", "0.00")],
    )
    items = [ItemVentaInput(producto_id=1, cantidad=Decimal("1"))]

    incompleto = VentaCotizacionResponse.model_validate(
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                items=items,
                pagos=[
                    PagoCotizacionInput(medio_pago="efectivo", monto=Decimal("500.00")),
                    PagoCotizacionInput(medio_pago="debito", monto=None),
                ],
            )
        )
    )
    assert incompleto.requiere_montos_pago_mixto is True
    assert incompleto.montos_exceden_total is False
    assert incompleto.descuento_medio_pago == Decimal("0.00")
    assert incompleto.total_venta == Decimal("1000.00")
    assert incompleto.diferencia_pagos == Decimal("-500.00")

    excedido = VentaCotizacionResponse.model_validate(
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                items=items,
                pagos=[
                    PagoCotizacionInput(medio_pago="efectivo", monto=Decimal("10000.00")),
                    PagoCotizacionInput(medio_pago="debito", monto=Decimal("1.00")),
                ],
            )
        )
    )
    assert excedido.montos_exceden_total is True
    assert excedido.descuento_medio_pago == Decimal("0.00")
    assert excedido.total_venta == Decimal("1000.00")
    assert all(p.descuento_aplicado == Decimal("0.00") for p in excedido.pagos)


def test_cotizar_stock_insuficiente_no_bloquea_y_pagos_vacio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cur = _patch_cursor(
        monkeypatch,
        productos=[_prod(1, "500.00", stock="1.000")],
    )
    req = VentaCotizarRequest(
        items=[ItemVentaInput(producto_id=1, cantidad=Decimal("3"))],
        pagos=[],
    )

    resp = VentaCotizacionResponse.model_validate(ventas_service.cotizar_venta(req))
    assert resp.tiene_stock_insuficiente is True
    assert resp.items[0].stock_disponible == Decimal("1.000")
    assert resp.items[0].stock_suficiente is False
    assert resp.total_venta == Decimal("1500.00")
    assert resp.pagos == []
    assert all("FROM config_medios_pago" not in q for q in cur.queries)


def test_cotizar_mayorista_con_fallback_a_minorista(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_cursor(
        monkeypatch,
        productos=[
            _prod(1, "1000.00", mayorista="800.00"),
            _prod(2, "500.00", mayorista=None),
        ],
    )
    req = VentaCotizarRequest(
        tipo_precio="mayorista",
        items=[
            ItemVentaInput(producto_id=1, cantidad=Decimal("1")),
            ItemVentaInput(producto_id=2, cantidad=Decimal("1")),
        ],
    )

    resp = VentaCotizacionResponse.model_validate(ventas_service.cotizar_venta(req))
    assert resp.items[0].precio_lista_unitario == Decimal("800.00")
    assert resp.items[1].precio_lista_unitario == Decimal("500.00")
    assert resp.total_venta == Decimal("1300.00")


def test_cotizar_errores_de_negocio(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_cursor(
        monkeypatch,
        productos=[_prod(1, "1000.00", activo=False)],
        configs_mp=[_mp("efectivo", "100.00"), _mp("debito", "0.00")],
    )
    with pytest.raises(NotFoundError) as exc_prod:
        ventas_service.cotizar_venta(
            VentaCotizarRequest(items=[ItemVentaInput(producto_id=1, cantidad=Decimal("1"))])
        )
    assert exc_prod.value.code == "PRODUCT_NOT_FOUND"

    with pytest.raises(BusinessRuleError) as exc_mp:
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                items=[ItemVentaInput(producto_id=1, cantidad=Decimal("1"))],
                pagos=[PagoCotizacionInput(medio_pago="crypto_inexistente")],
            )
        )
    assert exc_mp.value.code == "INVALID_PAYMENT_METHOD"

    _patch_cursor(
        monkeypatch,
        productos=[_prod(1, "1000.00", activo=True)],
        configs_mp=[_mp("efectivo", "100.00"), _mp("debito", "0.00")],
    )
    with pytest.raises(BusinessRuleError) as exc_mix:
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                items=[ItemVentaInput(producto_id=1, cantidad=Decimal("1"))],
                pagos=[
                    PagoCotizacionInput(medio_pago="efectivo", monto=Decimal("500.00")),
                    PagoCotizacionInput(medio_pago="debito", monto=Decimal("500.00")),
                ],
            )
        )
    assert exc_mix.value.code == "INVALID_MIXED_DISCOUNT"


def test_cotizar_filtra_promos_por_tipo_precio_y_medio_pago(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_cursor(
        monkeypatch,
        productos=[_prod(1, "1000.00", mayorista="800.00")],
        configs_mp=[
            _mp("efectivo", "0.00", permite_promos=True),
            _mp("debito", "0.00", permite_promos=True),
        ],
        promos=[
            {
                "promocion_id": 1,
                "promocion_nombre": "3x Minorista Ef",
                "tipo_promo": "cantidad_mismo_producto",
                "aplica_tipo_precio": "minorista",
                "medios_pago": ["efectivo"],
                "producto_id": 1,
                "cantidad_requerida": Decimal("3"),
                "precio_promocional_total": Decimal("2400.00"),
                "descuento_porcentaje": None,
            },
            {
                "promocion_id": 2,
                "promocion_nombre": "Sin medios (fail-closed)",
                "tipo_promo": "descuento_porcentaje",
                "aplica_tipo_precio": "ambos",
                "medios_pago": [],
                "producto_id": 1,
                "cantidad_requerida": Decimal("1"),
                "precio_promocional_total": None,
                "descuento_porcentaje": Decimal("50.00"),
            },
        ],
    )
    items = [ItemVentaInput(producto_id=1, cantidad=Decimal("3"))]

    # Minorista + efectivo: aplica promo 1, ignora promo 2 (sin medios)
    min_ef = VentaCotizacionResponse.model_validate(
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                tipo_precio="minorista",
                items=items,
                pagos=[PagoCotizacionInput(medio_pago="efectivo")],
            )
        )
    )
    assert min_ef.items[0].promocion_id == 1
    assert min_ef.total_venta == Decimal("2400.00")

    # Minorista + débito: no aplica aunque débito tenga permite_promociones=True
    min_deb = VentaCotizacionResponse.model_validate(
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                tipo_precio="minorista",
                items=items,
                pagos=[PagoCotizacionInput(medio_pago="debito")],
            )
        )
    )
    assert min_deb.items[0].promocion_id is None
    assert min_deb.total_venta == Decimal("3000.00")

    # Mayorista + efectivo: excluido por aplica_tipo_precio='minorista'
    may_ef = VentaCotizacionResponse.model_validate(
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                tipo_precio="mayorista",
                items=items,
                pagos=[PagoCotizacionInput(medio_pago="efectivo")],
            )
        )
    )
    assert may_ef.items[0].promocion_id is None
    assert may_ef.total_venta == Decimal("2400.00")


def test_cotizar_pago_mixto_exige_todos_los_medios_en_la_promo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_cursor(
        monkeypatch,
        productos=[_prod(1, "1000.00")],
        configs_mp=[
            _mp("efectivo", "0.00", permite_promos=True),
            _mp("transferencia", "0.00", permite_promos=True),
            _mp("debito", "0.00", permite_promos=True),
        ],
        promos=[
            {
                "promocion_id": 5,
                "promocion_nombre": "Solo Ef/Transf",
                "tipo_promo": "descuento_porcentaje",
                "aplica_tipo_precio": "minorista",
                "medios_pago": ["efectivo", "transferencia"],
                "producto_id": 1,
                "cantidad_requerida": Decimal("1"),
                "precio_promocional_total": None,
                "descuento_porcentaje": Decimal("10.00"),
            }
        ],
    )
    items = [ItemVentaInput(producto_id=1, cantidad=Decimal("1"))]

    mix_bloqueado = VentaCotizacionResponse.model_validate(
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                items=items,
                pagos=[
                    PagoCotizacionInput(medio_pago="efectivo", monto=Decimal("500.00")),
                    PagoCotizacionInput(medio_pago="debito", monto=Decimal("500.00")),
                ],
            )
        )
    )
    assert mix_bloqueado.items[0].promocion_id is None
    assert mix_bloqueado.total_venta == Decimal("1000.00")

    mix_valido = VentaCotizacionResponse.model_validate(
        ventas_service.cotizar_venta(
            VentaCotizarRequest(
                items=items,
                pagos=[
                    PagoCotizacionInput(medio_pago="efectivo", monto=Decimal("450.00")),
                    PagoCotizacionInput(medio_pago="transferencia", monto=Decimal("450.00")),
                ],
            )
        )
    )
    assert mix_valido.items[0].promocion_id == 5
    assert mix_valido.total_venta == Decimal("900.00")
