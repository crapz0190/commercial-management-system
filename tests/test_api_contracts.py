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


def test_headers_no_store_en_auth_y_health_ready_sin_info_db(monkeypatch) -> None:
    from contextlib import contextmanager

    from app import main as app_main

    @contextmanager
    def fake_cursor():
        class _Cur:
            def execute(self, _sql: str) -> None:
                pass

            def fetchone(self) -> tuple[int]:
                return (1,)

        yield _Cur()

    resp_auth = client.post("/auth/login", json={"identificador": " ", "password": "x"})
    assert resp_auth.headers.get("cache-control") == "no-store"

    monkeypatch.setattr(app_main, "get_db_cursor", fake_cursor)
    resp_ready = client.get("/health/ready")
    assert resp_ready.status_code == 200
    assert resp_ready.json() == {"status": "ready"}


def test_nuevas_rutas_listado_y_detalle_en_openapi() -> None:
    paths = app.openapi()["paths"]
    esperadas = {
        "/ventas",
        "/ventas/{venta_id}",
        "/compras",
        "/compras/{compra_id}",
        "/compras/desposte",
        "/compras/desposte/{lote_id}",
    }
    assert esperadas.issubset(paths.keys())


def test_listados_sin_token_devuelven_401() -> None:
    rutas: list[str] = [
        "/ventas",
        "/ventas/1",
        "/compras",
        "/compras/1",
        "/compras/desposte",
        "/compras/desposte/1",
    ]
    for url in rutas:
        resp = client.get(url)
        assert resp.status_code == 401, f"Esperaba 401 en GET {url}, obtuve {resp.status_code}"


def test_cajero_bloqueado_en_compras_y_ventas_ajenas() -> None:
    from app.core.dependencies import get_current_user

    app.dependency_overrides[get_current_user] = lambda: {
        "id": 2,
        "rol": "cajero",
        "modo_vista": "cajero",
    }
    try:
        for url in ("/compras", "/compras/1", "/compras/desposte", "/compras/desposte/1"):
            resp = client.get(url)
            assert resp.status_code == 403, f"Esperaba 403 en GET {url}, obtuve {resp.status_code}"
            assert resp.json()["code"] == "ADMIN_REQUIRED"

        resp_ajena = client.get("/ventas?usuario_id=1")
        assert resp_ajena.status_code == 403
        assert resp_ajena.json()["code"] == "SALE_SCOPE_FORBIDDEN"

        resp_fechas = client.get("/ventas?fecha_desde=2026-12-22&fecha_hasta=2026-12-01")
        assert resp_fechas.status_code == 400
        assert resp_fechas.json()["code"] == "INVALID_DATE_RANGE"
    finally:
        app.dependency_overrides.clear()


def test_detalle_venta_oculta_costo_en_vista_cajero_y_lo_muestra_en_admin(monkeypatch) -> None:
    from datetime import UTC, datetime
    from decimal import Decimal
    from typing import Any

    from app.core.dependencies import get_current_user
    from app.services import ventas_service

    llamadas: list[bool] = []

    def fake_detalle(
        venta_id: int,
        *,
        solicitante_id: int,
        es_admin: bool,
        incluir_costos: bool = False,
    ) -> dict[str, Any]:
        llamadas.append(incluir_costos)
        item: dict[str, Any] = {
            "id": 10,
            "producto_id": 4,
            "producto_nombre": "Cerveza Rubia",
            "promocion_id": None,
            "promocion_nombre": None,
            "cantidad": Decimal("1.000"),
            "precio_lista_unitario": Decimal("2250.00"),
            "precio_unitario_aplicado": Decimal("2250.00"),
            "subtotal": Decimal("2250.00"),
        }
        if incluir_costos:
            item["costo_historico"] = Decimal("1450.00")
        return {
            "id": venta_id,
            "turno_caja_id": 1,
            "terminal_id": "PC-1",
            "usuario_id": 1,
            "usuario_username": "admin",
            "cliente_id": None,
            "cliente_nombre": None,
            "fecha_hora": datetime.now(UTC),
            "tipo_precio": "minorista",
            "total_venta": Decimal("2250.00"),
            "descuento_total_aplicado": Decimal("0.00"),
            "estado": "completada",
            "items": [item],
            "pagos": [
                {
                    "id": 1,
                    "medio_pago": "efectivo",
                    "monto": Decimal("2250.00"),
                    "descuento_aplicado": Decimal("0.00"),
                    "comision_pct_aplicada": Decimal("0.00"),
                    "referencia_posnet": None,
                }
            ],
        }

    monkeypatch.setattr(ventas_service, "obtener_venta_detalle", fake_detalle)

    app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "rol": "admin",
        "modo_vista": "cajero",
    }
    try:
        resp_cajero = client.get("/ventas/1")
    finally:
        app.dependency_overrides.clear()

    assert resp_cajero.status_code == 200
    assert "costo_historico" not in resp_cajero.json()["items"][0]

    app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "rol": "admin",
        "modo_vista": "admin",
    }
    try:
        resp_admin = client.get("/ventas/1")
    finally:
        app.dependency_overrides.clear()

    assert resp_admin.status_code == 200
    assert Decimal(str(resp_admin.json()["items"][0]["costo_historico"])) == Decimal("1450.00")
    assert llamadas == [False, True]


