# Sistema de Gestión Comercial Polirubro (MVP v1.5)

Backend y arquitectura de datos para la gestión integral de un comercio polirubro (almacén, bebidas, carnicería con desposte, verdulería, fiambres y cuenta corriente), diseñado para operar en red local con múltiples cajas concurrentes, despliegue web seguro y analítica de negocio (BI).

## Stack Tecnológico
* **Base de Datos:** PostgreSQL 15+ (22 tablas relacionales, vistas analíticas BI y auditoría inmutable)
* **Backend:** Python 3 / FastAPI (API REST con autenticación Argon2id y JWT)
* **Infraestructura:** GNU/Linux (Debian 13)

## Arquitectura y Estructura del Proyecto
* `database/schema.sql`: Esquema relacional completo (`v1.3`) con integridad referencial, desposte autocalculado y trazabilidad de precios.
* `database/seeds/datos_prueba.sql`: Set de datos sintéticos para validación funcional y simulación operativa.
* `database/views_analiticas.sql`: Vistas SQL para tablero diario (rentabilidad neta post-comisiones, Top 50 productos, cuentas por cobrar y flujos de caja).
* `app/`: API REST en FastAPI con arquitectura en capas (`core`, `schemas`, `services`, `routers`), pool `psycopg_pool`, seguridad Argon2id/JWT y módulo de catálogo multi-formato con parser de etiquetas de balanza (`EAN-13` prefijo `20`/`21`).

## Documentación del Proyecto
* [01 - Minuta de Relevamiento y Alcance del MVP](docs/01_minuta_relevamiento_mvp.md)
* [02 - Product Backlog e Historias de Usuario](docs/02_historias_usuario_backlog.md)
* [03 - Arquitectura de Datos y Modelo Entidad-Relacional](docs/03_arquitectura_datos_er.md)
* [04 - Arquitectura de Seguridad y Control de Acceso (v1.2)](docs/04_arquitectura_seguridad_mvp.md)
