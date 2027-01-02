# Sistema de Gestión Comercial (Backend API v1.10.0)

Backend API REST multi-terminal desarrollado con **FastAPI** y **PostgreSQL 15+** para la gestión operativa de un comercio polirubro (almacén, bebidas, carnicería/desposte, verdulería, fiambrería, cuentas corrientes y analítica BI).

## Stack principal

- **Runtime:** Python 3.13+, FastAPI, Uvicorn, Pydantic v2 (`pydantic-settings`)
- **Base de datos:** PostgreSQL 15+ (16 en CI y Docker) vía `psycopg` v3 + `psycopg-pool`
- **Seguridad:** Argon2id (`pwdlib`), JWT (`PyJWT`) con revocación por `token_version` y auditoría en `logs_auditoria`
- **Tooling y calidad:** `uv` (`pyproject.toml` + `uv.lock`), `ruff`, `mypy`, `pytest`, GitHub Actions y Docker

## Estructura del proyecto

```text
.
├── app/
│   ├── main.py              # Instancia FastAPI, lifespan (pool DB) y registro de routers
│   ├── config.py            # Configuración tipada con pydantic-settings y validaciones por entorno
│   ├── database.py          # Pool compartido (psycopg-pool) y context manager transaccional
│   ├── core/                # Seguridad (Argon2id/JWT), dependencias RBAC, errores RFC 9457, OpenAPI y fechas AR
│   ├── schemas/             # Contratos Pydantic v2 (incluye ProblemDetails y validaciones fiscales/balanza)
│   ├── services/            # Lógica de negocio y consultas SQL transaccionales
│   └── routers/             # Endpoints HTTP finos agrupados por dominio
├── database/
│   ├── schema.sql           # Baseline inmutable v1.3 en 3FN (no editar tras aplicarse)
│   ├── migrations/          # Migraciones incrementales (001_prod_hardening .. 011_validate_chk_compras_ventas_estado_anulacion)
│   ├── views_analiticas.sql # 5 vistas BI en hora local America/Argentina/Buenos_Aires
│   └── seeds/               # datos_prueba.sql (solo desarrollo local)
├── scripts/
│   └── migrate.py           # Runner idempotente con tabla schema_migrations y soporte --baseline
├── tests/                   # Contratos HTTP, unitarios, seguridad e integración contra PostgreSQL
├── docs/                    # Relevamiento MVP, backlog ágil, arquitectura ER y schema_snapshot.sql
├── .github/workflows/ci.yml # Lint, tipado, sincronía de openapi.json, migraciones, pytest y build Docker
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
├── .env.example
├── openapi.json             # Contrato OpenAPI exportado para el frontend (openapi-typescript)
├── CHANGELOG.md
├── pyproject.toml
└── uv.lock
```

## Puesta en marcha local con `uv`

```bash
uv sync
cp .env.example .env  # Completar DB_PASSWORD y JWT_SECRET_KEY (>= 32 chars en staging/production)
```

### Inicialización y migraciones de PostgreSQL

El repositorio incluye un runner idempotente (`scripts/migrate.py`) respaldado por la tabla `schema_migrations` con verificación de checksum SHA-256:

```bash
# Base vacía o aplicación de migraciones pendientes + recreación de vistas BI
uv run python scripts/migrate.py

# Solo si la base ya tenía schema.sql y todas las migraciones actuales (001–011) aplicadas manualmente (una única vez)
uv run python scripts/migrate.py --baseline

# Opcional (solo desarrollo local):
psql -d gestion_comercial_db -v ON_ERROR_STOP=1 -f database/seeds/datos_prueba.sql
```

> **`database/schema.sql` es el baseline inmutable v1.3:** no debe editarse una vez aplicado porque `schema_migrations` valida su `checksum_sha256` (si cambia el hash, `scripts/migrate.py` aborta). Todo cambio posterior se incorpora como una nueva migración incremental en `database/migrations/`. Para consultar el esquema consolidado en un único archivo de solo lectura, ver [`docs/schema_snapshot.sql`](docs/schema_snapshot.sql).

