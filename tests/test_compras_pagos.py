from contextlib import contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.dependencies import get_current_user
from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.main import app
from app.schemas.compras import (
    CompraCreate,
    CompraResponse,
    ItemCompraInput,
    PagoCompraAnularRequest,
    PagoCompraAnularResponse,
    PagoCompraCreate,
    PagoCompraRegistrarResponse,
)
from app.services import compras_service

client = TestClient(app)


def _fake_user(rol: str, modo_vista: str | None = None) -> dict[str, Any]:
    return {
        "id": 2 if rol == "cajero" else 1,
        "nombre": "Test User",
        "username": "cajero_test" if rol == "cajero" else "admin_test",
        "email": "test@local.dev",
        "rol": rol,
        "activo": True,
        "token_version": 0,
        "modo_vista": modo_vista or rol,
    }


def _compra_payload(
    *,
    total: str = "1000.00",
    fecha_compra: date = date(2026, 12, 20),
    fecha_vencimiento: date | None = date(2026, 12, 30),
    pago_inicial: PagoCompraCreate | None = None,
) -> CompraCreate:
    return CompraCreate(
        proveedor_id=1,
        tipo_comprobante="A",
        numero_comprobante="0001-00009999",
        fecha_compra=fecha_compra,
        fecha_vencimiento=fecha_vencimiento,
        subtotal_neto=Decimal(total),
        total_factura=Decimal(total),
        actualizar_precios_venta=False,
        pago_inicial=pago_inicial,
        items=[
            ItemCompraInput(
                producto_id=1,
                cantidad=Decimal("10.000"),
                costo_unitario_facturado=Decimal(total) / Decimal("10"),
            )
        ],
    )


class _FakeComprasDB:
    """Estado en memoria para probar flujos transaccionales de compras y pagos."""

    def __init__(self) -> None:
        self.compras: dict[int, dict[str, Any]] = {}
        self.pagos: dict[int, dict[str, Any]] = {}
        self.productos: dict[int, dict[str, Any]] = {
            1: {
                "id": 1,
                "nombre": "Yerba Test 1kg",
                "costo_unitario_actual": Decimal("100.00"),
                "margen_objetivo_pct": Decimal("30.00"),
                "categoria_margen_default_pct": Decimal("30.00"),
                "auto_actualizar_precio": True,
                "alicuota_iva": Decimal("21.00"),
                "precio_minorista": Decimal("200.00"),
                "precio_mayorista": None,
            }
        }
        self.auditorias: list[dict[str, Any]] = []
        self.queries: list[str] = []
        self._next_compra_id = 1
        self._next_pago_id = 1

    def cursor(self) -> "_FakeComprasCursor":
        return _FakeComprasCursor(self)


