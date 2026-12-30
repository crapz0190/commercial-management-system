from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.dependencies import get_current_user
from app.main import app
from app.schemas.caja_bi import MovimientoCajaCreate
from app.schemas.catalogo_extra import (
    CategoriaUpdate,
    DetallePromocionInput,
    MedioPagoPublicResponse,
    PromocionCreate,
)
from app.schemas.clientes import ClienteUpdate
from app.schemas.operacion import AjusteStockCreate


def _fake_user(rol: str, modo_vista: str | None = None) -> dict:
    return {
        "id": 99 if rol == "cajero" else 1,
        "nombre": "Test User",
        "username": "test_cajero" if rol == "cajero" else "test_admin",
        "email": "test@local.dev",
        "rol": rol,
        "activo": True,
        "token_version": 0,
        "modo_vista": modo_vista or rol,
    }


def test_v180_rutas_en_openapi():
    paths = app.openapi()["paths"]
    esperadas = {
        "/categorias": {"get", "post"},
        "/categorias/{categoria_id}": {"patch"},
        "/proveedores": {"get", "post"},
        "/proveedores/{proveedor_id}": {"patch"},
        "/medios-pago": {"get"},
        "/medios-pago/{medio_pago}": {"patch"},
        "/promociones": {"get", "post"},
        "/promociones/{promocion_id}": {"patch"},
        "/clientes": {"get", "post"},
        "/clientes/{cliente_id}": {"get", "patch"},
        "/clientes/{cliente_id}/movimientos": {"get"},
        "/clientes/{cliente_id}/abonos": {"post"},
        "/ajustes-stock": {"get", "post"},
        "/productos/{producto_id}/historial-precios": {"get"},
        "/auditoria": {"get"},
        "/caja/turnos": {"get"},
        "/caja/turnos/actual": {"get"},
        "/caja/movimientos": {"get", "post"},
        "/caja/movimientos/{movimiento_id}/anular": {"post"},
    }
    for ruta, metodos in esperadas.items():
        assert ruta in paths, f"Falta ruta {ruta} en OpenAPI"
        assert metodos.issubset(set(paths[ruta].keys())), f"Faltan métodos en {ruta}"


def test_v180_rutas_sin_token_devuelven_401():
    client = TestClient(app)
    casos = [
        ("GET", "/categorias"),
        ("GET", "/proveedores"),
        ("GET", "/medios-pago"),
        ("GET", "/promociones"),
        ("GET", "/clientes"),
        ("GET", "/clientes/1/movimientos"),
        ("GET", "/ajustes-stock"),
        ("GET", "/productos/1/historial-precios"),
        ("GET", "/auditoria"),
        ("GET", "/caja/turnos"),
        ("GET", "/caja/turnos/actual"),
        ("GET", "/caja/movimientos"),
        ("POST", "/clientes/1/abonos"),
        ("POST", "/caja/movimientos"),
        ("POST", "/caja/movimientos/1/anular"),
    ]
    for method, url in casos:
        resp = client.request(method, url)
        assert resp.status_code == 401, f"{method} {url} devolvió {resp.status_code}"


def test_v180_cajero_bloqueado_en_rutas_admin():
    app.dependency_overrides[get_current_user] = lambda: _fake_user("cajero")
    try:
        client = TestClient(app)
        admin_only = [
            ("POST", "/categorias", {"nombre": "Bebidas", "margen_default_pct": 30}),
            ("GET", "/proveedores", None),
            ("POST", "/proveedores", {"razon_social": "Dist Sur"}),
            ("PATCH", "/medios-pago/efectivo", {"activo": True}),
            ("POST", "/clientes", {"nombre": "Juan Perez"}),
            ("GET", "/ajustes-stock", None),
            (
                "POST",
                "/ajustes-stock",
                {"producto_id": 1, "motivo": "rotura", "cantidad_ajuste": -1},
            ),
            ("GET", "/productos/1/historial-precios", None),
            ("GET", "/auditoria", None),
            ("GET", "/caja/turnos?usuario_id=1", None),
            (
                "POST",
                "/caja/movimientos",
                {
                    "turno_caja_id": 1,
                    "tipo_movimiento": "retiro_dueno",
                    "descripcion": "Retiro caja",
                    "monto": 1000,
                },
            ),
            ("POST", "/caja/movimientos/1/anular", {"motivo": "Error de carga"}),
        ]
        for method, url, payload in admin_only:
            resp = client.request(method, url, json=payload)
            assert resp.status_code == 403, f"{method} {url} devolvió {resp.status_code}"
    finally:
        app.dependency_overrides.clear()


