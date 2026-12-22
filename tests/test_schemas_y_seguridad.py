from decimal import Decimal

import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.schemas.auth import CajeroCreateRequest
from app.schemas.compras import CompraCreate, ItemCompraInput
from app.schemas.productos import ProductoCreate
from app.schemas.ventas import ItemVentaInput, PagoVentaInput, VentaCreate


def test_argon2_hash_y_rechazo_texto_plano() -> None:
    hashed = hash_password("ClaveSegura2026!")
    assert hashed.startswith("$argon2")
    assert verify_password("ClaveSegura2026!", hashed) is True
    assert verify_password("OtraClave2026!", hashed) is False
    assert verify_password("hash_demo_123", "hash_demo_123") is False


def test_jwt_incluye_token_version_y_hash_token_sha256() -> None:
    token = create_access_token(
        user_id=7,
        username="caja1",
        rol="cajero",
        modo_vista="cajero",
        token_version=3,
    )
    payload = decode_access_token(token)
    assert payload["sub"] == "7"
    assert payload["username"] == "caja1"
    assert payload["rol"] == "cajero"
    assert payload["modo_vista"] == "cajero"
    assert payload["tv"] == 3
    assert len(hash_token("abc")) == 64


def test_compra_create_valida_cuadre_fiscal() -> None:
    item = ItemCompraInput(
        producto_id=1,
        cantidad=Decimal("10"),
        costo_unitario_facturado=Decimal("100.00"),
    )
    compra = CompraCreate(
        proveedor_id=1,
        tipo_comprobante="A",
        numero_comprobante="0001-00001234",
        subtotal_neto=Decimal("1000.00"),
        descuento_global=Decimal("100.00"),
        percepciones_iva_iibb=Decimal("50.00"),
        total_factura=Decimal("950.00"),
        items=[item],
    )
    assert compra.total_factura == Decimal("950.00")

    with pytest.raises(ValidationError):
        CompraCreate(
            proveedor_id=1,
            tipo_comprobante="A",
            numero_comprobante="0001-00001235",
            subtotal_neto=Decimal("1000.00"),
            total_factura=Decimal("1200.00"),
            items=[item],
        )


def test_producto_create_exige_codigo_iva_y_margen() -> None:
    with pytest.raises(ValidationError):
        ProductoCreate(
            nombre="Sin codigo",
            categoria_id=1,
            tipo_unidad="unidad",
            precio_minorista=Decimal("1000.00"),
        )

    with pytest.raises(ValidationError):
        ProductoCreate(
            codigo_barras="7790001000011",
            nombre="IVA invalido",
            categoria_id=1,
            tipo_unidad="unidad",
            alicuota_iva=Decimal("15.00"),
            precio_minorista=Decimal("1000.00"),
        )

    with pytest.raises(ValidationError):
        ProductoCreate(
            codigo_barras="7790001000011",
            nombre="Margen 100",
            categoria_id=1,
            tipo_unidad="unidad",
            margen_objetivo_pct=Decimal("100.00"),
            precio_minorista=Decimal("1000.00"),
        )


@pytest.mark.parametrize("medio", ["cuenta_corriente", "saldo_a_favor"])
def test_venta_cuenta_cliente_exige_cliente_id(medio: str) -> None:
    with pytest.raises(ValidationError):
        VentaCreate(
            turno_caja_id=1,
            items=[ItemVentaInput(producto_id=1, cantidad=Decimal("1"))],
            pagos=[PagoVentaInput(medio_pago=medio, monto=Decimal("500.00"))],
        )


def test_password_inicial_minimo_8_caracteres() -> None:
    with pytest.raises(ValidationError):
        CajeroCreateRequest(
            nombre="Operador Test",
            username="optest",
            email="optest@example.com",
            password_inicial="1234567",
        )


@pytest.mark.parametrize("env", ["staging", "production"])
@pytest.mark.parametrize("password", ["", "   "])
def test_settings_rechaza_db_password_vacio_en_entornos_no_dev(
    env: str, password: str
) -> None:
    with pytest.raises(ValidationError):
        Settings(   # type: ignore[call-arg]
            _env_file=None,
            app_env=env,  # type: ignore[arg-type]
            db_password=SecretStr(password),
            jwt_secret_key=SecretStr("a" * 32),
        )
