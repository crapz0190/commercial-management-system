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


def test_settings_cors_default_normalizacion_y_bloqueo_wildcard() -> None:
    dev = Settings(_env_file=None, app_env="development")  # type: ignore[call-arg]
    assert dev.cors_origins == []

    normalizado = Settings(  # type: ignore[call-arg]
        _env_file=None,
        app_env="development",
        cors_origins=["  http://localhost:5173/  ", "", "   ", "https://pos.ejemplo.com///"],
    )
    assert normalizado.cors_origins == ["http://localhost:5173", "https://pos.ejemplo.com"]

    for env in ("staging", "production"):
        for origen in (["*"], [" * "], ["http://localhost:5173", "*/"]):
            with pytest.raises(ValidationError):
                Settings(  # type: ignore[call-arg]
                    _env_file=None,
                    app_env=env,  # type: ignore[arg-type]
                    db_password=SecretStr("p" * 24),
                    jwt_secret_key=SecretStr("x" * 48),
                    cors_origins=origen,
                )


def test_settings_rechaza_secretos_debiles_y_pool_invalido() -> None:
    with pytest.raises(ValidationError):
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            db_pool_min_size=5,
            db_pool_max_size=2,
        )

    for env in ("staging", "production"):
        with pytest.raises(ValidationError):
            Settings(  # type: ignore[call-arg]
                _env_file=None,
                app_env=env,  # type: ignore[arg-type]
                db_password=SecretStr("cambiar_esta_clave"),
                jwt_secret_key=SecretStr("x" * 48),
            )

        for secreto in (
            "corto",
            "dev_secret_key_cambiar_en_produccion_2026",
            "cambiar_por_clave_hexadecimal_generada_con_secrets_token_hex_32",
            "change_me_" + "a" * 32,
        ):
            with pytest.raises(ValidationError):
                Settings(  # type: ignore[call-arg]
                    _env_file=None,
                    app_env=env,  # type: ignore[arg-type]
                    db_password=SecretStr("p" * 24),
                    jwt_secret_key=SecretStr(secreto),
                )


def test_docs_deshabilitados_en_produccion_y_cors_expose_headers() -> None:
    import json
    import os
    import subprocess
    import sys

    script_prod = """
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
for ruta in ("/docs", "/redoc", "/openapi.json"):
    assert client.get(ruta).status_code == 404, ruta

resp = client.get("/health/live", headers={"Origin": "http://localhost:5173"})
assert resp.status_code == 200
assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"
expuestos = resp.headers.get("access-control-expose-headers", "").lower()
assert "x-request-id" in expuestos
assert "x-idempotent-replay" in expuestos

preflight = client.options(
    "/ventas",
    headers={
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Authorization, Content-Type, Idempotency-Key",
    },
)
assert preflight.status_code == 200
assert "x-request-id" in preflight.headers
"""
    env_prod = {
        **os.environ,
        "APP_ENV": "production",
        "DB_PASSWORD": "p" * 24,
        "JWT_SECRET_KEY": "x" * 48,
        "CORS_ORIGINS": json.dumps(["http://localhost:5173"]),
    }
    proc_prod = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script_prod],
        env=env_prod,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_prod.returncode == 0, proc_prod.stderr or proc_prod.stdout

    script_dev = """
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
for ruta in ("/docs", "/redoc", "/openapi.json"):
    assert client.get(ruta).status_code == 200, ruta
assert "access-control-allow-origin" not in client.get(
    "/health/live", headers={"Origin": "http://localhost:5173"}
).headers
"""
    env_dev = {
        **os.environ,
        "APP_ENV": "development",
        "CORS_ORIGINS": "[]",
    }
    proc_dev = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script_dev],
        env=env_dev,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_dev.returncode == 0, proc_dev.stderr or proc_dev.stdout
