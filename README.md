# Sistema de Gestión Comercial (Backend API v1.9.0)

Backend API REST multi-terminal desarrollado con **FastAPI** y **PostgreSQL 15+** para la gestión operativa de un comercio polirubro (almacén, bebidas, carnicería/desposte, verdulería, fiambrería, cuentas corrientes y analítica BI).

## Stack principal

- **Runtime:** Python 3.13+, FastAPI, Uvicorn, Pydantic v2 (`pydantic-settings`)
- **Base de datos:** PostgreSQL 15+ (16 en CI y Docker) vía `psycopg` v3 + `psycopg-pool`
- **Seguridad:** Argon2id (`pwdlib`), JWT (`PyJWT`) con revocación por `token_version` y auditoría en `logs_auditoria`
- **Tooling y calidad:** `uv` (`pyproject.toml` + `uv.lock`), `ruff`, `mypy`, `pytest`, GitHub Actions y Docker

## Puesta en marcha local con `uv`

```bash
uv sync
cp .env.example .env  # Completar DB_PASSWORD y JWT_SECRET_KEY (>= 32 chars en staging/production)
```

### Orden de inicialización de PostgreSQL

```bash
psql -d gestion_comercial_db -v ON_ERROR_STOP=1 -f database/schema.sql
psql -d gestion_comercial_db -v ON_ERROR_STOP=1 -f database/migrations/001_prod_hardening.sql
psql -d gestion_comercial_db -v ON_ERROR_STOP=1 -f database/migrations/002_idempotency_keys.sql
psql -d gestion_comercial_db -v ON_ERROR_STOP=1 -f database/migrations/003_listados_indices.sql
psql -d gestion_comercial_db -v ON_ERROR_STOP=1 -f database/migrations/004_integridad_analitica.sql
psql -d gestion_comercial_db -v ON_ERROR_STOP=1 -f database/views_analiticas.sql
# Opcional (solo desarrollo local):
psql -d gestion_comercial_db -v ON_ERROR_STOP=1 -f database/seeds/datos_prueba.sql
```

### Levantar el servidor

```bash
uv run uvicorn app.main:app --reload
```

Documentación interactiva disponible en `http://127.0.0.1:8000/docs`.

## Variables de entorno clave (`.env`)

| Variable                                                              | Uso                                           | Default                                                       |
| :-------------------------------------------------------------------- | :-------------------------------------------- | :------------------------------------------------------------ |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`             | Conexión PostgreSQL                           | `localhost`, `5432`, `gestion_comercial_db`, `postgres`, `""` |
| `DB_POOL_MIN_SIZE`, `DB_POOL_MAX_SIZE`, `DB_POOL_TIMEOUT`             | Configuración del pool                        | `2`, `10`, `10.0`                                             |
| `DB_CONNECT_TIMEOUT`, `DB_LOCK_TIMEOUT_MS`, `DB_STATEMENT_TIMEOUT_MS` | Timeouts de red y consultas                   | `5`, `5000`, `15000`                                          |
| `APP_ENV`                                                             | `development`, `staging` o `production`       | `development`                                                 |
| `ROUNDING_MULTIPLE`                                                   | Múltiplo de redondeo comercial al alza        | `50`                                                          |
| `BALANZA_IMPORTE_EN_CENTAVOS`                                         | Interpreta etiquetas prefijo `21` en centavos | `false`                                                       |
| `CORS_ORIGINS`                                                        | Lista JSON de orígenes permitidos             | `[]`                                                          |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES`               | Firma y vigencia JWT                          | clave dev, `HS256`, `30`                                      |

## Reglas de negocio y arquitectura