def test_listados_validan_paginacion_y_ids_invalidos() -> None:
    from app.core.dependencies import get_current_user

    app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "rol": "admin",
        "modo_vista": "admin",
    }
    try:
        assert client.get("/compras?limit=500").status_code == 422
        assert client.get("/ventas?offset=-1").status_code == 422
        assert client.get("/ventas/0").status_code == 422
        assert client.get("/compras/0").status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_anular_venta_y_compra_requieren_admin() -> None:
    from app.core.dependencies import get_current_user

    paths = app.openapi()["paths"]
    assert "/ventas/{venta_id}/anular" in paths
    assert "/compras/{compra_id}/anular" in paths

    assert client.post("/ventas/1/anular", json={"motivo": "Error de cobro"}).status_code == 401
    assert client.post("/compras/1/anular", json={"motivo": "Factura duplicada"}).status_code == 401

    app.dependency_overrides[get_current_user] = lambda: {
        "id": 2,
        "rol": "cajero",
        "modo_vista": "cajero",
    }
    try:
        resp_v = client.post("/ventas/1/anular", json={"motivo": "Error de cobro"})
        resp_c = client.post("/compras/1/anular", json={"motivo": "Factura duplicada"})
        assert resp_v.status_code == 403
        assert resp_v.json()["code"] == "ADMIN_REQUIRED"
        assert resp_c.status_code == 403
        assert resp_c.json()["code"] == "ADMIN_REQUIRED"
    finally:
        app.dependency_overrides.clear()


def test_auth_me_sin_token_devuelve_401_y_con_sesion_rehidrata_contrato() -> None:
    from app.core.dependencies import get_current_user

    assert "/auth/me" in app.openapi()["paths"]

    resp_401 = client.get("/auth/me")
    assert resp_401.status_code == 401
    assert resp_401.headers.get("cache-control") == "no-store"
    assert resp_401.json()["code"] == "AUTH_TOKEN_MISSING"

    app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "nombre": "Admin Demo",
        "username": "admin",
        "email": "admin@local.dev",
        "rol": "admin",
        "activo": True,
        "token_version": 2,
        "modo_vista": "cajero",
    }
    try:
        resp_200 = client.get("/auth/me")
    finally:
        app.dependency_overrides.clear()

    assert resp_200.status_code == 200
    assert resp_200.headers.get("cache-control") == "no-store"
    assert resp_200.json() == {
        "id": 1,
        "nombre": "Admin Demo",
        "username": "admin",
        "rol_real": "admin",
        "modo_vista": "cajero",
    }
    