class _FakeComprasCursor:
    def __init__(self, db: _FakeComprasDB) -> None:
        self._db = db
        self._row: dict[str, Any] | None = None
        self._rows: list[dict[str, Any]] = []

    def execute(self, query: Any, params: Any = None) -> None:
        q = " ".join(str(query).split())
        self._db.queries.append(q)
        self._row = None
        self._rows = []

        if q.startswith("SELECT p.id, p.nombre, p.costo_unitario_actual"):
            ids = set(params[0])
            self._rows = [
                dict(self._db.productos[pid])
                for pid in sorted(ids)
                if pid in self._db.productos
            ]
        elif q.startswith("INSERT INTO compras "):
            cid = self._db._next_compra_id
            self._db._next_compra_id += 1
            row = {
                "id": cid,
                "proveedor_id": params[0],
                "usuario_id": params[1],
                "tipo_comprobante": params[2],
                "numero_comprobante": params[3],
                "fecha_compra": params[4],
                "fecha_vencimiento": params[5],
                "total_factura": params[10],
                "estado": "activa",
                "creado_en": datetime.now(UTC),
            }
            self._db.compras[cid] = row
            self._row = dict(row)
        elif q.startswith(
            ("INSERT INTO detalle_compras ", "UPDATE productos ", "INSERT INTO historial_precios ")
        ):
            pass
        elif q.startswith("INSERT INTO pagos_compra "):
            pid = self._db._next_pago_id
            self._db._next_pago_id += 1
            row = {
                "id": pid,
                "compra_id": params[0],
                "usuario_id": params[1],
                "fecha_pago": params[2],
                "medio_pago": params[3],
                "monto": params[4],
                "referencia": params[5],
                "observacion": params[6],
                "estado": "activo",
                "anulado_por": None,
                "anulado_en": None,
                "motivo_anulacion": None,
                "creado_en": datetime.now(UTC),
            }
            self._db.pagos[pid] = row
            self._row = dict(row)
        elif q.startswith("SELECT id, estado, total_factura FROM compras WHERE id = %s"):
            compra = self._db.compras.get(params[0])
            self._row = dict(compra) if compra is not None else None
        elif "COALESCE(SUM(monto), 0.00)" in q:
            cid = params[0]
            total = sum(
                (
                    p["monto"]
                    for p in self._db.pagos.values()
                    if p["compra_id"] == cid and p["estado"] == "activo"
                ),
                Decimal("0.00"),
            )
            self._row = {"monto_pagado": total}
        elif q.startswith("SELECT username FROM usuarios WHERE id = %s"):
            self._row = {"username": "admin_test"}
        elif q.startswith(
            "SELECT id, compra_id, monto, medio_pago, estado FROM pagos_compra"
        ):
            pid, cid = params[0], params[1]
            pago = self._db.pagos.get(pid)
            self._row = dict(pago) if pago is not None and pago["compra_id"] == cid else None
        elif q.startswith("UPDATE pagos_compra "):
            usuario_id, motivo, pid = params[0], params[1], params[2]
            pago = self._db.pagos[pid]
            pago["estado"] = "anulado"
            pago["anulado_por"] = usuario_id
            pago["anulado_en"] = datetime.now(UTC)
            pago["motivo_anulacion"] = motivo
        elif q.startswith("SELECT id FROM lotes_desposte WHERE compra_id = %s"):
            self._row = None
        elif q.startswith(
            "SELECT id FROM pagos_compra WHERE compra_id = %s AND estado = 'activo'"
        ):
            cid = params[0]
            activo = next(
                (
                    p
                    for p in self._db.pagos.values()
                    if p["compra_id"] == cid and p["estado"] == "activo"
                ),
                None,
            )
            self._row = {"id": activo["id"]} if activo is not None else None
        elif q.startswith("SELECT producto_id, SUM(cantidad) AS cantidad_total"):
            self._rows = []
        elif q.startswith("UPDATE compras "):
            usuario_id, motivo, cid = params[0], params[1], params[2]
            self._db.compras[cid]["estado"] = "anulada"
            self._db.compras[cid]["anulada_por"] = usuario_id
            self._db.compras[cid]["motivo_anulacion"] = motivo
        else:
            raise AssertionError(f"Query inesperada en _FakeComprasCursor: {q}")

    def fetchone(self) -> dict[str, Any] | None:
        return self._row

    def fetchall(self) -> list[dict[str, Any]]:
        return list(self._rows)


def _patch_compras_db(monkeypatch: pytest.MonkeyPatch) -> _FakeComprasDB:
    db = _FakeComprasDB()

    @contextmanager
    def _fake_get_db_cursor():
        yield db.cursor()

    def _fake_auditoria(cur: Any, **kwargs: Any) -> None:
        db.auditorias.append(kwargs)

    monkeypatch.setattr(compras_service, "get_db_cursor", _fake_get_db_cursor)
    monkeypatch.setattr(compras_service, "registrar_auditoria", _fake_auditoria)
    return db