def test_v180_validaciones_pydantic():
    assert "comision_bancaria_pct" not in MedioPagoPublicResponse.model_fields
    assert "dias_acreditacion" not in MedioPagoPublicResponse.model_fields

    with pytest.raises(ValidationError):
        PromocionCreate(
            nombre="Promo rota",
            tipo_promo="cantidad_mismo_producto",
            precio_promocional_total=Decimal("1000.00"),
            descuento_porcentaje=Decimal("10.00"),
            medios_pago=["efectivo"],  # <-- AGREGAR
            detalles=[DetallePromocionInput(producto_id=1, cantidad_requerida=Decimal("2"))],
        )

    with pytest.raises(ValidationError):
        PromocionCreate(
            nombre="Promo duplicada",
            tipo_promo="descuento_porcentaje",
            descuento_porcentaje=Decimal("15.00"),
            medios_pago=["efectivo"],  # <-- AGREGAR
            detalles=[
                DetallePromocionInput(producto_id=1, cantidad_requerida=Decimal("1")),
                DetallePromocionInput(producto_id=1, cantidad_requerida=Decimal("2")),
            ],
        )

    with pytest.raises(ValidationError):
        AjusteStockCreate(producto_id=1, motivo="rotura", cantidad_ajuste=Decimal("1"))

    with pytest.raises(ValidationError):
        AjusteStockCreate(producto_id=1, motivo="conteo_fisico", cantidad_ajuste=Decimal("0"))

    with pytest.raises(ValidationError):
        MovimientoCajaCreate(
            turno_caja_id=1,
            tipo_movimiento="cobro_fiado",  # type: ignore[arg-type]
            descripcion="No manual",
            monto=Decimal("500.00"),
        )

    with pytest.raises(ValidationError):
        CategoriaUpdate(nombre=None)

    with pytest.raises(ValidationError):
        ClienteUpdate(limite_credito=None)