def test_obtener_producto_por_id_contrato_y_visibilidad(monkeypatch) -> None:
    from datetime import UTC, datetime
    from decimal import Decimal
    from typing import Any

    from app.core.dependencies import get_current_user
    from app.services import productos_service

    assert "get" in app.openapi()["paths"]["/productos/{producto_id}"]

    resp_401 = client.get("/productos/1")
    assert resp_401.status_code == 401
    assert resp_401.json()["code"] == "AUTH_TOKEN_MISSING"

    llamadas: list[tuple[int, bool, bool]] = []

    def fake_obtener(
        producto_id: int,
        *,
        solo_activo: bool = False,
        incluir_costos: bool = False,
    ) -> dict[str, Any]:
        llamadas.append((producto_id, solo_activo, incluir_costos))
        producto: dict[str, Any] = {
            "id": producto_id,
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
        if incluir_costos:
            producto["costo_unitario_actual"] = Decimal("1450.00")
            producto["margen_objetivo_pct"] = Decimal("35.00")
            producto["auto_actualizar_precio"] = True
            producto["categoria_margen_default_pct"] = Decimal("30.00")
            producto["margen_efectivo_pct"] = Decimal("35.00")
            producto["origen_margen"] = "producto"
            producto["recargo_equivalente_pct"] = Decimal("53.85")
        return producto

    monkeypatch.setattr(productos_service, "obtener_producto", fake_obtener)

    casos = [
        ("cajero", "cajero", True, False),
        ("admin", "cajero", False, False),
        ("admin", "admin", False, True),
    ]
    for rol, modo_vista, solo_activo_esp, incluir_costos_esp in casos:
        app.dependency_overrides[get_current_user] = lambda r=rol, m=modo_vista: {
            "id": 1 if r == "admin" else 2,
            "rol": r,
            "modo_vista": m,
        }
        try:
            assert client.get("/productos/0").status_code == 422
            resp = client.get("/productos/1")
        finally:
            app.dependency_overrides.clear()

        assert resp.status_code == 200
        body = resp.json()
        if incluir_costos_esp:
            assert Decimal(str(body["costo_unitario_actual"])) == Decimal("1450.00")
            assert Decimal(str(body["margen_objetivo_pct"])) == Decimal("35.00")
        else:
            assert "costo_unitario_actual" not in body
            assert "margen_objetivo_pct" not in body

        assert llamadas[-1] == (1, solo_activo_esp, incluir_costos_esp)


def test_errores_rfc9457_404_405_503_y_500_con_trace_id(monkeypatch) -> None:
    from fastapi.testclient import TestClient
    from psycopg import OperationalError

    from app.core import exception_handlers
    from app.core.dependencies import get_current_user
    from app.services import productos_service

    # 404 en ruta inexistente
    resp_404 = client.get("/ruta-inexistente-rfc9457", headers={"X-Request-ID": "req-404"})
    assert resp_404.status_code == 404
    assert resp_404.headers["content-type"].startswith("application/problem+json")
    assert resp_404.headers["x-request-id"] == "req-404"
    body_404 = resp_404.json()
    assert body_404["code"] == "HTTP_404"
    assert body_404["trace_id"] == "req-404"

    # 405 en método no permitido
    resp_405 = client.delete("/health/live", headers={"X-Request-ID": "req-405"})
    assert resp_405.status_code == 405
    assert resp_405.headers["content-type"].startswith("application/problem+json")
    assert resp_405.headers["x-request-id"] == "req-405"
    body_405 = resp_405.json()
    assert body_405["code"] == "HTTP_405"
    assert body_405["trace_id"] == "req-405"

    # 503 por OperationalError y 500 no controlado (sin ejecutar lifespan)
    def fake_db_down(*args: object, **kwargs: object) -> dict[str, object]:
        raise OperationalError("host=db-interna password=secreto")

    def fake_boom(*args: object, **kwargs: object) -> dict[str, object]:
        raise RuntimeError("detalle-interno-secreto")

    logged_trace_ids: list[str] = []

    def spy_exception(*args: object, **kwargs: object) -> None:
        logged_trace_ids.append(exception_handlers.request_id_ctx.get())

    monkeypatch.setattr(exception_handlers.logger, "exception", spy_exception)
    safe_client = TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 1,
        "rol": "admin",
        "modo_vista": "admin",
    }
    try:
        monkeypatch.setattr(productos_service, "obtener_producto", fake_db_down)
        resp_503 = safe_client.get("/productos/1", headers={"X-Request-ID": "req-503"})

        monkeypatch.setattr(productos_service, "obtener_producto", fake_boom)
        resp_500 = safe_client.get("/productos/1", headers={"X-Request-ID": "req-500"})
    finally:
        app.dependency_overrides.clear()

    assert resp_503.status_code == 503
    assert resp_503.headers["content-type"].startswith("application/problem+json")
    assert resp_503.headers["x-request-id"] == "req-503"
    body_503 = resp_503.json()
    assert body_503["code"] == "DATABASE_UNAVAILABLE"
    assert body_503["trace_id"] == "req-503"
    assert "db-interna" not in body_503["detail"]

    assert resp_500.status_code == 500
    assert resp_500.headers["content-type"].startswith("application/problem+json")
    assert resp_500.headers["x-request-id"] == "req-500"
    body_500 = resp_500.json()
    assert body_500["code"] == "INTERNAL_ERROR"
    assert body_500["trace_id"] == "req-500"
    assert "detalle-interno-secreto" not in body_500["detail"]
    assert logged_trace_ids == ["req-503", "req-500"]
    assert exception_handlers.request_id_ctx.get() == "-"


