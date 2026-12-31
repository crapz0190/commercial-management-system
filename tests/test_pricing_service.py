from decimal import Decimal

import pytest

from app.core.exceptions import BusinessRuleError
from app.services.pricing_service import (
    calcular_markup_equivalente,
    calcular_precio_venta_margen,
    evaluar_actualizacion_precio,
    resolver_margen,
)


def test_resolver_margen_cascada_y_cero_explicito():
    assert resolver_margen(
        producto_margen_pct=None,
        marca_margen_pct=None,
        categoria_margen_pct=Decimal("30"),
    ).origen == "categoria"

    regla_marca = resolver_margen(
        producto_margen_pct=None,
        marca_margen_pct=Decimal("20"),
        categoria_margen_pct=Decimal("35"),
    )
    assert regla_marca.origen == "marca"
    assert regla_marca.margen_pct == Decimal("20.00")

    regla_cero = resolver_margen(
        producto_margen_pct=Decimal("0"),
        marca_margen_pct=Decimal("20"),
        categoria_margen_pct=Decimal("35"),
    )
    assert regla_cero.origen == "producto"
    assert regla_cero.margen_pct == Decimal("0.00")


def test_formula_hu06_y_redondeo_multiplo_50():
    teorico, final = calcular_precio_venta_margen(
        costo_neto=Decimal("875.00"),
        margen_pct=Decimal("40.00"),
        alicuota_iva_pct=Decimal("21.00"),
        multiplo_redondeo=50,
    )
    assert teorico == Decimal("1764.58")
    assert final == Decimal("1800.00")


def test_margen_negativo_y_fuera_de_rango():
    assert calcular_markup_equivalente(Decimal("-5")) == Decimal("-4.76")
    assert calcular_markup_equivalente(Decimal("40")) == Decimal("66.67")
    with pytest.raises(BusinessRuleError):
        calcular_precio_venta_margen(Decimal("100"), Decimal("100"), Decimal("21"), 50)


def test_evaluar_actualizacion_respeta_precio_fijo_y_no_baja_auto():
    fijo = evaluar_actualizacion_precio(
        costo_neto=Decimal("1000"),
        alicuota_iva_pct=Decimal("21"),
        precio_minorista_actual=Decimal("1500"),
        producto_margen_pct=None,
        categoria_margen_pct=Decimal("35"),
        auto_actualizar_precio=False,
        actualizar_en_compra=True,
        multiplo_redondeo=50,
        permitir_baja_auto=False,
    )
    assert not fijo.actualizado
    assert fijo.motivo_sin_cambio == "precio_fijo"
    assert fijo.precio_minorista_resultante == Decimal("1500.00")
    assert fijo.origen_margen == "categoria"

    baja = evaluar_actualizacion_precio(
        costo_neto=Decimal("500"),
        alicuota_iva_pct=Decimal("21"),
        precio_minorista_actual=Decimal("1800"),
        producto_margen_pct=Decimal("40"),
        categoria_margen_pct=Decimal("30"),
        auto_actualizar_precio=True,
        actualizar_en_compra=True,
        multiplo_redondeo=50,
        permitir_baja_auto=False,
    )
    assert not baja.actualizado
    assert baja.motivo_sin_cambio == "baja_bloqueada"
    assert baja.precio_minorista_resultante == Decimal("1800.00")
    assert baja.precio_calculado == Decimal("1050.00")

    costo_cero = evaluar_actualizacion_precio(
        costo_neto=Decimal("0"),
        alicuota_iva_pct=Decimal("21"),
        precio_minorista_actual=Decimal("1200"),
        producto_margen_pct=None,
        categoria_margen_pct=Decimal("30"),
        auto_actualizar_precio=True,
        actualizar_en_compra=True,
        multiplo_redondeo=50,
        permitir_baja_auto=True,
    )
    assert not costo_cero.actualizado
    assert costo_cero.motivo_sin_cambio == "costo_no_positivo"
    assert costo_cero.precio_minorista_resultante == Decimal("1200.00")
