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
