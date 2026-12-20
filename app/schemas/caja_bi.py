from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


TerminalID = Literal["PC-1", "PC-2", "PC-3"]


class AperturaCajaRequest(BaseModel):
    terminal_id: TerminalID
    monto_inicial_efectivo: Decimal = Field(default=Decimal("0.00"), ge=0)


class CierreCajaRequest(BaseModel):
    efectivo_declarado_cierre: Decimal = Field(..., ge=0)


class TurnoCajaResponse(BaseModel):
    id: int
    terminal_id: TerminalID
    usuario_id: int
    fecha_apertura: datetime
    monto_inicial_efectivo: Decimal
    fecha_cierre: datetime | None = None
    efectivo_declarado_cierre: Decimal | None = None
    estado: str

    model_config = ConfigDict(from_attributes=True)


class ArqueoCierreResponse(BaseModel):
    turno_id: int
    terminal_id: TerminalID
    monto_inicial_efectivo: Decimal
    ventas_efectivo: Decimal
    gastos_y_retiros_efectivo: Decimal
    cobros_fiado_efectivo: Decimal
    efectivo_esperado: Decimal
    efectivo_declarado_cierre: Decimal
    diferencia: Decimal
    estado: str
    fecha_cierre: datetime


class ReporteBIResponse(BaseModel):
    vista: str
    total_registros: int
    datos: list[dict[str, Any]]