@pytest.mark.parametrize("medio_invalido", ["cuenta_corriente", "saldo_a_favor"])
def test_v180_rechaza_cuenta_corriente_y_saldo_favor_en_caja_y_abonos(
    medio_invalido: str,
) -> None:
    app.dependency_overrides[get_current_user] = lambda: _fake_user("admin")
    try:
        client = TestClient(app)
        resp_caja = client.post(
            "/caja/movimientos",
            json={
                "turno_caja_id": 1,
                "tipo_movimiento": "gasto_operativo",
                "descripcion": "Pago no valido",
                "medio_pago": medio_invalido,
                "monto": 1000,
            },
        )
        assert resp_caja.status_code == 422

        resp_abono = client.post(
            "/clientes/1/abonos",
            json={
                "turno_caja_id": 1,
                "medio_pago": medio_invalido,
                "monto": 1000,
            },
        )
        assert resp_abono.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_patch_medio_pago_contrato_slug_y_validaciones(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import catalogo_extra_service

    parametros = app.openapi()["paths"]["/medios-pago/{medio_pago}"]["patch"]["parameters"]
    param_medio = next(p for p in parametros if p["name"] == "medio_pago")
    assert param_medio["in"] == "path"
    assert param_medio["schema"]["type"] == "string"
    assert param_medio["schema"]["pattern"] == r"^[A-Za-z0-9_]{2,20}$"

    client = TestClient(app)
    assert client.patch("/medios-pago/efectivo", json={"activo": True}).status_code == 401

    capturado: dict[str, object] = {}

    def fake_actualizar(
        medio_pago: str,
        datos: object,
        *,
        usuario_id: int,
        ip_origen: str | None = None,
    ) -> dict[str, object]:
        capturado["medio_pago"] = medio_pago
        capturado["usuario_id"] = usuario_id
        return {
            "medio_pago": medio_pago.strip().lower(),
            "descripcion": "Efectivo",
            "comision_bancaria_pct": Decimal("0.00"),
            "porcentaje_descuento": Decimal("0.00"),
            "dias_acreditacion": 0,
            "permite_promociones": True,
            "activo": True,
        }

    monkeypatch.setattr(catalogo_extra_service, "actualizar_medio_pago", fake_actualizar)
    app.dependency_overrides[get_current_user] = lambda: _fake_user("admin")
    try:
        assert client.patch("/medios-pago/a", json={"activo": True}).status_code == 422
        assert client.patch("/medios-pago/efec-tivo", json={"activo": True}).status_code == 422
        assert client.patch("/medios-pago/efectivo", json={}).status_code == 422
        assert client.patch("/medios-pago/efectivo", json={"activo": None}).status_code == 422

        resp = client.patch("/medios-pago/EFECTIVO", json={"activo": True})
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    assert capturado == {"medio_pago": "EFECTIVO", "usuario_id": 1}
    body = resp.json()
    assert body["medio_pago"] == "efectivo"
    assert "comision_bancaria_pct" in body
    assert "dias_acreditacion" in body
    assert "comision_bancaria_pct" in body
    assert "dias_acreditacion" in body


def test_promociones_lista_y_medios_validaciones_pydantic() -> None:
    from app.schemas.catalogo_extra import PromocionUpdate

    promo_ok = PromocionCreate(
        nombre="Promo Cervecera",
        tipo_promo="descuento_porcentaje",
        descuento_porcentaje=Decimal("10.00"),
        medios_pago=["  Transferencia ", "efectivo"],
        detalles=[DetallePromocionInput(producto_id=1, cantidad_requerida=Decimal("1"))],
    )
    assert promo_ok.aplica_tipo_precio == "minorista"
    assert promo_ok.medios_pago == ["efectivo", "transferencia"]

    with pytest.raises(ValidationError):
        PromocionCreate(
            nombre="Sin medios",
            tipo_promo="descuento_porcentaje",
            descuento_porcentaje=Decimal("10.00"),
            medios_pago=[],
            detalles=[DetallePromocionInput(producto_id=1, cantidad_requerida=Decimal("1"))],
        )

    with pytest.raises(ValidationError):
        PromocionCreate(
            nombre="Medios duplicados",
            tipo_promo="descuento_porcentaje",
            descuento_porcentaje=Decimal("10.00"),
            medios_pago=["Efectivo", "efectivo"],
            detalles=[DetallePromocionInput(producto_id=1, cantidad_requerida=Decimal("1"))],
        )

    with pytest.raises(ValidationError):
        PromocionCreate(
            nombre="Slug invalido",
            tipo_promo="descuento_porcentaje",
            descuento_porcentaje=Decimal("10.00"),
            medios_pago=["efec-tivo"],
            detalles=[DetallePromocionInput(producto_id=1, cantidad_requerida=Decimal("1"))],
        )

    with pytest.raises(ValidationError):
        PromocionCreate(
            nombre="Lista invalida",
            tipo_promo="descuento_porcentaje",
            descuento_porcentaje=Decimal("10.00"),
            aplica_tipo_precio="vip",  # type: ignore[arg-type]
            medios_pago=["efectivo"],
            detalles=[DetallePromocionInput(producto_id=1, cantidad_requerida=Decimal("1"))],
        )

    with pytest.raises(ValidationError):
        PromocionUpdate(aplica_tipo_precio=None)

    with pytest.raises(ValidationError):
        PromocionUpdate(medios_pago=None)

    with pytest.raises(ValidationError):
        PromocionUpdate(medios_pago=[])

    post_responses = app.openapi()["paths"]["/promociones"]["post"]["responses"]
    assert "400" in post_responses

