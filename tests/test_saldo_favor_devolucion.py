from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.exceptions import BusinessRuleError, ForbiddenError
from app.main import app
from app.schemas.clientes import DevolucionSaldoFavorCreate
from app.services import caja_bi_service, clientes_service


class _FakeCursor:
    def __init__(self, responses: list[dict[str, Any] | None]) -> None:
        self._responses = list(responses)
        self.executed: list[tuple[str, Any]] = []

    def execute(self, query: str, params: Any = None) -> None:
        self.executed.append((query, params))

    def fetchone(self) -> dict[str, Any] | None:
        return self._responses.pop(0)


def _patch_db(
    monkeypatch: pytest.MonkeyPatch,
    modulo: Any,
    cur: _FakeCursor,
) -> list[dict[str, Any]]:
    @contextmanager
    def _fake_cursor() -> Generator[_FakeCursor]:
        yield cur

    auditorias: list[dict[str, Any]] = []

    def _fake_auditoria(*_args: Any, **kwargs: Any) -> None:
        auditorias.append(kwargs)

    monkeypatch.setattr(modulo, "get_db_cursor", _fake_cursor)
    monkeypatch.setattr(modulo, "registrar_auditoria", _fake_auditoria)
    return auditorias


def test_openapi_y_auth_devolucion_saldo_favor() -> None:
    client = TestClient(app)
    paths = client.get("/openapi.json").json()["paths"]
    ruta = "/clientes/{cliente_id}/devoluciones-saldo-favor"
    assert ruta in paths
    assert "post" in paths[ruta]

    resp = client.post(
        "/clientes/1/devoluciones-saldo-favor",
        json={"turno_caja_id": 1, "medio_pago": "efectivo", "monto": "100.00"},
    )
    assert resp.status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"turno_caja_id": 1, "medio_pago": "debito", "monto": "100.00"},
        {"turno_caja_id": 1, "medio_pago": "cuenta_corriente", "monto": "100.00"},
        {"turno_caja_id": 1, "medio_pago": "efectivo", "monto": "0.00"},
        {"turno_caja_id": 0, "medio_pago": "efectivo", "monto": "10.00"},
    ],
)
def test_schema_devolucion_rechaza_entradas_invalidas(payload: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        DevolucionSaldoFavorCreate.model_validate(payload)


def test_registrar_devolucion_happy_path_y_auditoria(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ahora = datetime(2027, 1, 1, 15, 0, tzinfo=UTC)
    cur = _FakeCursor(
        [
            {"id": 10, "terminal_id": "PC-1", "usuario_id": 1, "estado": "abierta"},
            {"medio_pago": "efectivo"},
            {"id": 7, "nombre": "Ana Pérez", "saldo_actual": Decimal("-5000.00"), "activo": True},
            {"id": 41, "fecha_hora": ahora},
            {"id": 99},
        ]
    )
    auditorias = _patch_db(monkeypatch, clientes_service, cur)

    res = clientes_service.registrar_devolucion_saldo_favor(
        7,
        DevolucionSaldoFavorCreate(
            turno_caja_id=10,
            medio_pago="efectivo",
            monto=Decimal("2000.00"),
            observacion="Devolución en efectivo",
        ),
        usuario_id=1,
        es_admin=True,
    )

    assert res["movimiento_cuenta_id"] == 41
    assert res["movimiento_caja_id"] == 99
    assert res["saldo_anterior"] == Decimal("-5000.00")
    assert res["saldo_resultante"] == Decimal("-3000.00")
    assert auditorias[0]["accion"] == "REGISTRAR_DEVOLUCION_SALDO_FAVOR"
    assert auditorias[0]["detalle"]["movimiento_caja_id"] == 99


def test_registrar_devolucion_exige_admin_y_saldo_suficiente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    datos = DevolucionSaldoFavorCreate(
        turno_caja_id=10,
        medio_pago="transferencia",
        monto=Decimal("2000.00"),
    )
    with pytest.raises(ForbiddenError) as exc_admin:
        clientes_service.registrar_devolucion_saldo_favor(
            7,
            datos,
            usuario_id=2,
            es_admin=False,
        )
    assert exc_admin.value.code == "ADMIN_REQUIRED"

    cur = _FakeCursor(
        [
            {"id": 10, "terminal_id": "PC-1", "usuario_id": 1, "estado": "abierta"},
            {"medio_pago": "transferencia"},
            {"id": 7, "nombre": "Ana Pérez", "saldo_actual": Decimal("-1000.00"), "activo": True},
        ]
    )
    _patch_db(monkeypatch, clientes_service, cur)

    with pytest.raises(BusinessRuleError) as exc_saldo:
        clientes_service.registrar_devolucion_saldo_favor(
            7,
            datos,
            usuario_id=1,
            es_admin=True,
        )
    assert exc_saldo.value.code == "INSUFFICIENT_STORE_CREDIT"


def test_anular_devolucion_revierte_signo_en_cuenta_corriente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ahora = datetime(2027, 1, 1, 15, 30, tzinfo=UTC)
    cur = _FakeCursor(
        [
            {
                "id": 99,
                "turno_caja_id": 10,
                "tipo_movimiento": "saldo_favor_devolucion",
                "monto": Decimal("2000.00"),
                "estado": "activa",
                "movimiento_cuenta_id": 41,
            },
            {"terminal_id": "PC-1", "estado": "abierta"},
            {"id": 41, "cliente_id": 7, "monto": Decimal("2000.00")},
            {"id": 7, "saldo_actual": Decimal("-3000.00")},
            {"id": 42},
            {
                "id": 99,
                "turno_caja_id": 10,
                "usuario_id": 1,
                "tipo_movimiento": "saldo_favor_devolucion",
                "categoria_gasto": None,
                "descripcion": "Devolución saldo a favor: Ana Pérez",
                "medio_pago": "efectivo",
                "monto": Decimal("2000.00"),
                "comision_pct_aplicada": Decimal("0.00"),
                "estado": "anulada",
                "movimiento_cuenta_id": 41,
                "anulada_por": 1,
                "anulada_en": ahora,
                "motivo_anulacion": "Error de carga",
                "fecha_hora": ahora,
            },
            {"username": "admin"},
        ]
    )
    auditorias = _patch_db(monkeypatch, caja_bi_service, cur)

    res = caja_bi_service.anular_movimiento_caja(
        99,
        "Error de carga",
        usuario_id=1,
    )

    update_cliente = next(q for q in cur.executed if "UPDATE clientes" in q[0])
    assert update_cliente[1] == (Decimal("-5000.00"), 7)
    assert res["estado"] == "anulada"
    assert auditorias[0]["detalle"]["reversion_cuenta_id"] == 42