El runner descubre automáticamente `database/migrations/*.sql` en orden lexicográfico (`sorted`). Orden actual: `database/schema.sql` (solo en base vacía), `database/migrations/001_prod_hardening.sql`, `database/migrations/002_idempotency_keys.sql`, `database/migrations/003_listados_indices.sql`, `database/migrations/004_integridad_analitica.sql`, `database/migrations/005_promociones_lista_y_medios.sql`, `database/migrations/006_compras_pagos_parciales.sql`, `database/migrations/007_pricing_herencia_categorias.sql`, `database/migrations/008_categorias_margen_default_check.sql`, `database/migrations/009_saldo_favor_devolucion.sql`, `database/migrations/010_validate_chk_mov_caja_estado_anulacion.sql`, `database/migrations/011_validate_chk_compras_ventas_estado_anulacion.sql` y `database/views_analiticas.sql`.

### Levantar el servidor

```bash
uv run uvicorn app.main:app --reload
```

Documentación interactiva disponible en `http://127.0.0.1:8000/docs` cuando `APP_ENV=development` (en `APP_ENV=production` quedan deshabilitados `/docs`, `/redoc` y `/openapi.json`).

## Variables de entorno clave (`.env`)

| Variable                                                              | Uso                                                                                                                                                                   | Default                                                       |
| :-------------------------------------------------------------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------- | :------------------------------------------------------------ |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`             | Conexión PostgreSQL                                                                                                                                                   | `localhost`, `5432`, `gestion_comercial_db`, `postgres`, `""` |
| `DB_POOL_MIN_SIZE`, `DB_POOL_MAX_SIZE`, `DB_POOL_TIMEOUT`             | Configuración del pool                                                                                                                                                | `2`, `10`, `10.0`                                             |
| `DB_CONNECT_TIMEOUT`, `DB_LOCK_TIMEOUT_MS`, `DB_STATEMENT_TIMEOUT_MS` | Timeouts de red y consultas                                                                                                                                           | `5`, `5000`, `15000`                                          |
| `APP_ENV`                                                             | `development`, `staging` o `production`                                                                                                                               | `development`                                                 |
| `ROUNDING_MULTIPLE`                                                   | Múltiplo de redondeo comercial al alza                                                                                                                                | `50`                                                          |
| `AUTO_PRICE_ALLOW_DECREASE`                                           | Permite bajar automáticamente `precio_minorista` al ingresar una compra con menor costo                                                                               | `false`                                                       |
| `BALANZA_IMPORTE_EN_CENTAVOS`                                         | Interpreta etiquetas prefijo `21` en centavos                                                                                                                         | `false`                                                       |
| `CORS_ORIGINS`                                                        | Lista JSON de orígenes permitidos (ej. Vite: `["http://localhost:5173"]`; `["*"]` bloqueado en `staging`/`production`). Expone `X-Request-ID` y `X-Idempotent-Replay` | `[]`                                                          |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES`               | Firma y vigencia JWT                                                                                                                                                  | clave dev, `HS256`, `30`                                      |

## Reglas de negocio y arquitectura