- **Margen sobre venta (HU-06):** tanto compras generales como desposte calculan el precio sugerido con `(Costo / (1 - m)) * (1 + IVA)` redondeado al alza según `ROUNDING_MULTIPLE`, con resguardo estricto `-100 < m < 100`.
- **Promociones y medios de pago (v1.3):** tarjeta de débito habilitada para promociones y descuentos vigentes de `15%` / `10%` / `10%`; pagos mixtos prorrateados sobre ítems elegibles.
- **Balanza EAN-13:** decodifica prefijos `20` (peso) y `21` (importe) validando longitud y dígito verificador módulo 10.
- **Seguridad y permisos:** sin fallback de claves en texto plano; el rol `cajero` (y `admin` en `modo_vista="cajero"`) no recibe `costo_unitario_actual` ni `margen_objetivo_pct`; cambios de clave o bajas incrementan `token_version` para invalidar tokens activos.
- **Idempotencia en ventas:** `POST /ventas` acepta el header opcional `Idempotency-Key` (8–128 caracteres `[A-Za-z0-9._-]`). Reintentos idénticos devuelven la venta original con `X-Idempotent-Replay: true`; reutilizar la clave con otro payload responde `409 Conflict`.
- **Observabilidad y errores:** respuestas de error estandarizadas en **RFC 9457** (`application/problem+json`) con header y campo `trace_id` (`X-Request-ID`).

## Endpoints principales

- **Sistema:** `GET /health/live`, `GET /health/ready` (`GET /health` alias deprecado)
- **Seguridad:** `POST /auth/login`, `GET/POST /auth/usuarios`, `PATCH /auth/usuarios/{usuario_id}/estado`, `POST /auth/solicitar-recuperacion`, `GET /auth/solicitudes-pendientes`, `POST /auth/solicitudes/{solicitud_id}/resolver`, `POST /auth/restablecer-clave`
- **Catálogo y balanza:** `GET/POST /productos`, `GET /productos/escanear/{codigo}`, `PATCH /productos/{producto_id}`, `GET /productos/{producto_id}/historial-precios`, `GET/POST /categorias`, `PATCH /categorias/{categoria_id}`, `GET/POST /proveedores`, `PATCH /proveedores/{proveedor_id}`, `GET /medios-pago`, `PATCH /medios-pago/{medio_pago}` (`medio_pago` es el slug textual `^[A-Za-z0-9_]{2,20}$` devuelto por `GET /medios-pago`, no un ID numérico; se normaliza a minúsculas), `GET/POST /promociones`, `PATCH /promociones/{promocion_id}`, `GET/POST /ajustes-stock`

- **Clientes y cuenta corriente:** `GET/POST /clientes`, `GET/PATCH /clientes/{cliente_id}`, `GET /clientes/{cliente_id}/movimientos`, `POST /clientes/{cliente_id}/abonos`
- **Ventas:** `GET/POST /ventas`, `GET /ventas/{venta_id}`, `POST /ventas/{venta_id}/anular`
- **Compras y desposte:** `GET/POST /compras`, `GET /compras/{compra_id}`, `POST /compras/{compra_id}/anular`, `GET/POST /compras/desposte`, `GET /compras/desposte/{lote_id}`
- **Caja, auditoría y BI:** `GET /caja/turnos`, `GET /caja/turnos/actual`, `POST /caja/turnos/abrir`, `POST /caja/turnos/{turno_id}/cerrar`, `GET/POST /caja/movimientos`, `POST /caja/movimientos/{movimiento_id}/anular`, `GET /auditoria`, `GET /bi/{slug_vista}` (`resumen-financiero`, `top-productos`, `top-productos-30d`, `cuentas-por-cobrar`, `balance-mensual`)

## Calidad, tests y CI

```bash
uv run ruff check app/ tests/
uv run mypy app/ tests/
uv run pytest -v
```

Los tests de integración en `tests/test_db_integration.py` se ejecutan automáticamente en GitHub Actions (`.github/workflows/ci.yml`) o localmente si se define `TEST_DATABASE_URL` apuntando a una base de pruebas descartable.

## Despliegue con Docker Compose

```bash
docker compose up -d --build
```

La API se publica únicamente en `127.0.0.1:8000`. Los scripts montados en `/docker-entrypoint-initdb.d/` se ejecutan solo al inicializar un volumen `postgres_data` vacío; en bases existentes, aplicar cada migración nueva manualmente con `psql -v ON_ERROR_STOP=1 -f ...`.
