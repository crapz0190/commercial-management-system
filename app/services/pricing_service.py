from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Literal

from app.core.exceptions import BusinessRuleError

OrigenMargen = Literal["producto", "marca", "categoria"]
MotivoSinCambio = Literal[
    "desactivado_en_compra",
    "precio_fijo",
    "costo_no_positivo",
    "baja_bloqueada",
    "sin_variacion",
]

CIEN = Decimal("100")
CENTAVO = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class ReglaMargen:
    margen_pct: Decimal
    origen: OrigenMargen


@dataclass(frozen=True, slots=True)
class ResultadoEvaluacionPrecio:
    precio_minorista_resultante: Decimal
    precio_teorico: Decimal | None
    precio_calculado: Decimal | None
    margen_aplicado_pct: Decimal
    origen_margen: OrigenMargen
    recargo_equivalente_pct: Decimal
    actualizado: bool
    motivo_sin_cambio: MotivoSinCambio | None


def q2(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, rounding=ROUND_HALF_UP)


def validar_margen_venta(margen_pct: Decimal) -> Decimal:
    if margen_pct <= -CIEN or margen_pct >= CIEN:
        raise BusinessRuleError(
            f"Margen sobre venta fuera de rango (-100, 100): {margen_pct}%.",
            code="INVALID_MARGIN",
        )
    return q2(margen_pct)


def redondear_multiplo(precio: Decimal, multiplo: int) -> Decimal:
    if multiplo <= 1:
        return q2(precio)
    factor = Decimal(multiplo)
    unidades = (precio / factor).to_integral_value(rounding=ROUND_CEILING)
    return q2(unidades * factor)


def calcular_markup_equivalente(margen_pct: Decimal) -> Decimal:
    """Convierte margen sobre venta (%) a recargo equivalente sobre costo (%)."""
    m = validar_margen_venta(margen_pct) / CIEN
    return q2((m / (Decimal("1") - m)) * CIEN)


def resolver_margen(
    *,
    producto_margen_pct: Decimal | None,
    categoria_margen_pct: Decimal,
    marca_margen_pct: Decimal | None = None,
) -> ReglaMargen:
    """Cascada: producto -> marca -> categoría (None = hereda; 0.00 = 0% explícito)."""
    if producto_margen_pct is not None:
        return ReglaMargen(
            margen_pct=validar_margen_venta(producto_margen_pct),
            origen="producto",
        )
    if marca_margen_pct is not None:
        return ReglaMargen(
            margen_pct=validar_margen_venta(marca_margen_pct),
            origen="marca",
        )
    return ReglaMargen(
        margen_pct=validar_margen_venta(categoria_margen_pct),
        origen="categoria",
    )


def calcular_precio_venta_margen(
    costo_neto: Decimal,
    margen_pct: Decimal,
    alicuota_iva_pct: Decimal,
    multiplo_redondeo: int,
) -> tuple[Decimal, Decimal]:
    """Fórmula HU-06 (v1.9.0): (costo_neto / (1 - m)) * (1 + IVA).

    Devuelve (precio_teorico_q2, precio_redondeado_q2).
    """
    if costo_neto < Decimal("0"):
        raise BusinessRuleError(
            "El costo neto no puede ser negativo.",
            code="INVALID_COST",
        )
    margen = validar_margen_venta(margen_pct) / CIEN
    iva = alicuota_iva_pct / CIEN
    precio_teorico = (costo_neto / (Decimal("1") - margen)) * (Decimal("1") + iva)
    return q2(precio_teorico), redondear_multiplo(precio_teorico, multiplo_redondeo)


def evaluar_actualizacion_precio(
    *,
    costo_neto: Decimal,
    alicuota_iva_pct: Decimal,
    precio_minorista_actual: Decimal,
    producto_margen_pct: Decimal | None,
    categoria_margen_pct: Decimal,
    marca_margen_pct: Decimal | None = None,
    auto_actualizar_precio: bool,
    actualizar_en_compra: bool,
    multiplo_redondeo: int,
    permitir_baja_auto: bool,
) -> ResultadoEvaluacionPrecio:
    """Evalúa si una compra actualiza el precio minorista aplicando herencia y resguardos."""
    regla = resolver_margen(
        producto_margen_pct=producto_margen_pct,
        marca_margen_pct=marca_margen_pct,
        categoria_margen_pct=categoria_margen_pct,
    )
    recargo_eq = calcular_markup_equivalente(regla.margen_pct)
    precio_actual_q2 = q2(precio_minorista_actual)

    if not actualizar_en_compra:
        return ResultadoEvaluacionPrecio(
            precio_minorista_resultante=precio_actual_q2,
            precio_teorico=None,
            precio_calculado=None,
            margen_aplicado_pct=regla.margen_pct,
            origen_margen=regla.origen,
            recargo_equivalente_pct=recargo_eq,
            actualizado=False,
            motivo_sin_cambio="desactivado_en_compra",
        )

    if not auto_actualizar_precio:
        return ResultadoEvaluacionPrecio(
            precio_minorista_resultante=precio_actual_q2,
            precio_teorico=None,
            precio_calculado=None,
            margen_aplicado_pct=regla.margen_pct,
            origen_margen=regla.origen,
            recargo_equivalente_pct=recargo_eq,
            actualizado=False,
            motivo_sin_cambio="precio_fijo",
        )

    if costo_neto <= Decimal("0"):
        return ResultadoEvaluacionPrecio(
            precio_minorista_resultante=precio_actual_q2,
            precio_teorico=None,
            precio_calculado=None,
            margen_aplicado_pct=regla.margen_pct,
            origen_margen=regla.origen,
            recargo_equivalente_pct=recargo_eq,
            actualizado=False,
            motivo_sin_cambio="costo_no_positivo",
        )

    precio_teorico, precio_calculado = calcular_precio_venta_margen(
        costo_neto,
        regla.margen_pct,
        alicuota_iva_pct,
        multiplo_redondeo,
    )

    if not permitir_baja_auto and precio_calculado < precio_actual_q2:
        return ResultadoEvaluacionPrecio(
            precio_minorista_resultante=precio_actual_q2,
            precio_teorico=precio_teorico,
            precio_calculado=precio_calculado,
            margen_aplicado_pct=regla.margen_pct,
            origen_margen=regla.origen,
            recargo_equivalente_pct=recargo_eq,
            actualizado=False,
            motivo_sin_cambio="baja_bloqueada",
        )

    if precio_calculado == precio_actual_q2:
        return ResultadoEvaluacionPrecio(
            precio_minorista_resultante=precio_actual_q2,
            precio_teorico=precio_teorico,
            precio_calculado=precio_calculado,
            margen_aplicado_pct=regla.margen_pct,
            origen_margen=regla.origen,
            recargo_equivalente_pct=recargo_eq,
            actualizado=False,
            motivo_sin_cambio="sin_variacion",
        )

    return ResultadoEvaluacionPrecio(
        precio_minorista_resultante=precio_calculado,
        precio_teorico=precio_teorico,
        precio_calculado=precio_calculado,
        margen_aplicado_pct=regla.margen_pct,
        origen_margen=regla.origen,
        recargo_equivalente_pct=recargo_eq,
        actualizado=True,
        motivo_sin_cambio=None,
    )
