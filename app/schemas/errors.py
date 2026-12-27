from typing import Any

from pydantic import BaseModel, Field


class ProblemDetails(BaseModel):
    type: str = Field(
        default="about:blank",
        description="URI que identifica el tipo de problema.",
    )
    title: str = Field(description="Resumen corto y estable del error.")
    status: int = Field(description="Código HTTP.")
    detail: str = Field(description="Explicación específica del error.")
    instance: str | None = Field(default=None, description="Ruta o recurso afectado.")
    code: str = Field(description="Código de error de dominio estable.")
    trace_id: str = Field(description="Identificador de traza coincidente con X-Request-ID.")
    errors: list[dict[str, Any]] | None = Field(
        default=None,
        description="Detalle sanitizado de errores de validación (422).",
    )