def test_rutas_pagos_compras_en_openapi_y_rbac() -> None:
    paths = app.openapi()["paths"]
    esperadas = {
        "/compras/resumen-pagos": {"get"},
        "/compras/{compra_id}/pagos": {"post"},
        "/compras/{compra_id}/pagos/{pago_id}/anular": {"post"},
    }
    for ruta, metodos in esperadas.items():
        assert ruta in paths, f"Falta ruta {ruta} en OpenAPI"
        assert metodos.issubset(set(paths[ruta].keys()))

    rutas_call: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", "/compras/resumen-pagos", None),
        (
            "POST",
            "/compras/1/pagos",
            {"monto": "500.00", "medio_pago": "efectivo"},
        ),
        (
            "POST",
            "/compras/1/pagos/1/anular",
            {"motivo": "Pago duplicado"},
        ),
    ]

    for metodo, url, body in rutas_call:
        resp_401 = client.request(metodo, url, json=body)
        assert resp_401.status_code == 401
        assert resp_401.json()["code"] == "AUTH_TOKEN_MISSING"

    app.dependency_overrides[get_current_user] = lambda: _fake_user("cajero")
    try:
        for metodo, url, body in rutas_call:
            resp = client.request(metodo, url, json=body)
            assert resp.status_code == 403
            assert resp.json()["code"] == "ADMIN_REQUIRED"
    finally:
        app.dependency_overrides.clear()

    app.dependency_overrides[get_current_user] = lambda: _fake_user("admin", "cajero")
    try:
        for metodo, url, body in rutas_call:
            resp = client.request(metodo, url, json=body)
            assert resp.status_code == 403
            assert resp.json()["code"] == "ADMIN_VIEW_REQUIRED"
    finally:
        app.dependency_overrides.clear()


def test_validaciones_pydantic_pagos_y_vencimiento() -> None:
    pago = PagoCompraCreate(
        monto=Decimal("250.50"),
        medio_pago="transferencia",
        referencia="  OP-123  ",
        observacion="   ",
    )
    assert pago.referencia == "OP-123"
    assert pago.observacion is None

    with pytest.raises(ValidationError):
        PagoCompraCreate(monto=Decimal("0.00"), medio_pago="efectivo")

    with pytest.raises(ValidationError):
        PagoCompraCreate(monto=Decimal("100.00"), medio_pago="cripto")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        PagoCompraAnularRequest(motivo="   ab  ")

    with pytest.raises(ValidationError):
        _compra_payload(
            fecha_compra=date(2026, 12, 20),
            fecha_vencimiento=date(2026, 12, 19),
        )

    with pytest.raises(ValidationError):
        _compra_payload(
            total="1000.00",
            pago_inicial=PagoCompraCreate(monto=Decimal("1000.01"), medio_pago="efectivo"),
        )

    with pytest.raises(ValidationError):
        _compra_payload(
            total="0.00",
            pago_inicial=PagoCompraCreate(monto=Decimal("10.00"), medio_pago="efectivo"),
        )


@pytest.mark.parametrize(
    ("estado", "total", "pagado", "esperado"),
    [
        ("anulada", Decimal("1000.00"), Decimal("0.00"), "no_aplica"),
        ("activa", Decimal("0.00"), Decimal("0.00"), "pagada"),
        ("activa", Decimal("1000.00"), Decimal("0.00"), "pendiente"),
        ("activa", Decimal("1000.00"), Decimal("400.00"), "parcial"),
        ("activa", Decimal("1000.00"), Decimal("1000.00"), "pagada"),
    ],
)
def test_calcular_estado_pago_bordes(
    estado: str,
    total: Decimal,
    pagado: Decimal,
    esperado: str,
) -> None:
    assert compras_service._calcular_estado_pago(estado, total, pagado) == esperado


