import logging
from collections.abc import Mapping
from contextvars import ContextVar
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from psycopg import errors as pg_errors
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import AppError

logger = logging.getLogger("app.errors")
request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")


def _resolver_trace_id(request: Request) -> str:
    state_id = getattr(request.state, "trace_id", None)
    if isinstance(state_id, str) and state_id:
        return state_id
    ctx_id = request_id_ctx.get()
    return ctx_id if ctx_id and ctx_id != "-" else str(uuid4())


def _problem_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    title: str,
    detail: str,
    errors: list[dict[str, Any]] | None = None,
    extra_headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    trace_id = _resolver_trace_id(request)
    payload: dict[str, Any] = {
        "type": f"https://api.polirubro.local/errors/{code.lower()}",
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": str(request.url.path),
        "code": code,
        "trace_id": trace_id,
    }
    if errors is not None:
        payload["errors"] = errors

    headers: dict[str, str] = dict(extra_headers) if extra_headers else {}
    headers["X-Request-ID"] = trace_id
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "no-referrer")
    path = request.url.path
    if path == "/auth" or path.startswith("/auth/"):
        headers["Cache-Control"] = "no-store"
    if status_code == status.HTTP_401_UNAUTHORIZED and code != "INVALID_CREDENTIALS":
        headers.setdefault("WWW-Authenticate", "Bearer")

    return JSONResponse(
        status_code=status_code,
        content=payload,
        media_type="application/problem+json",
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _problem_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            title=exc.title,
            detail=exc.detail,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _problem_response(
            request,
            status_code=exc.status_code,
            code=f"HTTP_{exc.status_code}",
            title="Error HTTP",
            detail=str(exc.detail),
            extra_headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errores_limpios = [
            {
                "campo": ".".join(str(p) for p in err.get("loc", ())),
                "mensaje": err.get("msg", "Valor inválido"),
                "tipo": err.get("type", "validation_error"),
            }
            for err in exc.errors()
        ]
        return _problem_response(
            request,
            status_code=422,
            code="VALIDATION_ERROR",
            title="Datos de entrada inválidos",
            detail="Uno o más campos no cumplen el esquema requerido.",
            errors=errores_limpios,
        )

    @app.exception_handler(pg_errors.UniqueViolation)
    async def handle_unique_violation(
        request: Request, exc: pg_errors.UniqueViolation
    ) -> JSONResponse:
        constraint = exc.diag.constraint_name if exc.diag else None
        logger.warning("UniqueViolation constraint=%s", constraint)
        return _problem_response(
            request,
            status_code=status.HTTP_409_CONFLICT,
            code="DB_UNIQUE_VIOLATION",
            title="Registro duplicado",
            detail="Ya existe un registro con ese identificador único.",
        )

    @app.exception_handler(pg_errors.SerializationFailure)
    @app.exception_handler(pg_errors.DeadlockDetected)
    async def handle_db_retryable_conflict(request: Request, exc: Exception) -> JSONResponse:
        logger.warning("Conflicto de concurrencia en DB: %s", type(exc).__name__)
        return _problem_response(
            request,
            status_code=status.HTTP_409_CONFLICT,
            code="DB_CONFLICT_RETRYABLE",
            title="Conflicto de concurrencia",
            detail="La operación colisionó con otra transacción simultánea. Reintenta.",
        )

    @app.exception_handler(pg_errors.ForeignKeyViolation)
    async def handle_fk_violation(
        request: Request, exc: pg_errors.ForeignKeyViolation
    ) -> JSONResponse:
        constraint = exc.diag.constraint_name if exc.diag else None
        logger.warning("ForeignKeyViolation constraint=%s", constraint)
        return _problem_response(
            request,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="DB_FOREIGN_KEY_VIOLATION",
            title="Referencia inexistente",
            detail="Uno de los identificadores relacionados no existe en el sistema.",
        )

    @app.exception_handler(pg_errors.CheckViolation)
    async def handle_check_violation(
        request: Request, exc: pg_errors.CheckViolation
    ) -> JSONResponse:
        constraint = exc.diag.constraint_name if exc.diag else None
        logger.warning("CheckViolation constraint=%s", constraint)
        return _problem_response(
            request,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="DB_CHECK_VIOLATION",
            title="Restricción de integridad incumplida",
            detail="La operación viola una regla de integridad de datos.",
        )

    @app.exception_handler(pg_errors.NotNullViolation)
    async def handle_not_null_violation(
        request: Request, exc: pg_errors.NotNullViolation
    ) -> JSONResponse:
        col = exc.diag.column_name if exc.diag else None
        logger.warning("NotNullViolation column=%s", col)
        return _problem_response(
            request,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="DB_NOT_NULL_VIOLATION",
            title="Campo obligatorio faltante",
            detail="Uno de los campos obligatorios no fue informado o es nulo.",
        )

    @app.exception_handler(pg_errors.DataError)
    async def handle_data_error(request: Request, exc: pg_errors.DataError) -> JSONResponse:
        logger.warning("DataError: %s", type(exc).__name__)
        return _problem_response(
            request,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="DB_DATA_ERROR",
            title="Formato o rango de dato inválido",
            detail="Uno de los valores supera el rango o longitud permitida.",
        )

    @app.exception_handler(pg_errors.LockNotAvailable)
    @app.exception_handler(pg_errors.QueryCanceled)
    async def handle_db_timeout(request: Request, exc: Exception) -> JSONResponse:
        logger.warning("Timeout en operación de DB: %s", type(exc).__name__)
        return _problem_response(
            request,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="DATABASE_TIMEOUT",
            title="Tiempo de espera agotado",
            detail="La operación demoró más de lo permitido en la base de datos. Reintenta.",
        )

    @app.exception_handler(PoolTimeout)
    @app.exception_handler(OperationalError)
    async def handle_db_unavailable(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Base de datos no disponible o timeout del pool: %s", type(exc).__name__)
        return _problem_response(
            request,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="DATABASE_UNAVAILABLE",
            title="Servicio temporalmente no disponible",
            detail=(
                "No se pudo procesar la operación contra la base de datos. "
                "Reintenta en unos segundos."
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        trace_id = _resolver_trace_id(request)
        request.state.trace_id = trace_id
        token = request_id_ctx.set(trace_id)
        try:
            logger.exception("Excepción no controlada: %s", type(exc).__name__)
        finally:
            request_id_ctx.reset(token)
        return _problem_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_ERROR",
            title="Error interno del servidor",
            detail="Ocurrió un error inesperado. Informa el trace_id al soporte.",
        )