def test_venta_idempotency_key_bordes_replay_409_y_limpieza(monkeypatch) -> None:
    from contextlib import contextmanager
    from datetime import UTC, datetime
    from decimal import Decimal
    from typing import Any

    import pytest

    from app.core.dependencies import get_current_user
    from app.core.exceptions import ConflictError
    from app.schemas.ventas import VentaCreate
    from app.services import ventas_service

    payload = {
        "turno_caja_id": 1,
        "tipo_precio": "minorista",
        "items": [{"producto_id": 1, "cantidad": "1.000"}],
        "pagos": [{"medio_pago": "efectivo", "monto": "100.00"}],
    }
    venta_ok: dict[str, Any] = {
        "id": 42,
        "turno_caja_id": 1,
        "usuario_id": 2,
        "cliente_id": None,
        "tipo_precio": "minorista",
        "total_venta": Decimal("100.00"),
        "descuento_total_aplicado": Decimal("0.00"),
        "estado": "completada",
        "fecha_hora": datetime.now(UTC),
        "items": [
            {
                "producto_id": 1,
                "nombre": "Producto Test",
                "cantidad": Decimal("1.000"),
                "precio_lista_unitario": Decimal("100.00"),
                "precio_unitario_aplicado": Decimal("100.00"),
                "promocion_id": None,
                "descuento_medio_pago_aplicado": Decimal("0.00"),
                "subtotal": Decimal("100.00"),
            }
        ],
    }

    # 1. Contrato OpenAPI para Idempotency-Key y X-Idempotent-Replay
    op = app.openapi()["paths"]["/ventas"]["post"]
    params = op["parameters"]
    assert any(p["name"] == "Idempotency-Key" and p["in"] == "header" for p in params)
    assert "X-Idempotent-Replay" in op["responses"]["201"]["headers"]

    # 2. Validaciones de longitud/formato y emisión de X-Idempotent-Replay
    replay_flag = {"valor": False}

    def fake_registrar(*args: object, **kwargs: object) -> tuple[dict[str, Any], bool]:
        return venta_ok, replay_flag["valor"]

    monkeypatch.setattr(ventas_service, "registrar_venta", fake_registrar)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 2,
        "rol": "cajero",
        "modo_vista": "cajero",
    }
    try:
        for clave_mala in ("   ", "a" * 7, "a" * 129, "clave mala"):
            resp_bad = client.post(
                "/ventas",
                json=payload,
                headers={"Idempotency-Key": clave_mala},
            )
            assert resp_bad.status_code == 400
            assert resp_bad.json()["code"] == "INVALID_IDEMPOTENCY_KEY"

        for clave_ok in ("a" * 8, "b" * 128):
            replay_flag["valor"] = False
            resp_new = client.post(
                "/ventas",
                json=payload,
                headers={"Idempotency-Key": clave_ok},
            )
            assert resp_new.status_code == 201
            assert "x-idempotent-replay" not in resp_new.headers

        replay_flag["valor"] = True
        resp_rep = client.post(
            "/ventas",
            json=payload,
            headers={"Idempotency-Key": "venta-replay-0001"},
        )
        assert resp_rep.status_code == 201
        assert resp_rep.headers["x-idempotent-replay"] == "true"
    finally:
        app.dependency_overrides.clear()

    # 3. Ramas reales de registrar_venta: 409 mismatch, 409 in progress y replay
    monkeypatch.undo()
    datos = VentaCreate.model_validate(payload)
    req_hash = ventas_service._hash_payload_venta(datos)
    venta_json = {
        **venta_ok,
        "total_venta": "100.00",
        "descuento_total_aplicado": "0.00",
        "fecha_hora": venta_ok["fecha_hora"].isoformat(),
        "items": [
            {
                **venta_ok["items"][0],
                "cantidad": "1.000",
                "precio_lista_unitario": "100.00",
                "precio_unitario_aplicado": "100.00",
                "descuento_medio_pago_aplicado": "0.00",
                "subtotal": "100.00",
            }
        ],
    }

    def _mock_cursor(filas: list[dict[str, Any] | None], rowcount: int = 0) -> Any:
        class _FakeCursor:
            def __init__(self) -> None:
                self._i = 0
                self.rowcount = rowcount

            def execute(self, query: Any, params: Any = None) -> None:
                pass

            def fetchone(self) -> dict[str, Any] | None:
                val = filas[self._i]
                self._i += 1
                return val

        @contextmanager
        def _ctx():
            yield _FakeCursor()

        return _ctx

    monkeypatch.setattr(
        ventas_service,
        "get_db_cursor",
        _mock_cursor([None, {"request_hash": "0" * 64, "response_json": venta_json}]),
    )
    with pytest.raises(ConflictError) as exc_mismatch:
        ventas_service.registrar_venta(datos, usuario_id=2, idempotency_key="clave-test-0001")
    assert exc_mismatch.value.code == "IDEMPOTENCY_KEY_PAYLOAD_MISMATCH"

    monkeypatch.setattr(
        ventas_service,
        "get_db_cursor",
        _mock_cursor([None, {"request_hash": req_hash, "response_json": None}]),
    )
    with pytest.raises(ConflictError) as exc_prog:
        ventas_service.registrar_venta(datos, usuario_id=2, idempotency_key="clave-test-0001")
    assert exc_prog.value.code == "IDEMPOTENCY_KEY_IN_PROGRESS"

    monkeypatch.setattr(
        ventas_service,
        "get_db_cursor",
        _mock_cursor([None, {"request_hash": req_hash, "response_json": venta_json}]),
    )
    res_rep, es_replay = ventas_service.registrar_venta(
        datos, usuario_id=2, idempotency_key="clave-test-0001"
    )
    assert es_replay is True
    assert res_rep["id"] == 42

    # 4. Validaciones y retorno de limpieza de claves expiradas
    with pytest.raises(ValueError):
        ventas_service.limpiar_idempotency_keys_expiradas(retencion_horas=12)
    with pytest.raises(ValueError):
        ventas_service.limpiar_idempotency_keys_expiradas(lote_max=0)

    monkeypatch.setattr(ventas_service, "get_db_cursor", _mock_cursor([], rowcount=5))
    assert ventas_service.limpiar_idempotency_keys_expiradas(retencion_horas=48, lote_max=200) == 5