- **Margen sobre venta (HU-06) y herencia por categoría:** la lógica centralizada en `app/services/pricing_service.py` calcula el precio sugerido con `(Costo / (1 - m)) * (1 + IVA)` redondeado al alza según `ROUNDING_MULTIPLE`, con resguardo estricto `-100 < m < 100` tanto en `productos.margen_objetivo_pct` como en `categorias.margen_default_pct` (CHECK en migración `008`). Los productos con `margen_objetivo_pct = NULL` heredan el margen de su categoría y respetan la bandera `auto_actualizar_precio` (migración `007`).
- **Promociones y medios de pago:** tarjeta de débito habilitada para promociones; `porcentaje_descuento` inicial en `0.00` (configurable en caliente vía `PATCH /medios-pago/{medio_pago}`) y pagos mixtos prorrateados sobre ítems elegibles.
- **Balanza EAN-13:** decodifica prefijos `20` (peso) y `21` (importe) validando longitud y dígito verificador módulo 10.
- **Compras, vencimientos y pagos parciales:** `fecha_vencimiento` opcional (`>= fecha_compra`), `pago_inicial` opcional al registrar la factura y libro mayor `pagos_compra` con baja lógica (`activo`/`anulado`) y `ON DELETE RESTRICT` hacia `compras(id)`. Los estados de pago (`pendiente`, `parcial`, `pagada` o `no_aplica`), `monto_pagado`, `saldo_pendiente` y `esta_vencida` se calculan sobre pagos activos; las operaciones de escritura bloquean con `FOR UPDATE` para impedir sobrepagos (`PAYMENT_EXCEEDS_BALANCE`) y la anulación de compras con pagos activos (`PURCHASE_HAS_ACTIVE_PAYMENTS`). Los endpoints de pagos y resumen requieren rol/vista `admin`.
- **Seguridad y permisos:** sin fallback de claves en texto plano; el rol `cajero` (y `admin` en `modo_vista="cajero"`) no recibe `costo_unitario_actual`, `margen_objetivo_pct`, `costo_historico` (en detalle de ventas), `comision_bancaria_pct`, `dias_acreditacion` ni el margen en categorías; cambios de clave o bajas incrementan `token_version` para invalidar tokens activos.
- **Idempotencia en ventas:** `POST /ventas` acepta el header opcional `Idempotency-Key` (8–128 caracteres `[A-Za-z0-9._-]`). Reintentos idénticos devuelven la venta original con `X-Idempotent-Replay: true`; reutilizar la clave con otro payload responde `409 Conflict`. _(Operación: programar periódicamente la limpieza de registros vencidos ejecutando `limpiar_idempotency_keys_expiradas` de `app/services/ventas_service.py` vía `cron` o timer —abriendo y cerrando el pool con `open_pool()` / `close_pool()` al correr fuera de FastAPI—; por defecto retiene 168 horas y procesa lotes de hasta 1000 filas.)_
- **Observabilidad y errores:** respuestas de error estandarizadas en **RFC 9457** (`application/problem+json`) con header y campo `trace_id` (`X-Request-ID`).
- **Nota analítica BI:** en `vw_balance_ingresos_vs_egresos`, `resultado_economico` descuenta `egresos_compras` del período como proxy económico en lugar del costo de mercadería vendida (CMV).

## Endpoints principales

- **Sistema:** `GET /health/live`, `GET /health/ready` (`GET /health` alias deprecado)
- **Seguridad:** `POST /auth/login`, `GET /auth/me`, `GET/POST /auth/usuarios`, `PATCH /auth/usuarios/{usuario_id}/estado`, `POST /auth/solicitar-recuperacion`, `GET /auth/solicitudes-pendientes`, `POST /auth/solicitudes/{solicitud_id}/resolver`, `POST /auth/restablecer-clave`
- **Catálogo y balanza:** `GET/POST /productos`, `GET /productos/{producto_id}`, `GET /productos/escanear/{codigo}`, `PATCH /productos/{producto_id}`, `GET /productos/{producto_id}/historial-precios`, `GET/POST /categorias`, `PATCH /categorias/{categoria_id}`, `GET/POST /proveedores`, `PATCH /proveedores/{proveedor_id}`, `GET /medios-pago`, `PATCH /medios-pago/{medio_pago}` (`medio_pago` es el slug textual `^[A-Za-z0-9_]{2,20}$` devuelto por `GET /medios-pago`, no un ID numérico; se normaliza a minúsculas), `GET/POST /promociones`, `PATCH /promociones/{promocion_id}`, `GET/POST /ajustes-stock`
- **Clientes y cuenta corriente:** `GET/POST /clientes`, `GET/PATCH /clientes/{cliente_id}`, `GET /clientes/{cliente_id}/movimientos`, `POST /clientes/{cliente_id}/abonos`, `POST /clientes/{cliente_id}/devoluciones-saldo-favor`
- **Ventas:** `GET/POST /ventas`, `GET /ventas/{venta_id}`, `POST /ventas/{venta_id}/anular`
- **Compras y desposte:** `GET/POST /compras` (filtros `estado_pago` y `solo_vencidas`), `GET /compras/resumen-pagos`, `GET /compras/{compra_id}`, `POST /compras/{compra_id}/anular`, `POST /compras/{compra_id}/pagos`, `POST /compras/{compra_id}/pagos/{pago_id}/anular`, `GET/POST /compras/desposte`, `GET /compras/desposte/{lote_id}`
- **Caja, auditoría y BI:** `GET /caja/turnos`, `GET /caja/turnos/actual`, `POST /caja/turnos/abrir`, `POST /caja/turnos/{turno_id}/cerrar`, `GET/POST /caja/movimientos`, `POST /caja/movimientos/{movimiento_id}/anular`, `GET /auditoria`, `GET /bi/{slug_vista}` (`resumen-financiero`, `top-productos`, `top-productos-30d`, `cuentas-por-cobrar`, `balance-mensual`)

