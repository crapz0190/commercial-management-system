import logging
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings
from app.core.exception_handlers import register_exception_handlers, request_id_ctx
from app.core.openapi import install_custom_openapi
from app.database import close_pool, get_db_cursor, open_pool
from app.routers import (
    auth,
    caja_bi,
    catalogo_extra,
    clientes,
    compras,
    operacion,
    productos,
    ventas,
)

_SAFE_TRACE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class HealthLiveResponse(BaseModel):
    status: Literal["alive"]


class HealthReadyResponse(BaseModel):
    status: Literal["ready"]


class _TraceIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = request_id_ctx.get()
        return True


def _configurar_logging() -> None:
    app_logger = logging.getLogger("app")
    if app_logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)s | trace_id=%(trace_id)s | %(name)s | %(message)s"
        )
    )
    handler.addFilter(_TraceIdFilter())
    app_logger.addHandler(handler)
    app_logger.setLevel(logging.INFO)
    app_logger.propagate = False


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw_headers = dict(scope.get("headers", []))
        raw_id = raw_headers.get(b"x-request-id", b"").decode("latin-1").strip()
        trace_id = raw_id if _SAFE_TRACE_ID.match(raw_id) else str(uuid4())
        scope.setdefault("state", {})["trace_id"] = trace_id
        token = request_id_ctx.set(trace_id)
        path = scope.get("path", "")

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = trace_id
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "no-referrer")
                if path == "/auth" or path.startswith("/auth/"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            request_id_ctx.reset(token)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Abre el pool de conexiones al iniciar la API y lo cierra al apagarla."""
    _configurar_logging()
    open_pool()
    yield
    close_pool()


_es_prod = settings.app_env == "production"
app = FastAPI(
    title="API Sistema de Gestión Comercial Polirubro",
    description="Backend multi-terminal para almacén, carnicería, promociones y analítica BI.",
    version="1.10.0",
    lifespan=lifespan,
    docs_url=None if _es_prod else "/docs",
    redoc_url=None if _es_prod else "/redoc",
    openapi_url=None if _es_prod else "/openapi.json",
)

register_exception_handlers(app)
if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID", "X-Idempotent-Replay"],
    )
# Se agrega al final para quedar como middleware más externo (LIFO en Starlette)
app.add_middleware(RequestIdMiddleware)

app.include_router(auth.router)
app.include_router(productos.router)
app.include_router(ventas.router)
app.include_router(compras.router)
app.include_router(caja_bi.router)
app.include_router(catalogo_extra.router)
app.include_router(clientes.router)
app.include_router(operacion.router)


@app.get("/health/live", tags=["Sistema"], response_model=HealthLiveResponse)
def verificar_liveness():
    """Probe liviano: confirma que el proceso FastAPI está vivo sin tocar la DB."""
    return {"status": "alive"}


@app.get("/health/ready", tags=["Sistema"], response_model=HealthReadyResponse)
def verificar_readiness():
    """Probe de disponibilidad: valida conectividad real con PostgreSQL vía pool."""
    with get_db_cursor() as cur:
        cur.execute("SELECT 1;")
        cur.fetchone()
    return {"status": "ready"}


@app.get("/health", tags=["Sistema"], deprecated=True, response_model=HealthReadyResponse)
def verificar_salud():
    """Alias legacy de /health/ready."""
    return verificar_readiness()


install_custom_openapi(app)