def test_alta_compra_sin_pago_y_con_pago_total(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _patch_compras_db(monkeypatch)

    c1 = CompraResponse.model_validate(
        compras_service.registrar_compra(_compra_payload(total="1000.00"), usuario_id=1)
    )
    assert c1.estado_pago == "pendiente"
    assert c1.monto_pagado == Decimal("0.00")
    assert c1.saldo_pendiente == Decimal("1000.00")

    c2 = CompraResponse.model_validate(
        compras_service.registrar_compra(
            _compra_payload(
                total="500.00",
                pago_inicial=PagoCompraCreate(monto=Decimal("500.00"), medio_pago="efectivo"),
            ),
            usuario_id=1,
        )
    )
    assert c2.estado_pago == "pagada"
    assert c2.monto_pagado == Decimal("500.00")
    assert c2.saldo_pendiente == Decimal("0.00")
    assert db.auditorias[-1]["detalle"]["pago_inicial_id"] == 1


def test_ciclo_pagos_parciales_bloqueos_y_anulacion(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _patch_compras_db(monkeypatch)

    # Compra 1: nace parcial con pago inicial de $300 sobre $1000
    c1 = CompraResponse.model_validate(
        compras_service.registrar_compra(
            _compra_payload(
                total="1000.00",
                pago_inicial=PagoCompraCreate(
                    monto=Decimal("300.00"),
                    medio_pago="efectivo",
                ),
            ),
            usuario_id=1,
        )
    )
    assert c1.estado_pago == "parcial"
    assert c1.saldo_pendiente == Decimal("700.00")
    pago1_id = 1

    # Compra 2: nace pendiente sin pagos
    c2 = CompraResponse.model_validate(
        compras_service.registrar_compra(_compra_payload(total="1000.00"), usuario_id=1)
    )
    assert c2.estado_pago == "pendiente"

    # Pago inexistente / compra inexistente
    with pytest.raises(NotFoundError) as exc_compra_404:
        compras_service.registrar_pago_compra(
            999,
            PagoCompraCreate(monto=Decimal("100.00"), medio_pago="efectivo"),
            usuario_id=1,
        )
    assert exc_compra_404.value.code == "PURCHASE_NOT_FOUND"

    # Pago 2 parcial: queda $500 / $500
    p2 = PagoCompraRegistrarResponse.model_validate(
        compras_service.registrar_pago_compra(
            c1.id,
            PagoCompraCreate(monto=Decimal("200.00"), medio_pago="transferencia"),
            usuario_id=1,
        )
    )
    assert p2.monto_pagado_compra == Decimal("500.00")
    assert p2.saldo_pendiente_compra == Decimal("500.00")
    assert p2.estado_pago_compra == "parcial"

    # Sobrepago rechazado (409)
    with pytest.raises(ConflictError) as exc_over:
        compras_service.registrar_pago_compra(
            c1.id,
            PagoCompraCreate(monto=Decimal("500.01"), medio_pago="efectivo"),
            usuario_id=1,
        )
    assert exc_over.value.code == "PAYMENT_EXCEEDS_BALANCE"

    # Pago 3 salda la factura
    p3 = PagoCompraRegistrarResponse.model_validate(
        compras_service.registrar_pago_compra(
            c1.id,
            PagoCompraCreate(monto=Decimal("500.00"), medio_pago="debito"),
            usuario_id=1,
        )
    )
    assert p3.saldo_pendiente_compra == Decimal("0.00")
    assert p3.estado_pago_compra == "pagada"

    # Cuarto pago sobre factura pagada (409)
    with pytest.raises(ConflictError) as exc_paid:
        compras_service.registrar_pago_compra(
            c1.id,
            PagoCompraCreate(monto=Decimal("1.00"), medio_pago="efectivo"),
            usuario_id=1,
        )
    assert exc_paid.value.code == "PURCHASE_ALREADY_PAID"

    # No permite anular compra con pagos activos (409)
    with pytest.raises(ConflictError) as exc_has_pagos:
        compras_service.anular_compra(c1.id, "Factura mal cargada", usuario_id=1)
    assert exc_has_pagos.value.code == "PURCHASE_HAS_ACTIVE_PAYMENTS"

    # No permite anular un pago usando otra compra_id (404)
    with pytest.raises(NotFoundError) as exc_wrong_compra:
        compras_service.anular_pago_compra(
            c2.id,
            pago1_id,
            "Intento cruzado",
            usuario_id=1,
        )
    assert exc_wrong_compra.value.code == "PURCHASE_PAYMENT_NOT_FOUND"

    # Anular pagos revierte el estado de la compra hasta pendiente
    an3 = PagoCompraAnularResponse.model_validate(
        compras_service.anular_pago_compra(c1.id, p3.id, "Error en monto", usuario_id=1)
    )
    assert an3.estado == "anulado"
    assert an3.monto_pagado_compra == Decimal("500.00")
    assert an3.saldo_pendiente_compra == Decimal("500.00")
    assert an3.estado_pago_compra == "parcial"

    # Repetir anulación del mismo pago (409)
    with pytest.raises(ConflictError) as exc_double_void:
        compras_service.anular_pago_compra(c1.id, p3.id, "Reintento", usuario_id=1)
    assert exc_double_void.value.code == "PURCHASE_PAYMENT_ALREADY_VOIDED"

    an2 = PagoCompraAnularResponse.model_validate(
        compras_service.anular_pago_compra(c1.id, p2.id, "Error transferencia", usuario_id=1)
    )
    assert an2.estado_pago_compra == "parcial"
    assert an2.monto_pagado_compra == Decimal("300.00")

    an1 = PagoCompraAnularResponse.model_validate(
        compras_service.anular_pago_compra(c1.id, pago1_id, "Error pago inicial", usuario_id=1)
    )
    assert an1.estado_pago_compra == "pendiente"
    assert an1.saldo_pendiente_compra == Decimal("1000.00")

    # Sin pagos activos ahora sí permite anular la compra
    an_compra = compras_service.anular_compra(c1.id, "Factura duplicada", usuario_id=1)
    assert an_compra["estado"] == "anulada"
    assert db.compras[c1.id]["estado"] == "anulada"

    # No permite registrar pagos en una compra anulada (409)
    with pytest.raises(ConflictError) as exc_voided:
        compras_service.registrar_pago_compra(
            c1.id,
            PagoCompraCreate(monto=Decimal("100.00"), medio_pago="efectivo"),
            usuario_id=1,
        )
    assert exc_voided.value.code == "PURCHASE_VOIDED"

    # Verifica bloqueo FOR UPDATE en las operaciones de escritura concurrente
    assert any(
        "FROM COMPRAS WHERE ID = %S FOR UPDATE" in q.upper() for q in db.queries
    )
    assert any(
        "FROM PAGOS_COMPRA WHERE ID = %S AND COMPRA_ID = %S FOR UPDATE" in q.upper()
        for q in db.queries
    )


def test_listar_compras_filtros_estado_pago_y_solo_vencidas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hoy_fijo = date(2026, 12, 31)
    monkeypatch.setattr(compras_service, "hoy_ar", lambda: hoy_fijo)

    llamadas: list[tuple[str, list[Any]]] = []

    class _SpyListCursor:
        def execute(self, query: Any, params: Any = None) -> None:
            llamadas.append((repr(query), list(params or [])))

        def fetchone(self) -> dict[str, Any]:
            return {"total": 0}

        def fetchall(self) -> list[dict[str, Any]]:
            return []

    @contextmanager
    def _spy_ctx():
        yield _SpyListCursor()

    monkeypatch.setattr(compras_service, "get_db_cursor", _spy_ctx)

    compras_service.listar_compras(estado_pago="pendiente")
    assert "pg.monto_pagado = 0" in llamadas[-1][0]

    compras_service.listar_compras(estado_pago="parcial")
    assert "pg.monto_pagado > 0" in llamadas[-1][0]
    assert "pg.monto_pagado < c.total_factura" in llamadas[-1][0]

    compras_service.listar_compras(estado_pago="pagada")
    assert "pg.monto_pagado >= c.total_factura" in llamadas[-1][0]

    compras_service.listar_compras(solo_vencidas=True)
    assert "c.fecha_vencimiento < %s" in llamadas[-1][0]
    assert hoy_fijo in llamadas[-1][1]

    with pytest.raises(BusinessRuleError) as exc_bad:
        compras_service.listar_compras(estado_pago="en_mora")
    assert exc_bad.value.code == "INVALID_PAYMENT_STATUS"


def test_http_resumen_detalle_y_validaciones_pagos(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_resumen() -> dict[str, Any]:
        return {
            "total_saldo_pendiente": Decimal("1500.00"),
            "cantidad_pendientes": 1,
            "cantidad_parciales": 1,
            "cantidad_con_saldo": 2,
            "total_vencido": Decimal("500.00"),
            "cantidad_vencidas": 1,
        }

    def fake_detalle(compra_id: int) -> dict[str, Any]:
        return {
            "id": compra_id,
            "proveedor_id": 1,
            "proveedor_razon_social": "Dist Sur",
            "usuario_id": 1,
            "usuario_username": "admin_test",
            "tipo_comprobante": "A",
            "numero_comprobante": "0001-00000010",
            "fecha_compra": date(2026, 12, 20),
            "fecha_vencimiento": date(2026, 12, 25),
            "subtotal_neto": Decimal("1000.00"),
            "descuento_global": Decimal("0.00"),
            "percepciones_iva_iibb": Decimal("0.00"),
            "impuestos_internos": Decimal("0.00"),
            "total_factura": Decimal("1000.00"),
            "monto_pagado": Decimal("400.00"),
            "saldo_pendiente": Decimal("600.00"),
            "estado_pago": "parcial",
            "esta_vencida": True,
            "cantidad_pagos": 1,
            "estado": "activa",
            "cantidad_items": 0,
            "creado_en": datetime.now(UTC),
            "anulada_por": None,
            "anulada_por_username": None,
            "anulada_en": None,
            "motivo_anulacion": None,
            "items": [],
            "pagos": [
                {
                    "id": 5,
                    "compra_id": compra_id,
                    "usuario_id": 1,
                    "usuario_username": "admin_test",
                    "fecha_pago": date(2026, 12, 22),
                    "medio_pago": "transferencia",
                    "monto": Decimal("400.00"),
                    "referencia": "OP-55",
                    "observacion": None,
                    "estado": "activo",
                    "anulado_por": None,
                    "anulado_por_username": None,
                    "anulado_en": None,
                    "motivo_anulacion": None,
                    "creado_en": datetime.now(UTC),
                }
            ],
        }

    def fake_registrar(
        compra_id: int,
        datos: PagoCompraCreate,
        *,
        usuario_id: int,
        ip_origen: str | None = None,
    ) -> dict[str, Any]:
        return {
            "id": 6,
            "compra_id": compra_id,
            "usuario_id": usuario_id,
            "usuario_username": "admin_test",
            "fecha_pago": datos.fecha_pago,
            "medio_pago": datos.medio_pago,
            "monto": datos.monto,
            "referencia": datos.referencia,
            "observacion": datos.observacion,
            "estado": "activo",
            "anulado_por": None,
            "anulado_por_username": None,
            "anulado_en": None,
            "motivo_anulacion": None,
            "creado_en": datetime.now(UTC),
            "monto_pagado_compra": Decimal("1000.00"),
            "saldo_pendiente_compra": Decimal("0.00"),
            "estado_pago_compra": "pagada",
        }

    def fake_anular(
        compra_id: int,
        pago_id: int,
        motivo: str,
        *,
        usuario_id: int,
        ip_origen: str | None = None,
    ) -> dict[str, Any]:
        return {
            "id": pago_id,
            "compra_id": compra_id,
            "estado": "anulado",
            "anulado_por": usuario_id,
            "motivo_anulacion": motivo,
            "monto_pagado_compra": Decimal("400.00"),
            "saldo_pendiente_compra": Decimal("600.00"),
            "estado_pago_compra": "parcial",
        }

    monkeypatch.setattr(compras_service, "obtener_resumen_pagos_compras", fake_resumen)
    monkeypatch.setattr(compras_service, "obtener_compra_detalle", fake_detalle)
    monkeypatch.setattr(compras_service, "registrar_pago_compra", fake_registrar)
    monkeypatch.setattr(compras_service, "anular_pago_compra", fake_anular)

    app.dependency_overrides[get_current_user] = lambda: _fake_user("admin")
    try:
        resp_resumen = client.get("/compras/resumen-pagos")
        assert resp_resumen.status_code == 200
        assert Decimal(str(resp_resumen.json()["total_saldo_pendiente"])) == Decimal("1500.00")

        resp_det = client.get("/compras/1")
        assert resp_det.status_code == 200
        body_det = resp_det.json()
        assert body_det["estado_pago"] == "parcial"
        assert body_det["esta_vencida"] is True
        assert len(body_det["pagos"]) == 1

        resp_pago = client.post(
            "/compras/1/pagos",
            json={"monto": "600.00", "medio_pago": "efectivo"},
        )
        assert resp_pago.status_code == 201
        assert resp_pago.json()["estado_pago_compra"] == "pagada"

        resp_an = client.post(
            "/compras/1/pagos/6/anular",
            json={"motivo": "Error de carga"},
        )
        assert resp_an.status_code == 200
        assert resp_an.json()["estado_pago_compra"] == "parcial"

        assert client.get("/compras?estado_pago=en_mora").status_code == 422
        assert (
            client.post("/compras/0/pagos", json={"monto": "10.00", "medio_pago": "efectivo"})
            .status_code
            == 422
        )
        assert (
            client.post("/compras/1/pagos/0/anular", json={"motivo": "Error de carga"})
            .status_code
            == 422
        )
    finally:
        app.dependency_overrides.clear()