## Exportación de contrato OpenAPI (`openapi.json`)

Para regenerar el archivo de contrato listo para `openapi-typescript` en el repositorio del frontend (verificado también en CI):

```bash
APP_ENV=development uv run python -c '
import json
from pathlib import Path
from app.main import app
Path("openapi.json").write_text(
    json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n",
    encoding="utf-8",
)
'
```

## Calidad, tests y CI

```bash
uv run ruff check app/ tests/ scripts/
uv run mypy app/ tests/ scripts/
uv run pytest -v
```

Los tests de integración en `tests/test_db_integration.py` se ejecutan automáticamente en GitHub Actions (`.github/workflows/ci.yml`, que además ejecuta `scripts/migrate.py` dos veces consecutivas para validar idempotencia y checksums SHA-256, verifica la sincronía de `openapi.json` y el `docker build`). Para correrlos en local contra una base de pruebas descartable:

```bash
TEST_DATABASE_URL="postgresql://postgres:<password>@localhost:5432/gestion_comercial_test" uv run pytest -v
```

## Despliegue con Docker Compose

```bash
docker compose up -d --build
```

- **Exposición de red:** la API se publica únicamente en `127.0.0.1:8000` y PostgreSQL queda interno en la red de Docker (`5432/tcp` no publicado al host).
- **Dimensionamiento del pool:** con `--workers 2` y `DB_POOL_MIN_SIZE=2..DB_POOL_MAX_SIZE=10`, la API abre entre **4 y 20 conexiones totales** hacia PostgreSQL 16 (muy por debajo del límite típico `max_connections=100`). Si se escalan workers o réplicas, mantener `workers * DB_POOL_MAX_SIZE <= 80` o interponer un pooler (por ejemplo, PgBouncer).
- **Migraciones en bases existentes:** los scripts montados en `/docker-entrypoint-initdb.d/` corren solo al inicializar un volumen `postgres_data` vacío; al actualizar una base con datos reales, ejecutar `uv run python scripts/migrate.py` (usando `--baseline` una única vez si `schema.sql` y todas las migraciones actuales —`001`–`011`— se aplicaron previamente de forma manual).

## Documentación y trazabilidad

- [`CHANGELOG.md`](CHANGELOG.md) — historial de cambios siguiendo Keep a Changelog.
- [`docs/01_minuta_relevamiento_mvp.md`](docs/01_minuta_relevamiento_mvp.md) — relevamiento operativo y reglas de negocio (`RN-01` a `RN-07`).
- [`docs/02_historias_usuario_backlog.md`](docs/02_historias_usuario_backlog.md) — product backlog dividido por sprints (`HU-01` a `HU-12`).
- [`docs/03_arquitectura_datos_er.md`](docs/03_arquitectura_datos_er.md) — modelo entidad-relación normalizado en 3FN.
