from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import close_pool, get_db_cursor, open_pool
from app.routers.auth import router as auth_router
from app.routers import productos
from app.routers import ventas
from app.routers import compras
from app.routers import caja_bi


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Abre el pool de conexiones al iniciar la API y lo cierra al apagarla."""
    open_pool()
    yield
    close_pool()


app = FastAPI(
    title="API Sistema de Gestión Comercial Polirubro",
    description="Backend multi-terminal para almacén, carnicería con desposte, promociones y analítica BI.",
    version="1.3.0",
    lifespan=lifespan,
)

app.include_router(auth_router)
app.include_router(productos.router)
app.include_router(ventas.router)
app.include_router(compras.router)
app.include_router(caja_bi.router)


@app.get("/health", tags=["Sistema"])
def verificar_salud():
    """Verifica que la API y el pool de conexiones con PostgreSQL estén activos."""
    with get_db_cursor() as cur:
        cur.execute("SELECT current_database() AS db, NOW() AS hora_servidor;")
        estado = cur.fetchone()
    return {"status": "online", "database": estado}
