# Arquitectura de Seguridad y Control de Acceso — MVP v1.2

**Proyecto:** Sistema de Gestión Comercial Polirubro (`commercial-management-system`)  
**Alcance:** Operación local multi-terminal (`PC-1`, `PC-2`, `PC-3`) y despliegue web seguro  
**Fecha:** 14 de diciembre de 2026  

---

## 1. Propósito del Documento
Este documento asienta las incorporaciones de seguridad, trazabilidad y gobernanza implementadas en la versión `v1.2` del esquema relacional (`database/schema.sql`), diseñadas para proteger la integridad financiera del comercio frente a errores operativos, fraudes internos o accesos no autorizados tras su publicación en internet.

---

## 2. Resumen de Incorporaciones en Base de Datos (v1.2)

### A. Jerarquía de Operadores y Despliegue Web (`usuarios`)
* **Identificación Dual (`username` + `email`):** Permite ingreso ágil mediante nombre de usuario corto en las cajas del mostrador y autenticación por correo electrónico verificado (`email_verificado`) desde cualquier navegador externo.
* **Gobernanza Jerárquica (`creado_por`):** Existe un único usuario Administrador raíz (`creado_por = NULL`) con facultad exclusiva para dar de alta nuevos cajeros o socios administradores a medida que el negocio escale. No existe autorregistro público.
* **Baja Lógica (`activo` / Soft Delete):** Los empleados dados de baja se desactivan (`activo = FALSE`), bloqueando inmediatamente su acceso sin eliminar su historial de ventas, cierres de caja o movimientos previos.
* **Cambio de Contexto de Vista:** Un usuario con rol `admin` puede operar en modo vista `cajero` cuando atiende el mostrador para ocultar costos y márgenes frente a clientes sin necesidad de mantener dos cuentas separadas.

### B. Recuperación de Contraseña Supervisada (`solicitudes_seguridad`)
* **Flujo con Aprobación Previa:** Cuando un operador de caja olvida su contraseña, el sistema registra una solicitud en estado `pendiente_aprobacion` (`token_hash = NULL`) y notifica al Administrador.
* **Emisión Controlada de Token:** El token temporal de restablecimiento (de un solo uso y vencimiento corto) se genera únicamente cuando un `admin` aprueba explícitamente la solicitud (`aprobado_por`), impidiendo que un tercero o un empleado fuera de turno restablezca credenciales sin autorización.
* **Índice Parcial Optimizado:** `idx_solicitudes_pendientes` indexa exclusivamente las solicitudes pendientes para garantizar alertas instantáneas sin sobrecargar la base de datos.

### C. Auditoría Inmutable de Acciones Críticas (`logs_auditoria`)
* **Caja Negra Operativa:** Registra automáticamente cada evento sensible (anulación de tickets, aprobación de claves, baja de cajeros, cambios manuales de precio o ajustes de inventario), almacenando `usuario_id`, `terminal_id`, `ip_origen` y el estado previo/posterior en formato `JSONB`.
* **Inmutabilidad:** El rol de aplicación en PostgreSQL tiene permisos restringidos (`INSERT` y `SELECT` únicamente sobre `logs_auditoria`), prohibiendo modificaciones o borrados incluso desde la API.

---

## 3. Estándares de Seguridad en Aplicación e Infraestructura (Backend & Linux)

1. **Criptografía de Credenciales:** Contraseñas almacenadas exclusivamente mediante **Argon2id** (estándar OWASP).
2. **Sesiones Revocables y Rate Limiting:** Uso de tokens JWT de vida corta (15–30 min) con verificación de estado activo y limitación de intentos fallidos en `/auth/login` para mitigar ataques de fuerza bruta.
3. **Principio de Mínimo Privilegio en PostgreSQL:** La API FastAPI se conecta mediante un rol dedicado (`app_polirubro_user`) sin privilegios de superusuario ni permisos de `DROP`/`TRUNCATE`.
4. **Endurecimiento del Servidor Debian 13 y Respaldos 3-2-1:**
   * Firewall `ufw` restringido a la subred local del comercio y SSH únicamente por llaves criptográficas.
   * Exposición web externa mediante proxy inverso con certificados TLS/HTTPS automáticos (Caddy o Cloudflare Tunnel).
   * Tareas programadas (`cron`) ejecutando `pg_dump` nocturno comprimido, cifrado y replicado fuera del servidor físico.
