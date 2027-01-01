# Registro de Cambios (Changelog) — Sistema de Gestión Comercial Polirubro

Todos los cambios relevantes en la arquitectura, base de datos, lógica de negocio y analítica de este proyecto se documentan en este archivo siguiendo el formato [Keep a Changelog](https://keepachangelog.com/es-ES/1.0.0/).

---

## [Sin publicar]

---

## [1.10.0] - 2027-01-01

### Agregado

- **Alcance de promociones por lista y medios de pago (`database/migrations/005_promociones_lista_y_medios.sql`):**
  - Columna `promociones.aplica_tipo_precio` (`DEFAULT 'ambos'`) con constraint `chk_promociones_aplica_tipo_precio`, tabla `promocion_medios_pago`, índice `idx_promocion_medios_pago_medio` y backfill idempotente desde `config_medios_pago`.
- **Vencimientos y libro mayor de pagos parciales en compras (`database/migrations/006_compras_pagos_parciales.sql`):**
  - Columna opcional `compras.fecha_vencimiento` (`DATE`) con constraint `chk_compras_fecha_vencimiento` (`fecha_vencimiento IS NULL OR fecha_vencimiento >= fecha_compra`).
  - Tabla `pagos_compra` con clave foránea `ON DELETE RESTRICT` hacia `compras(id)`, baja lógica (`estado`: `activo`/`anulado`), trazabilidad de anulación (`anulado_por`, `anulado_en`, `motivo_anulacion`) y checks `chk_pagos_compra_medio_pago`, `chk_pagos_compra_monto`, `chk_pagos_compra_estado` y `chk_pagos_compra_estado_anulacion`.
  - Cinco índices nuevos: `idx_pagos_compra_compra_activos`, `idx_pagos_compra_compra_fecha`, `idx_pagos_compra_fecha_activos`, `idx_pagos_compra_usuario` e `idx_compras_vencimiento_activas`.
- **API y lógica de negocio de pagos de compras (`app/schemas/compras.py`, `app/services/compras_service.py`, `app/routers/compras.py`):**
  - Nuevos endpoints protegidos para rol/vista `admin`: `GET /compras/resumen-pagos`, `POST /compras/{compra_id}/pagos` y `POST /compras/{compra_id}/pagos/{pago_id}/anular`.
  - Soporte de `pago_inicial` opcional al registrar compras y filtros `estado_pago` (`pendiente`, `parcial`, `pagada`) y `solo_vencidas` en `GET /compras`.
  - Cálculo de `estado_pago` (`pendiente`, `parcial`, `pagada`, `no_aplica`), `monto_pagado`, `saldo_pendiente` y `esta_vencida` en respuestas de compras.
  - Bloqueos `FOR UPDATE` sobre `compras` y `pagos_compra`, rechazo de sobrepagos (`PAYMENT_EXCEEDS_BALANCE`), pagos sobre compras pagadas o anuladas (`PURCHASE_ALREADY_PAID`, `PURCHASE_VOIDED`), doble anulación (`PURCHASE_PAYMENT_ALREADY_VOIDED`) y anulación de compras con pagos activos (`PURCHASE_HAS_ACTIVE_PAYMENTS`).
- **Tests (`tests/test_compras_pagos.py`, `tests/test_db_integration.py`):**
  - 11 tests unitarios y de contrato HTTP que cubren OpenAPI, RBAC (`401`/`403`), validaciones Pydantic, bordes de `_calcular_estado_pago`, ciclo completo de pagos parciales/anulación/bloqueos y filtros SQL de `listar_compras`.
  - 2 tests de integración PostgreSQL para la migración `006`: `test_migracion_006_columnas_constraints_e_indices` y `test_pagos_compra_checks_y_fk_restrict`.
- **Lógica de pricing y herencia de márgenes por categoría (`database/migrations/007_pricing_herencia_categorias.sql`, `app/services/pricing_service.py`):**
  - Migración `007` idempotente: `productos.margen_objetivo_pct` pasa a ser nulable (`DEFAULT NULL`) para heredar el margen de su categoría, incorpora `productos.auto_actualizar_precio` (`BOOLEAN NOT NULL DEFAULT TRUE`) y crea el índice parcial `idx_productos_categoria_herencia`. `database/schema.sql` permanece congelado en el baseline v1.3.
  - Nuevo servicio centralizado `app/services/pricing_service.py` con `calcular_precio_venta_margen`, `redondear_multiplo` y resolución/evaluación de márgenes en cascada.
  - Actualización de `app/schemas/productos.py` y `app/services/compras_service.py` para exponer los nuevos campos y consultar `categoria_margen_default_pct` mediante `JOIN categorias` con `FOR UPDATE OF p`.
- **Restricción de rango en categorías (`database/migrations/008_categorias_margen_default_check.sql`):**
  - Migración `008` idempotente que agrega `chk_categorias_margen_default_rango` (`margen_default_pct > -100 AND margen_default_pct < 100`), alineando `categorias` con el resguardo ya existente en `productos`.
- **Tests (`tests/test_pricing_service.py`, `tests/test_db_integration.py`):**
  - Tests unitarios del servicio de pricing y actualización de `tests/test_negocio_unitario.py`, `tests/test_api_contracts.py` y `tests/test_compras_pagos.py` al nuevo contrato.
  - Nuevos tests de integración PostgreSQL: `test_migracion_007_pricing_herencia_categorias` y `test_migracion_008_categorias_margen_check` (18/18 tests DB en verde).

### Cambiado

- **CI (`.github/workflows/ci.yml`):** reemplazo de los `psql` directos por dos ejecuciones consecutivas de `uv run python scripts/migrate.py` para aplicar el esquema (`schema.sql` + `001`–`008` + `views_analiticas.sql`) y validar idempotencia y checksums SHA-256 en cada corrida, configurando `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER` y `DB_PASSWORD` (sin `PGPASSWORD`).
- **Contrato OpenAPI (`openapi.json`):** regenerado y sincronizado con los nuevos endpoints de compras/pagos parciales y los esquemas de productos y herencia de márgenes.
- **Documentación (`README.md`, `CHANGELOG.md`):** actualización del listado de migraciones (`001`–`008`), reglas de negocio de pagos parciales y pricing/herencia, endpoints de compras, uso del runner en CI y nota operativa de `limpiar_idempotency_keys_expiradas` (`open_pool()` / `close_pool()` y lotes de hasta 1000 filas).
- **Versión de la API:** elevada a `1.10.0` en `app/main.py`, `pyproject.toml`, `uv.lock` y `README.md`.
- **Variables de entorno (`README.md`):** documentada `AUTO_PRICE_ALLOW_DECREASE` (default `false` en `app/config.py`).

---

## [1.9.0] - 2026-12-27

### Agregado

- **Rehidratación de sesión y lectura de producto por ID:** `GET /auth/me` (con `Cache-Control: no-store` para restaurar sesión, `rol` y `modo_vista`) y `GET /productos/{producto_id}` (con filtrado de costos e inactivos según rol y vista).
- **Runner idempotente de migraciones (`scripts/migrate.py`):** aplica `schema.sql` en bases vacías y migraciones pendientes (`001`–`004` y futuras) registradas en `schema_migrations` con checksum SHA-256, recrea `views_analiticas.sql` manejando su transacción propia e incluye `--baseline` para bases existentes.
- **Contrato OpenAPI y utilidades compartidas (`app/core/openapi.py`, `app/schemas/errors.py`, `app/core/dates.py`):** esquema reutilizable `ProblemDetails` (RFC 9457) para respuestas `422` y helpers de respuestas de error y zona horaria AR.
- **Exportación de contrato:** archivo `openapi.json` base generado desde la aplicación para integración con `openapi-typescript`.
- **Cobertura de tests de contrato e integración:**
  - Contrato, `401` y `Cache-Control: no-store` en `GET /auth/me`.
  - Contrato, `401`, `422` y filtrado de costos/inactivos según `rol` y `modo_vista` en `GET /productos/{producto_id}`.
  - Validación de slug (`^[A-Za-z0-9_]{2,20}$`), `401`, `422` y normalización a minúsculas en `PATCH /medios-pago/{medio_pago}`.
  - Verificación de esquema de migración `004_integridad_analitica.sql` y contratos `v1.8.0`.

### Cambiado

- **Versión de la API:** elevada a `1.9.0` en `app/main.py`, `pyproject.toml`, `uv.lock` y `README.md`.
- **Configuración inicial de medios de pago (`config_medios_pago`):** `porcentaje_descuento` inicial ajustado a `0.00` (el valor vigente queda editable vía `PATCH /medios-pago/{medio_pago}`).
- **Hardening y consistencia en `app/`:** consolidación de contratos OpenAPI, manejo de errores RFC 9457 y fechas AR en routers, schemas y servicios.
- **Documentación de `PATCH /medios-pago/{medio_pago}`:** aclarado en OpenAPI y `README.md` que `{medio_pago}` es un slug textual (no un ID numérico).
- **CI (`.github/workflows/ci.yml`):** pipeline de verificaciones de backend actualizado.

### Corregido

- **Tests de detalle de venta (`tests/test_api_contracts.py`):** mock de `fake_detalle` actualizado con `precio_lista_unitario` y `comision_pct_aplicada` requeridos tras la migración `004_integridad_analitica.sql`.

---

## [1.8.0] - 2026-12-22

### Agregado

- **Catálogo extra (`catalogo_extra`):** `GET/POST/PATCH` para `/categorias`, `/proveedores` (solo Admin), `/promociones` (`cantidad_mismo_producto` y `descuento_porcentaje`) y `/medios-pago` (oculta `comision_bancaria_pct` y `dias_acreditacion` fuera de rol/modo `admin`).
- **Clientes y cuenta corriente (`clientes`):** `GET/POST/PATCH` en `/clientes`, historial paginado en `/clientes/{cliente_id}/movimientos` y cobro de fiado en `POST /clientes/{cliente_id}/abonos` (impacta `movimientos_cuenta_cliente`, `movimientos_caja` con snapshot de comisión y auditoría en la misma transacción).
- **Operación y auditoría (`operacion`):** `GET/POST /ajustes-stock`, `GET /productos/{producto_id}/historial-precios` y `GET /auditoria` (solo Admin, `ip_origen::text`).
- **Caja ampliada (`caja_bi`):** `GET /caja/turnos/actual`, `GET /caja/turnos`, `GET/POST /caja/movimientos` (`retiro_dueno` solo Admin) y `POST /caja/movimientos/{movimiento_id}/anular` (revierte `clientes.saldo_actual` con `reversion_anulacion` si anula un `cobro_fiado`).
- **Tests de contrato (`tests/test_v180_contracts.py`):** verificación de rutas OpenAPI, protección `401`/`403` y validaciones Pydantic.

### Cambiado

- Versión de la API elevada a `1.8.0` en `app/main.py` con registro de los tres routers nuevos.
- Parámetros `Query()` en `caja_bi.py`, `clientes.py` y `operacion.py` migrados a `Annotated[..., Query()] = None` para cumplir Ruff `B008`.

### Fuera de alcance (sin migraciones SQL)

- `combo_productos` en promociones y `saldo_favor_devolucion` en movimientos de caja.

---

## [1.7.0] - 2026-12-22

### Agregado

- **Migración `database/migrations/004_integridad_analitica.sql`:** trazabilidad de anulación en `ventas` y `compras` (`anulada_por`, `anulada_en`, `motivo_anulacion`), snapshots inmutables (`precio_lista_unitario` y `descuento_medio_pago` en `detalle_ventas`, `comision_pct_aplicada` en `pagos_venta` y `movimientos_caja`), baja lógica en `clientes` (`activo`) y `movimientos_caja` (`estado` y vínculo `movimiento_cuenta_id`), tipo `reversion_anulacion` en `movimientos_cuenta_cliente` y guarda `cantidad_ajuste <> 0` en `ajustes_stock`.
- **Vista BI `vw_top_productos_30d`:** ranking móvil de los últimos 30 días en hora local AR, expuesto en `GET /bi/top-productos-30d` y cubierto por `tests/test_db_integration.py`.

### Cambiado

- **`anular_venta` y `registrar_venta`:** persistencia de snapshots de precio de lista, descuento por medio de pago y comisión bancaria; bloqueo de clientes inactivos; reversión automática de `cargo_fiado` y `uso_saldo_favor` con registro `reversion_anulacion`; auditoría de `turno_estaba_cerrado` y `cuenta_corriente_revertida`.
- **`anular_compra` y `registrar_lote_desposte`:** validación de compra origen activa en desposte; bloqueo de anulación de compras ya despostadas (`PURCHASE_HAS_DESPOSTE`); reversión segura de costos/precios usando `historial_precios` cuando no hubo cambios posteriores.
- **Vistas BI y arqueo de caja:** `cerrar_turno` y `vw_balance_ingresos_vs_egresos` filtran `movimientos_caja` por `estado = 'activa'`, las comisiones usan snapshots históricos (incluidos cobros de fiado), `vw_resumen_financiero_diario` separa descuentos de promoción, y `vw_top_50_productos`/`vw_cuentas_por_cobrar` suman `activo`, `margen_pct` y `ultima_venta`.
- **Versión de la API (`app/main.py`):** actualizada a `1.7.0`.

---

## [1.6.0] - 2026-12-22

### Agregado

- **Listados paginados y detalle de operaciones:** `GET /ventas`, `GET /ventas/{venta_id}`, `GET /compras`, `GET /compras/{compra_id}`, `GET /compras/desposte` y `GET /compras/desposte/{lote_id}`, con orden determinístico, filtros _SARGable_ de fechas, RBAC por operador en ventas y ocultamiento de `costo_historico` en `modo_vista="cajero"`.
- **Anulación transaccional con auditoría:** `POST /ventas/{venta_id}/anular` y `POST /compras/{compra_id}/anular` (solo `AdminUser`), con bloqueo `FOR UPDATE` ordenado por `id`, reversión/descuento de `stock_actual`, validación de stock disponible en compras y registro en `logs_auditoria`.
- **Migración `database/migrations/003_listados_indices.sql`:** índices compuestos en `ventas`, `compras` y `lotes_desposte`, integrada también en `.github/workflows/ci.yml`.
- **Tests RBAC e integración PostgreSQL:** contratos de autorización para `/anular` en `tests/test_api_contracts.py` y pruebas reales de listados paginados y manejo de `NotFoundError` en `tests/test_db_integration.py`.

### Cambiado

- **Versión de la API (`app/main.py`):** actualizada a `1.6.0`.

---

## [1.5.1] - 2026-12-22

### Corregido

- **Autorización y concurrencia en turnos (BOLA/IDOR):** `POST /ventas` ahora bloquea el turno con `FOR SHARE` y exige propiedad del operador (salvo `admin`); `POST /caja/turnos/{turno_id}/cerrar` también valida propiedad o rol `admin`.
- **Recuperación de clave y bajas (`app/services/auth_service.py`):** validación de existencia/estado del token y de `usuarios.activo` antes de ejecutar Argon2id; al dar de baja un operador se expiran y limpian (`token_hash = NULL`) sus solicitudes pendientes o aprobadas.
- **Catálogo (`app/routers/productos.py`):** los usuarios con rol `cajero` solo pueden listar productos activos (`solo_activos=True`).

### Cambiado

- **Hardening HTTP y CORS (`app/main.py`, `app/config.py`):** versión `1.5.1`, deshabilitación de `/docs`, `/redoc` y `/openapi.json` en `production`, headers defensivos (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store` en `/auth/*`), bloqueo de `CORS_ORIGINS=["*"]` en `staging`/`production`, `expose_headers` para `X-Request-ID` y `X-Idempotent-Replay`, y `/health/ready` sin exponer `current_database()`.
- **Validaciones de entrada (`app/schemas/`):** formato `[A-Za-z0-9._-]{3,50}` en `CajeroCreateRequest.username` y rechazo de `producto_id` duplicado en `CompraCreate.items` y `LoteDesposteCreate.cortes`.
- **Dependencias de desarrollo (`pyproject.toml`, `uv.lock`):** reemplazo de `httpx` por `httpx2` para eliminar el `StarletteDeprecationWarning` en `TestClient`.

### Agregado

- **Tests RBAC y headers (`tests/test_api_contracts.py`):** 4 nuevos tests verificando `401` sin token en rutas privadas, `403` para `cajero` en endpoints `admin`, ocultamiento de costos en `modo_vista="cajero"` y `Cache-Control: no-store` en `/auth/*` (41 tests totales).

---

## [1.5.0] - 2026-12-21

### Agregado

- Migración de dependencias a `uv` + `pyproject.toml` + `uv.lock` (declarando `psycopg-pool`).
- Migración `001_prod_hardening.sql` (`token_version`, índices únicos parciales y case-insensitive, `CHECK` de rangos y 15 índices FK).
- Migración `002_idempotency_keys.sql` y soporte opcional de header `Idempotency-Key` en `POST /ventas` (`X-Idempotent-Replay: true`).
- Manejo global de errores RFC 9457 (`application/problem+json`), trazabilidad `X-Request-ID`, `app/core/dependencies.py` y probes `/health/live` y `/health/ready`.
- Suite `pytest` (unitarios, contratos HTTP, seguridad y tests de integración DB), GitHub Actions (`.github/workflows/ci.yml`), `Dockerfile`, `.dockerignore` y `docker-compose.yml`.

### Cambiado

- Cálculo de precios en compras generales y desposte (HU-06) unificado a **margen sobre venta** (`Costo / (1 - m)`).
- Vistas analíticas BI (`database/views_analiticas.sql`) ajustadas a `America/Argentina/Buenos_Aires` y separando devengado vs. percibido.
- `app/core/security.py` sin fallback en texto plano, revocación JWT por `token_version` y mitigación de timing en login.
- Ocultamiento de costos/márgenes a cajeros (`admin` en `modo_vista="cajero"` incluido), validación de dígito verificador EAN-13 en balanza y cuadre fiscal en `CompraCreate`.
- Hashes Argon2id reales en `database/seeds/datos_prueba.sql` (solo desarrollo).

---

## [v1.5] - 2026-12-20

_(Etiqueta histórica previa a la adopción de SemVer en `[1.5.0]`.)_

### Agregado

- **Módulo de Catálogo Multi-formato y Parseo de Balanza (`schemas/`, `services/`, `routers/`):**
  - **`app/schemas/productos.py`:** Contratos Pydantic v2 (`ProductoCreate`, `ProductoUpdate`, `ProductoResponse`, `LecturaEscaneoResponse`) con uso estricto de `Decimal` para precios/pesos y `@model_validator` exigiendo al menos un identificador (`codigo_barras` o `plu_balanza`) y alícuota de IVA válida (`0.00`, `10.50`, `21.00`).
  - **`app/services/productos_service.py`:** Lógica de búsqueda por `EAN-13`, código interno (`INT-xxx`) o `PLU`, parser de etiquetas de balanza (`20` para peso en gramos / `21` para importe) y registro automático en `historial_precios` al modificar costo o precio minorista.
  - **`app/routers/productos.py`:** Endpoints `GET /productos/escanear/{codigo}`, `GET /productos`, `POST /productos` y `PATCH /productos/{producto_id}` protegidos con las dependencias de `app/routers/auth.py` (`get_current_user` y `require_admin`) mediante `Annotated`.

### Cambiado

- **`app/main.py`:** Registro del router `/productos` en la instancia principal de FastAPI.

---

## [1.4.0] - 2026-12-19

### Agregado

- **Capa de acceso a datos con pool de conexiones (`app/database.py`):** Implementación del administrador de conexiones a PostgreSQL usando `psycopg` (v3) y `psycopg_pool`:
  - **Pool compartido (`ConnectionPool`):** Configurado con `min_size=2`, `max_size=10` y `row_factory=dict_row` para reutilizar conexiones entre las 3 terminales concurrentes (PC-1, PC-2, PC-3) sin abrir y cerrar sockets en cada petición HTTP.
  - **Transacciones seguras y automáticas (`get_db_cursor`):** Implementación mediante `@contextmanager` (tipado con `Generator[psycopg.Cursor, None, None]` según las convenciones estrictas de Pylance) y el bloque nativo `with conn.transaction():` para garantizar `COMMIT` automático ante éxito o `ROLLBACK` ante cualquier excepción.
  - **Control explícito de ciclo de vida (`open_pool` / `close_pool`):** Inicialización diferida (`open=False`) para conectar la apertura y el cierre ordenado del pool al _lifespan_ de FastAPI.
- **Módulo de autenticación y seguridad en 4 capas (Seguridad v1.2):** Refactorización siguiendo el patrón de separación de responsabilidades (`core`, `schemas`, `services`, `routers`):
  - **`app/core/security.py`:** Hashing y verificación de contraseñas con **Argon2id** (`pwdlib[argon2]`), _hashing_ SHA-256 para tokens de recuperación, generación y decodificación de tokens **JWT** (`PyJWT` usando `SecretStr.get_secret_value()` de `app/config.py`) y utilidad centralizada `registrar_auditoria`.
  - **`app/schemas/auth.py`:** Modelos Pydantic de validación de entrada (`LoginRequest`, `CajeroCreateRequest`, `EstadoUsuarioRequest`, `SolicitudRecuperacionRequest`, `ResolverSolicitudRequest` y `RestablecerClaveRequest`) con validación de correo (`EmailStr` / `email-validator`).
  - **`app/services/auth_service.py`:** Capa de negocio y consultas SQL para autenticación dual (username o email), soporte de cambio de vista (`admin` / `cajero`), alta de operadores, baja lógica (`activo = FALSE`), y flujo completo de recuperación de clave supervisada en 4 pasos con bloqueo transaccional (`FOR UPDATE`) y registro en `logs_auditoria`.
  - **`app/routers/auth.py`:** Endpoints HTTP finos bajo el prefijo `/auth` y dependencias modernas de FastAPI (`Annotated[..., Depends(...)]`) para `get_current_user` y `require_admin`.
- **Punto de entrada de la API (`app/main.py`):** Configuración principal de FastAPI con _lifespan_ asíncrono (`open_pool` / `close_pool`), registro del router `/auth` y endpoint de verificación `GET /health` validando conectividad en tiempo real contra `gestion_comercial_db`.

### Cambiado

- **Versión del backend (`app/main.py`):** Actualización de los metadatos de OpenAPI/Swagger UI y verificación de endpoints interactivos en `/docs` con autorización Bearer JWT.

---

## [1.3.0] - 2026-12-15

### Agregado

- **Descuentos porcentuales por medio de pago (`config_medios_pago`):** Incorporación de `porcentaje_descuento` (configurado inicialmente con 15% en efectivo y 10% en transferencia y débito) y habilitación de promociones para pagos con tarjeta de débito (`permite_promociones = TRUE`).
- **Protección de margen por artículo (`productos`):** Incorporación de la bandera booleana `aplica_descuento_medio_pago` (`DEFAULT TRUE`) para excluir productos de margen reducido o negativo (cigarrillos, cargas virtuales o cortes en oferta puntual) de los descuentos generales por medio de pago.
- **Trazabilidad financiera en pagos (`pagos_venta`):** Incorporación de `descuento_aplicado` para registrar el ahorro exacto otorgado en cada línea de pago y soportar cierres de caja con pagos mixtos proporcionales.
- **Configuración centralizada (`app/config.py`, `app/__init__.py` y `.env.example`):** Gestión de entorno con `pydantic-settings` siguiendo _Twelve-Factor App_:
  - **Tipado fuerte y validación temprana (_Fail-Fast_):** Conversión y verificación automática de variables (`DB_PORT`, `ROUNDING_MULTIPLE=50`, `JWT_EXPIRE_MINUTES`) al iniciar la aplicación.
  - **Protección de credenciales (`SecretStr`):** Enmascaramiento automático de `DB_PASSWORD` y `JWT_SECRET_KEY` para evitar filtraciones accidentales en logs o trazas de error.
  - **Blindaje de entorno (`@model_validator` y `@lru_cache`):** Bloqueo de arranque en producción (`APP_ENV=production`) si permanece configurada la clave JWT por defecto, e instanciación cacheada para rendimiento e inyección de dependencias en pruebas.
- **Datos sintéticos v1.3 (`database/seeds/datos_prueba.sql`):** Actualización de productos y ventas simuladas incorporando exclusión de descuento en carne picada y aplicación real de descuentos en efectivo (15%) y débito (10%).

### Cambiado

- **Regla de cálculo comercial en mostrador:** Definición del criterio de mayor beneficio automático para el cliente ($\min(\text{Precio Góndola con \% medio de pago}, \text{Precio Combo})$) sin acumulación de descuentos sobre promociones fijas.
- **Propiedad de esquema en PostgreSQL (`gestion_comercial_db`):** Reconstrucción limpia del esquema `public` bajo la propiedad directa del usuario de aplicación (`crapz`).

---

## [1.2.0] - 2026-12-15

### Agregado

- **Flujo de seguridad con doble validación (`solicitudes_seguridad`):** Gestión de verificación de correo electrónico y solicitudes de recuperación de contraseña que requieren aprobación explícita de un administrador antes de generar tokens con expiración.
- **Auditoría forense (`logs_auditoria`):** Registro inmutable de acciones críticas (`ANULAR_VENTA`, `APROBAR_CLAVE`, `BAJA_CAJERO`, `AJUSTE_STOCK`, `SOBRESCRITURA_PRECIO`) con soporte `JSONB` para detalle flexible e IP de origen.
- **Optimización de índices:** Creación de índice parcial (`idx_solicitudes_pendientes`) para consultas instantáneas de aprobaciones en espera e índice descendente (`idx_auditoria_fecha`) para lectura rápida de eventos recientes.
- **Datos sintéticos v1.2 (`database/seeds/datos_prueba.sql`):** Actualización de usuarios con trazabilidad de alta, solicitud pendiente de ejemplo y evento inicial de auditoría.

### Cambiado

- **Tabla `usuarios`:** Incorporación de `email` único obligatorio, `creado_por` (auto-referencia al administrador que dio de alta el perfil), `email_verificado` y `ultimo_acceso`, manteniendo baja lógica (`activo = FALSE`) para preservar integridad referencial.

---

## [1.1.0] - 2026-12-14

### Agregado

- **Caja negra de precios (`historial_precios`):** Registro histórico de variaciones de costo y precio minorista/mayorista por factura, ajuste manual o actualización masiva por rubro/proveedor para permitir reversiones seguras ante errores de carga.
- **Vistas analíticas BI (`database/views_analiticas.sql`):**
  - `vw_resumen_financiero_diario`: Cálculo de facturación, costo histórico, ganancia bruta, comisiones bancarias de Posnet y ganancia neta operativa.
  - `vw_top_50_productos`: Ranking por volumen/kilos vendidos, margen generado y alertas de reposición (`stock_actual <= stock_minimo`).
  - `vw_cuentas_por_cobrar`: Estado consolidado de deuda y crédito disponible por cliente.
  - `vw_balance_ingresos_vs_egresos`: Flujo neto mensual cruzando ventas, compras activas y gastos operativos (incluyendo mantenimiento/energía de equipos de frío).

### Cambiado

- **Tabla `compras`:** Incorporación de control de estado (`activa`, `anulada`), `anulada_por` y `motivo_anulacion` para revertir facturas mal cargadas sin eliminar registros históricos.

---

## [1.0.0] - 2026-12-13

### Agregado

- **Documentación funcional y ágil:**
  - `docs/01_minuta_relevamiento_mvp.md`: Relevamiento operativo (3 terminales concurrentes, 6 operadores, balanza PLU, Posnet único, 23 equipos de frío) y definición de reglas de negocio (`RN-01` a `RN-07`).
  - `docs/02_historias_usuario_backlog.md`: Product Backlog dividido en 4 Sprints (`HU-01` a `HU-12`).
  - `docs/03_arquitectura_datos_er.md`: Modelo Entidad-Relación normalizado en Tercera Forma Normal (3FN).
- **Esquema base (`database/schema.sql`):** Estructura inicial para catálogo multi-formato (`EAN-13`, internos, `PLU`), promociones desacopladas exclusivas para efectivo/transferencia, compras fiscales (`A`, `B`, `C`, `X`), desposte de carnicería con absorción automática de merma, cuenta corriente y arqueo de caja multi-terminal.