def test_filtrado_por_rol_y_modo_vista_cajero_completo(monkeypatch) -> None:
    from contextlib import contextmanager
    from datetime import UTC, datetime
    from decimal import Decimal
    from typing import Any

    from app.core.dependencies import get_current_user
    from app.services import caja_bi_service, catalogo_extra_service, clientes_service

    def fake_listar_categorias(*, incluir_margenes: bool = False) -> list[dict[str, Any]]:
        fila: dict[str, Any] = {"id": 1, "nombre": "Almacén"}
        if incluir_margenes:
            fila["margen_default_pct"] = Decimal("30.00")
        return [fila]

    def fake_listar_medios_pago(
        *,
        solo_activos: bool = True,
        incluir_comisiones: bool = False,
    ) -> list[dict[str, Any]]:
        fila: dict[str, Any] = {
            "medio_pago": "debito",
            "descripcion": "Tarjeta de débito",
            "porcentaje_descuento": Decimal("0.00"),
            "permite_promociones": True,
            "activo": True,
        }
        if incluir_comisiones:
            fila["comision_bancaria_pct"] = Decimal("1.50")
            fila["dias_acreditacion"] = 2
        return [fila]

    def fake_listar_movimientos_caja(
        *args: object,
        incluir_comisiones: bool = False,
        **kwargs: object,
    ) -> dict[str, Any]:
        item: dict[str, Any] = {
            "id": 10,
            "turno_caja_id": 1,
            "terminal_id": "PC-1",
            "usuario_id": 2,
            "usuario_username": "cajero1",
            "tipo_movimiento": "gasto_operativo",
            "categoria_gasto": "limpieza",
            "descripcion": "Lavandina",
            "medio_pago": "efectivo",
            "monto": Decimal("500.00"),
            "estado": "activa",
            "movimiento_cuenta_id": None,
            "anulada_por": None,
            "anulada_en": None,
            "motivo_anulacion": None,
            "fecha_hora": datetime.now(UTC),
        }
        if incluir_comisiones:
            item["comision_pct_aplicada"] = Decimal("0.00")
        return {"items": [item], "total": 1, "limit": 20, "offset": 0, "has_more": False}

    def fake_registrar_movimiento_caja(
        *args: object,
        incluir_comisiones: bool = False,
        **kwargs: object,
    ) -> dict[str, Any]:
        mov: dict[str, Any] = {
            "id": 11,
            "turno_caja_id": 1,
            "terminal_id": "PC-1",
            "usuario_id": 2,
            "usuario_username": "cajero1",
            "tipo_movimiento": "gasto_operativo",
            "categoria_gasto": None,
            "descripcion": "Hielo",
            "medio_pago": "efectivo",
            "monto": Decimal("500.00"),
            "estado": "activa",
            "movimiento_cuenta_id": None,
            "anulada_por": None,
            "anulada_en": None,
            "motivo_anulacion": None,
            "fecha_hora": datetime.now(UTC),
        }
        if incluir_comisiones:
            mov["comision_pct_aplicada"] = Decimal("0.00")
        return mov

    def fake_registrar_abono(
        *args: object,
        incluir_comisiones: bool = False,
        **kwargs: object,
    ) -> dict[str, Any]:
        resp: dict[str, Any] = {
            "movimiento_cuenta_id": 5,
            "movimiento_caja_id": 12,
            "cliente_id": 1,
            "turno_caja_id": 1,
            "medio_pago": "debito",
            "monto": Decimal("1000.00"),
            "saldo_anterior": Decimal("2500.00"),
            "saldo_resultante": Decimal("1500.00"),
            "fecha_hora": datetime.now(UTC),
        }
        if incluir_comisiones:
            resp["comision_pct_aplicada"] = Decimal("1.50")
        return resp

    monkeypatch.setattr(catalogo_extra_service, "listar_categorias", fake_listar_categorias)
    monkeypatch.setattr(catalogo_extra_service, "listar_medios_pago", fake_listar_medios_pago)
    monkeypatch.setattr(caja_bi_service, "listar_movimientos_caja", fake_listar_movimientos_caja)
    monkeypatch.setattr(
        caja_bi_service, "registrar_movimiento_caja", fake_registrar_movimiento_caja
    )
    monkeypatch.setattr(clientes_service, "registrar_abono_cliente", fake_registrar_abono)

    casos: list[tuple[dict[str, Any], bool]] = [
        ({"id": 2, "rol": "cajero", "modo_vista": "cajero"}, False),
        ({"id": 1, "rol": "admin", "modo_vista": "cajero"}, False),
        ({"id": 1, "rol": "admin", "modo_vista": "admin"}, True),
    ]
    try:
        for usuario, espera_admin in casos:
            app.dependency_overrides[get_current_user] = lambda u=usuario: u

            cats = client.get("/categorias").json()
            assert ("margen_default_pct" in cats[0]) is espera_admin

            mps = client.get("/medios-pago").json()
            assert ("comision_bancaria_pct" in mps[0]) is espera_admin
            assert ("dias_acreditacion" in mps[0]) is espera_admin

            movs = client.get("/caja/movimientos").json()["items"]
            assert ("comision_pct_aplicada" in movs[0]) is espera_admin

            mov_creado = client.post(
                "/caja/movimientos",
                json={
                    "turno_caja_id": 1,
                    "tipo_movimiento": "gasto_operativo",
                    "descripcion": "Hielo",
                    "medio_pago": "efectivo",
                    "monto": "500.00",
                },
            ).json()
            assert ("comision_pct_aplicada" in mov_creado) is espera_admin

            abono = client.post(
                "/clientes/1/abonos",
                json={"turno_caja_id": 1, "medio_pago": "debito", "monto": "1000.00"},
            ).json()
            assert ("comision_pct_aplicada" in abono) is espera_admin

        rutas_admin: list[tuple[str, str, dict[str, Any] | None]] = [
            ("GET", "/compras", None),
            ("GET", "/bi/resumen-financiero", None),
            ("GET", "/productos/1/historial-precios", None),
            ("GET", "/auditoria", None),
            ("PATCH", "/medios-pago/efectivo", {"porcentaje_descuento": "5.00"}),
        ]
        app.dependency_overrides[get_current_user] = lambda: {
            "id": 1,
            "rol": "admin",
            "modo_vista": "cajero",
        }
        for metodo, ruta, body in rutas_admin:
            resp = client.request(metodo, ruta, json=body)
            assert resp.status_code == 403
            assert resp.headers["content-type"].startswith("application/problem+json")
            assert resp.json()["code"] == "ADMIN_VIEW_REQUIRED"

        app.dependency_overrides[get_current_user] = lambda: {
            "id": 2,
            "rol": "cajero",
            "modo_vista": "cajero",
        }
        resp_caj = client.get("/compras")
        assert resp_caj.status_code == 403
        assert resp_caj.json()["code"] == "ADMIN_REQUIRED"
    finally:
        app.dependency_overrides.clear()

    # Verificar que listar_categorias omite margen_default_pct del SQL en vista pública
    queries_vistas: list[str] = []

    class _SpyCursor:
        def execute(self, query: Any, params: Any = None) -> None:
            queries_vistas.append(repr(query))

        def fetchall(self) -> list[dict[str, Any]]:
            return []

    @contextmanager
    def _spy_ctx():
        yield _SpyCursor()

    monkeypatch.undo()
    monkeypatch.setattr(catalogo_extra_service, "get_db_cursor", _spy_ctx)
    catalogo_extra_service.listar_categorias(incluir_margenes=False)
    catalogo_extra_service.listar_categorias(incluir_margenes=True)
    assert "margen_default_pct" not in queries_vistas[0]
    assert "margen_default_pct" in queries_vistas[1]


