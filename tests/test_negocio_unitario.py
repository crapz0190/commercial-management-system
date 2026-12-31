from decimal import Decimal

import pytest

from app.core.exceptions import BusinessRuleError
from app.schemas.ventas import ItemVentaInput
from app.services.pricing_service import (
    calcular_precio_venta_margen,
    redondear_multiplo,
)
from app.services.productos_service import parsear_etiqueta_balanza
from app.services.ventas_service import (
    _agrupar_items,
    _calcular_mejor_promo,
    _distribuir_descuento_en_lineas,
)


def test_balanza_prefijo_20_peso_valido() -> None:
    res = parsear_etiqueta_balanza("2000101012504")
    assert res is not None
    assert res["tipo"] == "peso"
    assert res["plu_raw"] == "00101"
    assert "101" in res["plu_candidatos"]
    assert res["valor_raw"] == 1250


def test_balanza_prefijo_21_importe_valido() -> None:
    res = parsear_etiqueta_balanza("2100205035000")
    assert res is not None
    assert res["tipo"] == "importe"
    assert res["plu_raw"] == "00205"
    assert res["valor_raw"] == 3500


@pytest.mark.parametrize(
    "codigo",
    [
        "2000101012505",  # Dígito verificador inválido
        "7790001000011",  # EAN-13 común, no balanza
        "2000101",        # Longitud incorrecta
        "200010101250A",  # Caracteres no numéricos
    ],
)
def test_balanza_codigos_invalidos_devuelven_none(codigo: str) -> None:
    assert parsear_etiqueta_balanza(codigo) is None


def test_redondeo_comercial_multiplo_50() -> None:
    assert redondear_multiplo(Decimal("2034.34"), 50) == Decimal("2050")
    assert redondear_multiplo(Decimal("2000.00"), 50) == Decimal("2000")
    assert redondear_multiplo(Decimal("2034.345"), 1) == Decimal("2034.35")


@pytest.mark.parametrize(
    ("margen", "esperado"),
    [
        (Decimal("38"), Decimal("22850")),   # Nalga
        (Decimal("28"), Decimal("19700")),   # Asado
        (Decimal("-5"), Decimal("13500")),   # Picada (margen negativo)
    ],
)
def test_margen_sobre_venta_hu06(margen: Decimal, esperado: Decimal) -> None:
    _, precio = calcular_precio_venta_margen(
        costo_neto=Decimal("12820.51"),
        margen_pct=margen,
        alicuota_iva_pct=Decimal("10.50"),
        multiplo_redondeo=50,
    )
    assert precio == esperado


@pytest.mark.parametrize("margen", [Decimal("100"), Decimal("-100")])
def test_margen_sobre_venta_fuera_de_rango(margen: Decimal) -> None:
    with pytest.raises(BusinessRuleError) as exc_info:
        calcular_precio_venta_margen(Decimal("1000"), margen, Decimal("21"), 50)
    assert exc_info.value.code == "INVALID_MARGIN"


def test_agrupar_items_suma_duplicados() -> None:
    items = [
        ItemVentaInput(producto_id=1, cantidad=Decimal("1")),
        ItemVentaInput(producto_id=2, cantidad=Decimal("1.500")),
        ItemVentaInput(producto_id=1, cantidad=Decimal("2")),
    ]
    assert _agrupar_items(items) == [
        (1, Decimal("3")),
        (2, Decimal("1.500")),
    ]


def test_calcular_mejor_promo_cantidad_y_porcentaje() -> None:
    promos = [
        {
            "promocion_id": 10,
            "tipo_promo": "cantidad_mismo_producto",
            "cantidad_requerida": Decimal("3"),
            "precio_promocional_total": Decimal("2500.00"),
            "descuento_porcentaje": None,
        },
        {
            "promocion_id": 20,
            "tipo_promo": "descuento_porcentaje",
            "cantidad_requerida": Decimal("2"),
            "precio_promocional_total": None,
            "descuento_porcentaje": Decimal("10.00"),
        },
    ]
    # 4 unidades a $1000: combo 3x$2500 + 1x$1000 = $3500 vs 10% ($3600)
    promo_id, subtotal = _calcular_mejor_promo(
        promos, Decimal("4"), Decimal("1000.00"), Decimal("4000.00")
    )
    assert promo_id == 10
    assert subtotal == Decimal("3500.00")


def test_distribuir_descuento_omite_no_elegibles_y_cierra_centavos() -> None:
    lineas = [
        {
            "aplica_mp": True,
            "promocion_id": None,
            "cantidad": Decimal("1"),
            "subtotal": Decimal("100.00"),
            "descuento_medio_pago_aplicado": Decimal("0.00"),
            "precio_unitario_aplicado": Decimal("100.00"),
        },
        {
            "aplica_mp": False,
            "promocion_id": None,
            "cantidad": Decimal("1"),
            "subtotal": Decimal("500.00"),
            "descuento_medio_pago_aplicado": Decimal("0.00"),
            "precio_unitario_aplicado": Decimal("500.00"),
        },
        {
            "aplica_mp": True,
            "promocion_id": None,
            "cantidad": Decimal("2"),
            "subtotal": Decimal("200.00"),
            "descuento_medio_pago_aplicado": Decimal("0.00"),
            "precio_unitario_aplicado": Decimal("100.00"),
        },
    ]
    _distribuir_descuento_en_lineas(lineas, Decimal("30.00"))
    assert lineas[0]["descuento_medio_pago_aplicado"] == Decimal("10.00")
    assert lineas[0]["subtotal"] == Decimal("90.00")
    assert lineas[1]["descuento_medio_pago_aplicado"] == Decimal("0.00")
    assert lineas[2]["descuento_medio_pago_aplicado"] == Decimal("20.00")
    assert lineas[2]["subtotal"] == Decimal("180.00")
    assert lineas[2]["precio_unitario_aplicado"] == Decimal("90.00")
