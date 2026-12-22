from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_live_devuelve_200_y_request_id() -> None:
    resp = client.get("/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "alive"}
    assert resp.headers.get("x-request-id")


def test_request_id_valido_se_propaga_y_malicioso_se_reemplaza() -> None:
    resp_ok = client.get("/health/live", headers={"X-Request-ID": "pos-pc1_001.test"})
    assert resp_ok.headers["x-request-id"] == "pos-pc1_001.test"

    resp_bad = client.get("/health/live", headers={"X-Request-ID": "bad id / inject"})
    assert resp_bad.headers["x-request-id"] != "bad id / inject"
    assert len(resp_bad.headers["x-request-id"]) == 36


def test_rutas_criticas_en_openapi() -> None:
    paths = app.openapi()["paths"]
    esperadas = {
        "/health/live",
        "/health/ready",
        "/auth/login",
        "/productos",
        "/productos/escanear/{codigo}",
        "/ventas",
        "/compras",
        "/compras/desposte",
        "/caja/turnos/abrir",
        "/caja/turnos/{turno_id}/cerrar",
        "/bi/{slug_vista}",
    }
    assert esperadas.issubset(paths.keys())


def test_productos_sin_token_devuelve_401_rfc9457() -> None:
    resp = client.get("/productos")
    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/problem+json")
    body = resp.json()
    assert body["code"] == "AUTH_TOKEN_MISSING"
    assert body["trace_id"] == resp.headers["x-request-id"]


def test_productos_con_token_invalido_devuelve_401() -> None:
    resp = client.get("/productos", headers={"Authorization": "Bearer no-es-un-jwt"})
    assert resp.status_code == 401
    assert resp.json()["code"] == "AUTH_TOKEN_INVALID"


def test_login_invalido_devuelve_422_rfc9457_sanitizado() -> None:
    resp = client.post("/auth/login", json={"identificador": "   ", "password": "x"})
    assert resp.status_code == 422
    assert resp.headers["content-type"].startswith("application/problem+json")
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["trace_id"] == resp.headers["x-request-id"]
    assert isinstance(body["errors"], list)
    assert len(body["errors"]) >= 1


def test_venta_idempotency_key_invalida_devuelve_400() -> None:
    from app.core.dependencies import get_current_user

    app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "rol": "cajero",
        "modo_vista": "cajero",
    }
    try:
        resp = client.post(
            "/ventas",
            headers={"Idempotency-Key": "corta"},
            json={
                "turno_caja_id": 1,
                "items": [{"producto_id": 1, "cantidad": 1}],
                "pagos": [{"medio_pago": "efectivo", "monto": 100}],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 400
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["code"] == "INVALID_IDEMPOTENCY_KEY"


def test_rutas_privadas_sin_token_devuelven_401() -> None:
    rutas: list[tuple[str, str, dict[str, object] | None]] = [
        ("GET", "/auth/usuarios", None),
        ("POST", "/auth/usuarios", {}),
        ("PATCH", "/auth/usuarios/1/estado", {}),
        ("GET", "/auth/solicitudes-pendientes", None),
        ("POST", "/auth/solicitudes/1/resolver", {}),
        ("GET", "/productos", None),
        ("GET", "/productos/escanear/7790001000011", None),
        ("POST", "/productos", {}),
        ("PATCH", "/productos/1", {}),
        ("POST", "/ventas", {}),
        ("POST", "/compras", {}),
        ("POST", "/compras/desposte", {}),
        ("POST", "/caja/turnos/abrir", {}),
        ("POST", "/caja/turnos/1/cerrar", {}),
        ("GET", "/bi/resumen-financiero", None),
    ]
    for metodo, url, payload in rutas:
        resp = client.request(metodo, url, json=payload)
        assert resp.status_code == 401, f"Esperaba 401 en {metodo} {url}, obtuve {resp.status_code}"


def test_cajero_no_puede_acceder_a_rutas_admin() -> None:
    from app.core.dependencies import get_current_user

    app.dependency_overrides[get_current_user] = lambda: {
        "id": 2,
        "rol": "cajero",
        "modo_vista": "cajero",
    }
    rutas_admin: list[tuple[str, str, dict[str, object] | None]] = [
        ("GET", "/auth/usuarios", None),
        ("POST", "/auth/usuarios", {}),
        ("PATCH", "/auth/usuarios/1/estado", {}),
        ("GET", "/auth/solicitudes-pendientes", None),
        ("POST", "/auth/solicitudes/1/resolver", {}),
        ("POST", "/productos", {}),
        ("PATCH", "/productos/1", {}),
        ("POST", "/compras", {}),
        ("POST", "/compras/desposte", {}),
        ("GET", "/bi/resumen-financiero", None),
    ]
    try:
        for metodo, url, payload in rutas_admin:
            resp = client.request(metodo, url, json=payload)
            assert resp.status_code == 403, (
                f"Esperaba 403 para cajero en {metodo} {url}, obtuve {resp.status_code}"
            )
            assert resp.json()["code"] == "ADMIN_REQUIRED"
    finally:
        app.dependency_overrides.clear()


def test_admin_en_modo_vista_cajero_no_recibe_costos(monkeypatch) -> None:
    from datetime import UTC, datetime
    from decimal import Decimal

    from app.core.dependencies import get_current_user
    from app.services import productos_service

    capturado: dict[str, object] = {}

    def fake_listar(
        buscar=None, solo_activos=True, limite=50, *, incluir_costos=False
    ):
        capturado["incluir_costos"] = incluir_costos
        capturado["solo_activos"] = solo_activos
        return [
            {
                "id": 1,
                "codigo_barras": "7790001000011",
                "plu_balanza": None,
                "nombre": "Cerveza Test",
                "categoria_id": 1,
                "proveedor_id": 1,
                "tipo_unidad": "unidad",
                "alicuota_iva": Decimal("21.00"),
                "precio_minorista": Decimal("2250.00"),
                "precio_mayorista": None,
                "stock_actual": Decimal("10.000"),
                "stock_minimo": Decimal("2.000"),
                "aplica_descuento_medio_pago": True,
                "activo": True,
                "actualizado_en": datetime.now(UTC),
            }
        ]

    monkeypatch.setattr(productos_service, "listar_productos", fake_listar)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "rol": "admin",
        "modo_vista": "cajero",
    }
    try:
        resp = client.get("/productos")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    assert capturado["incluir_costos"] is False
    assert "costo_unitario_actual" not in resp.json()[0]
    assert "margen_objetivo_pct" not in resp.json()[0]
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"


def test_headers_no_store_en_auth_y_health_ready_sin_info_db() -> None:
    resp_auth = client.post("/auth/login", json={"identificador": " ", "password": "x"})
    assert resp_auth.headers.get("cache-control") == "no-store"