def test_cotizar_venta_contrato_http_auth_y_validacion(monkeypatch) -> None:
    from decimal import Decimal

    from app.core.dependencies import get_current_user
    from app.services import ventas_service

    assert "post" in app.openapi()["paths"]["/ventas/cotizar"]

    resp_401 = client.post(
        "/ventas/cotizar",
        json={"items": [{"producto_id": 1, "cantidad": "1"}]},
    )
    assert resp_401.status_code == 401
    assert resp_401.json()["code"] == "AUTH_TOKEN_MISSING"

    def fake_cotizar(datos: object) -> dict[str, object]:
        return {
            "tipo_precio": "minorista",
            "subtotal_lista": Decimal("1000.00"),
            "descuento_promociones": Decimal("0.00"),
            "descuento_medio_pago": Decimal("100.00"),
            "descuento_total": Decimal("100.00"),
            "total_venta": Decimal("900.00"),
            "suma_pagos": Decimal("0.00"),
            "diferencia_pagos": Decimal("-900.00"),
            "permite_promociones": True,
            "requiere_montos_pago_mixto": False,
            "montos_exceden_total": False,
            "tiene_stock_insuficiente": False,
            "items": [],
            "pagos": [],
        }

    monkeypatch.setattr(ventas_service, "cotizar_venta", fake_cotizar)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": 2,
        "rol": "cajero",
        "modo_vista": "cajero",
    }
    try:
        resp_422 = client.post("/ventas/cotizar", json={"items": []})
        assert resp_422.status_code == 422
        assert resp_422.headers["content-type"].startswith("application/problem+json")
        assert resp_422.json()["code"] == "VALIDATION_ERROR"

        resp_200 = client.post(
            "/ventas/cotizar",
            json={
                "items": [{"producto_id": 1, "cantidad": "1"}],
                "pagos": [{"medio_pago": "efectivo"}],
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert resp_200.status_code == 200
    body = resp_200.json()
    assert Decimal(str(body["total_venta"])) == Decimal("900.00")
    assert body["permite_promociones"] is True


