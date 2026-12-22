# Registro de Cambios (Changelog) — Sistema de Gestión Comercial Polirubro

Todos los cambios relevantes en la arquitectura, base de datos, lógica de negocio y analítica de este proyecto se documentan en este archivo siguiendo el formato [Keep a Changelog](https://keepachangelog.com/es-ES/1.0.0/).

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

## [1.7.0] - 2026-12-22
### Agregado
- **Migración `database/migrations/004_integridad_analitica.sql`:** trazabilidad de anulación en `ventas` y `compras` (`anulada_por`, `anulada_en`, `motivo_anulacion`), snapshots inmutables (`precio_lista_unitario` y `descuento_medio_pago` en `detalle_ventas`, `comision_pct_aplicada` en `pagos_venta` y `movimientos_caja`), baja lógica en `clientes` (`activo`) y `movimientos_caja` (`estado` y vínculo `movimiento_cuenta_id`), tipo `reversion_anulacion` en `movimientos_cuenta_cliente` y guarda `cantidad_ajuste <> 0` en `ajustes_stock`.
- **Vista BI `vw_top_productos_30d`:** ranking móvil de los últimos 30 días en hora local AR, expuesto en `GET /bi/top-productos-30d` y cubierto por `tests/test_db_integration.py`.

### Modificado
- **`anular_venta` y `registrar_venta`:** persistencia de snapshots de precio de lista, descuento por medio de pago y comisión bancaria; bloqueo de clientes inactivos; reversión automática de `cargo_fiado` y `uso_saldo_favor` con registro `reversion_anulacion`; auditoría de `turno_estaba_cerrado` y `cuenta_corriente_revertida`.
- **`anular_compra` y `registrar_lote_desposte`:** validación de compra origen activa en desposte; bloqueo de anulación de compras ya despostadas (`PURCHASE_HAS_DESPOSTE`); reversión segura de costos/precios usando `historial_precios` cuando no hubo cambios posteriores.
- **Vistas BI y arqueo de caja:** `cerrar_turno` y `vw_balance_ingresos_vs_egresos` filtran `movimientos_caja` por `estado = 'activa'`, las comisiones usan snapshots históricos (incluidos cobros de fiado), `vw_resumen_financiero_diario` separa descuentos de promoción, y `vw_top_50_productos`/`vw_cuentas_por_cobrar` suman `activo`, `margen_pct` y `ultima_venta`.
- **Versión de la API (`app/main.py`):** actualizada a `1.7.0`.

## [1.6.0] - 2026-12-22
### Agregado
- **Listados paginados y detalle de operaciones:** `GET /ventas`, `GET /ventas/{venta_id}`, `GET /compras`, `GET /compras/{compra_id}`, `GET /compras/desposte` y `GET /compras/desposte/{lote_id}`, con orden determinístico, filtros *SARGable* de fechas, RBAC por operador en ventas y ocultamiento de `costo_historico` en `modo_vista="cajero"`.
- **Anulación transaccional con auditoría:** `POST /ventas/{venta_id}/anular` y `POST /compras/{compra_id}/anular` (solo `AdminUser`), con bloqueo `FOR UPDATE` ordenado por `id`, reversión/descuento de `stock_actual`, validación de stock disponible en compras y registro en `logs_auditoria`.
- **Migración `database/migrations/003_listados_indices.sql`:** índices compuestos en `ventas`, `compras` y `lotes_desposte`, integrada también en `.github/workflows/ci.yml`.
- **Tests RBAC e integración PostgreSQL:** contratos de autorización para `/anular` en `tests/test_api_contracts.py` y pruebas reales de listados paginados y manejo de `NotFoundError` en `tests/test_db_integration.py`.

### Modificado
- **Versión de la API (`app/main.py`):** actualizada a `1.6.0`.

## [1.5.1] - 2026-12-22
### Corregido
- **Autorización y concurrencia en turnos (BOLA/IDOR):** `POST /ventas` ahora bloquea el turno con `FOR SHARE` y exige propiedad del operador (salvo `admin`); `POST /caja/turnos/{turno_id}/cerrar` también valida propiedad o rol `admin`.
- **Recuperación de clave y bajas (`app/services/auth_service.py`):** validación de existencia/estado del token y de `usuarios.activo` antes de ejecutar Argon2id; al dar de baja un operador se expiran y limpian (`token_hash = NULL`) sus solicitudes pendientes o aprobadas.
- **Catálogo (`app/routers/productos.py`):** los usuarios con rol `cajero` solo pueden listar productos activos (`solo_activos=True`).

### Modificado
- **Hardening HTTP y CORS (`app/main.py`, `app/config.py`):** versión `1.5.1`, deshabilitación de `/docs`, `/redoc` y `/openapi.json` en `production`, headers defensivos (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control: no-store` en `/auth/*`), bloqueo de `CORS_ORIGINS=["*"]` en `staging`/`production`, `expose_headers` para `X-Request-ID` y `X-Idempotent-Replay`, y `/health/ready` sin exponer `current_database()`.
- **Validaciones de entrada (`app/schemas/`):** formato `[A-Za-z0-9._-]{3,50}` en `CajeroCreateRequest.username` y rechazo de `producto_id` duplicado en `CompraCreate.items` y `LoteDesposteCreate.cortes`.
- **Dependencias de desarrollo (`pyproject.toml`, `uv.lock`):** reemplazo de `httpx` por `httpx2` para eliminar el `StarletteDeprecationWarning` en `TestClient`.

### Agregado
- **Tests RBAC y headers (`tests/test_api_contracts.py`):** 4 nuevos tests verificando `401` sin token en rutas privadas, `403` para `cajero` en endpoints `admin`, ocultamiento de costos en `modo_vista="cajero"` y `Cache-Control: no-store` en `/auth/*` (41 tests totales).

## [1.5.0] - 2026-12-21
### Agregado
- Migración de dependencias a `uv` + `pyproject.toml` + `uv.lock` (declarando `psycopg-pool`).
- Migración `001_prod_hardening.sql` (`token_version`, índices únicos parciales y case-insensitive, `CHECK` de rangos y 15 índices FK).
- Migración `002_idempotency_keys.sql` y soporte opcional de header `Idempotency-Key` en `POST /ventas` (`X-Idempotent-Replay: true`).
- Manejo global de errores RFC 9457 (`application/problem+json`), trazabilidad `X-Request-ID`, `app/core/dependencies.py` y probes `/health/live` y `/health/ready`.
- Suite `pytest` (unitarios, contratos HTTP, seguridad y tests de integración DB), GitHub Actions (`.github/workflows/ci.yml`), `Dockerfile`, `.dockerignore` y `docker-compose.yml`.

### Modificado
- Cálculo de precios en compras generales y desposte (HU-06) unificado a **margen sobre venta** (`Costo / (1 - m)`).
- Vistas analíticas BI (`database/views_analiticas.sql`) ajustadas a `America/Argentina/Buenos_Aires` y separando devengado vs. percibido.
- `app/core/security.py` sin fallback en texto plano, revocación JWT por `token_version` y mitigación de timing en login.
- Ocultamiento de costos/márgenes a cajeros (`admin` en `modo_vista="cajero"` incluido), validación de dígito verificador EAN-13 en balanza y cuadre fiscal en `CompraCreate`.
- Hashes Argon2id reales en `database/seeds/datos_prueba.sql` (solo desarrollo).

## [v1.5] - 2026-12-20

### Agregado

* **Módulo de Catálogo Multi-formato y Parseo de Balanza (`schemas/`, `services/`, `routers/`):**
  * **`app/schemas/productos.py`:** Contratos Pydantic v2 (`ProductoCreate`, `ProductoUpdate`, `ProductoResponse`, `LecturaEscaneoResponse`) con uso estricto de `Decimal` para precios/pesos y `@model_validator` exigiendo al menos un identificador (`codigo_barras` o `plu_balanza`) y alícuota de IVA válida (`0.00`, `10.50`, `21.00`).
  * **`app/services/productos_service.py`:** Lógica de búsqueda por `EAN-13`, código interno (`INT-xxx`) o `PLU`, parser de etiquetas de balanza (`20` para peso en gramos / `21` para importe) y registro automático en `historial_precios` al modificar costo o precio minorista.
  * **`app/routers/productos.py`:** Endpoints `GET /productos/escanear/{codigo}`, `GET /productos`, `POST /productos` y `PATCH /productos/{producto_id}` protegidos con las dependencias de `app/routers/auth.py` (`get_current_user` y `require_admin`) mediante `Annotated`.

### Modificado

* **`app/main.py`:** Registro del router `/productos` en la instancia principal de FastAPI.

### Próximo paso

* Sincronizar `docs/03_arquitectura_datos_er.md` con las columnas incorporadas en `v1.3`.
* Iniciar el módulo de **Ventas, Promociones y Descuentos por Medio de Pago** (`v1.3`) o **Compras y Desposte**.

---

## [v1.4] - 2026-12-19

### Agregado

* **Capa de acceso a datos con pool de conexiones (`app/database.py`):** Implementación del administrador de conexiones a PostgreSQL usando `psycopg` (v3) y `psycopg_pool`:
  * **Pool compartido (`ConnectionPool`):** Configurado con `min_size=2`, `max_size=10` y `row_factory=dict_row` para reutilizar conexiones entre las 3 terminales concurrentes (PC-1, PC-2, PC-3) sin abrir y cerrar sockets en cada petición HTTP.
  * **Transacciones seguras y automáticas (`get_db_cursor`):** Implementación mediante `@contextmanager` (tipado con `Generator[psycopg.Cursor, None, None]` según las convenciones estrictas de Pylance) y el bloque nativo `with conn.transaction():` para garantizar `COMMIT` automático ante éxito o `ROLLBACK` ante cualquier excepción.
  * **Control explícito de ciclo de vida (`open_pool` / `close_pool`):** Inicialización diferida (`open=False`) para conectar la apertura y el cierre ordenado del pool al *lifespan* de FastAPI.
* **Módulo de autenticación y seguridad en 4 capas (Seguridad v1.2):** Refactorización de la lógica de autenticación siguiendo el patrón de separación de responsabilidades (`core`, `schemas`, `services`, `routers`):
  * **`app/core/security.py`:** Hashing y verificación de contraseñas con **Argon2id** (`pwdlib[argon2]`), *hashing* SHA-256 para tokens de recuperación, generación y decodificación de tokens **JWT** (`PyJWT` usando `SecretStr.get_secret_value()` de `app/config.py`) y utilidad centralizada `registrar_auditoria`.
  * **`app/schemas/auth.py`:** Modelos Pydantic de validación de entrada (`LoginRequest`, `CajeroCreateRequest`, `EstadoUsuarioRequest`, `SolicitudRecuperacionRequest`, `ResolverSolicitudRequest` y `RestablecerClaveRequest`) con validación de correo (`EmailStr` / `email-validator`).
  * **`app/services/auth_service.py`:** Capa de negocio y consultas SQL para autenticación dual (username o email), soporte de cambio de vista (`admin` / `cajero`), alta de operadores, baja lógica (`activo = FALSE`), y flujo completo de recuperación de clave supervisada en 4 pasos con bloqueo transaccional (`FOR UPDATE`) y registro en `logs_auditoria`.
  * **`app/routers/auth.py`:** Endpoints HTTP finos bajo el prefijo `/auth` y dependencias modernas de FastAPI (`Annotated[..., Depends(...)]`) para `get_current_user` y `require_admin`.
* **Punto de entrada de la API (`app/main.py`):** Configuración principal de FastAPI con *lifespan* asíncrono (`open_pool` / `close_pool`), registro del router `/auth` y endpoint de verificación `GET /health` validando conectividad en tiempo real contra `gestion_comercial_db`.

### Modificado

* **Versión del backend (`app/main.py`):** Actualización de los metadatos de OpenAPI/Swagger UI y verificación de endpoints interactivos en `/docs` con autorización Bearer JWT.

### Próximo paso

* Sincronizar `docs/03_arquitectura_datos_er.md` documentando las columnas incorporadas en `v1.3`.
* Iniciar el módulo de **Catálogo y Productos** (`schemas/`, `services/` y `routers/` para gestión de stock, códigos `EAN-13`/`PLU` e historial de precios).

---

## \[v1.3\] - 2026-12-15

### Agregado

* **Descuentos porcentuales por medio de pago (`config_medios_pago`):** Incorporación de `porcentaje_descuento` (configurado inicialmente con 15% en efectivo y 10% en transferencia y débito) y habilitación de promociones para pagos con tarjeta de débito (`permite_promociones = TRUE`).
* **Protección de margen por artículo (`productos`):** Incorporación de la bandera booleana `aplica_descuento_medio_pago` (`DEFAULT TRUE`) para excluir productos de margen reducido o negativo (cigarrillos, cargas virtuales o cortes en oferta puntual) de los descuentos generales por medio de pago.
* **Trazabilidad financiera en pagos (`pagos_venta`):** Incorporación de `descuento_aplicado` para registrar el ahorro exacto otorgado en cada línea de pago y soportar cierres de caja con pagos mixtos proporcionales.
* **Configuración base del backend (`app/config.py` y `.env.example`):** Inicialización del paquete `app/` con validación de variables de entorno mediante `pydantic-settings` (`ROUNDING_MULTIPLE=50`, credenciales de PostgreSQL y parámetros `JWT`).
* **Datos sintéticos v1.3 (`database/seeds/datos_prueba.sql`):** Actualización de productos y ventas simuladas incorporando exclusión de descuento en carne picada y aplicación real de descuentos en efectivo (15%) y débito (10%).
* **Módulo de configuración centralizada (`app/config.py` y `app/__init__.py`):** Implementación de gestión de entorno basada en `pydantic-settings` siguiendo los estándares de producción de FastAPI y la metodología *Twelve-Factor App*:
  * **Tipado fuerte y validación temprana (*Fail-Fast*):** Conversión y verificación automática de variables de entorno (`DB_PORT`, `ROUNDING_MULTIPLE=50`, `JWT_EXPIRE_MINUTES`) al iniciar la aplicación.
  * **Protección de credenciales (`SecretStr`):** Enmascaramiento automático de `DB_PASSWORD` y `JWT_SECRET_KEY` para evitar filtraciones accidentales en logs o trazas de error.
  * **Blindaje de entorno (`@model_validator` y `@lru_cache`):** Bloqueo de arranque en producción (`APP_ENV=production`) si permanece configurada la clave JWT por defecto, e instanciación cacheada para optimizar rendimiento e inyección de dependencias en pruebas.


### Modificado

* **Regla de cálculo comercial en mostrador:** Definición del criterio de mayor beneficio automático para el cliente ($\min(\text{Precio Góndola con \% medio de pago}, \text{Precio Combo})$) sin acumulación de descuentos sobre promociones fijas.
* **Propiedad de esquema en PostgreSQL (`gestion_comercial_db`):** Reconstrucción limpia del esquema `public` bajo la propiedad directa del usuario de aplicación (`crapz`).

### Próximo paso

* Implementar el módulo de conexión a base de datos en Python (`app/database.py`) utilizando `psycopg` y `settings.database_url`.
* Sincronizar `docs/03_arquitectura_datos_er.md` documentando las columnas incorporadas en `v1.3`.

---

## \[v1.2\] - 2026-12-15

### Agregado

* **Flujo de seguridad con doble validación (`solicitudes_seguridad`):** Gestión de verificación de correo electrónico y solicitudes de recuperación de contraseña que requieren aprobación explícita de un administrador antes de generar tokens con expiración[cite: 9].
* **Auditoría forense (`logs_auditoria`):** Registro inmutable de acciones críticas (`ANULAR_VENTA`, `APROBAR_CLAVE`, `BAJA_CAJERO`, `AJUSTE_STOCK`, `SOBRESCRITURA_PRECIO`) con soporte `JSONB` para detalle flexible e IP de origen[cite: 9].
* **Optimización de índices:** Creación de índice parcial (`idx_solicitudes_pendientes`) para consultas instantáneas de aprobaciones en espera e índice descendente (`idx_auditoria_fecha`) para lectura rápida de eventos recientes[cite: 9].
* **Datos sintéticos v1.2 (`database/seeds/datos_prueba.sql`):** Actualización de usuarios con trazabilidad de alta, solicitud pendiente de ejemplo y evento inicial de auditoría[cite: 9].

### Modificado

* **Tabla `usuarios`:** Incorporación de `email` único obligatorio, `creado_por` (auto-referencia al administrador que dio de alta el perfil), `email_verificado` y `ultimo_acceso`, manteniendo baja lógica (`activo = FALSE`) para preservar integridad referencial[cite: 9].

---

## \[v1.1\] - 2026-12-14

### Agregado

* **Caja negra de precios (`historial_precios`):** Registro histórico de variaciones de costo y precio minorista/mayorista por factura, ajuste manual o actualización masiva por rubro/proveedor para permitir reversiones seguras ante errores de carga[cite: 9].
* **Vistas analíticas BI (`database/views_analiticas.sql`):**
  * `vw_resumen_financiero_diario`: Cálculo de facturación, costo histórico, ganancia bruta, comisiones bancarias de Posnet y ganancia neta operativa[cite: 9].
  * `vw_top_50_productos`: Ranking por volumen/kilos vendidos, margen generado y alertas de reposición (`stock_actual <= stock_minimo`)[cite: 9].
  * `vw_cuentas_por_cobrar`: Estado consolidado de deuda y crédito disponible por cliente[cite: 9].
  * `vw_balance_ingresos_vs_egresos`: Flujo neto mensual cruzando ventas, compras activas y gastos operativos (incluyendo mantenimiento/energía de equipos de frío)[cite: 9].

### Modificado

* **Tabla `compras`:** Incorporación de control de estado (`activa`, `anulada`), `anulada_por` y `motivo_anulacion` para revertir facturas mal cargadas sin eliminar registros históricos[cite: 9].

---

## \[v1.0\] - 2026-12-13

### Agregado

* **Documentación funcional y ágil:**
  * `docs/01_minuta_relevamiento_mvp.md`: Relevamiento operativo (3 terminales concurrentes, 6 operadores, balanza PLU, Posnet único, 23 equipos de frío) y definición de reglas de negocio (`RN-01` a `RN-07`)[cite: 9].
  * `docs/02_historias_usuario_backlog.md`: Product Backlog dividido en 4 Sprints (`HU-01` a `HU-12`)[cite: 9].
  * `docs/03_arquitectura_datos_er.md`: Modelo Entidad-Relación normalizado en Tercera Forma Normal (3FN)[cite: 9].
* **Esquema base (`database/schema.sql`):** Estructura inicial para catálogo multi-formato (`EAN-13`, internos, `PLU`), promociones desacopladas exclusivas para efectivo/transferencia, compras fiscales (`A`, `B`, `C`, `X`), desposte de carnicería con absorción automática de merma, cuenta corriente y arqueo de caja multi-terminal[cite: 9].
