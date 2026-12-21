# Product Backlog e Historias de Usuario — Sistema de Gestión Comercial

**Documento base:** `01_minuta_relevamiento_mvp.md`  
**Roles del Sistema:**  
* `Admin (Dueño)`: 3 usuarios con acceso total (costos, compras, desposte, precios, reportes, anulaciones).  
* `Cajero (Mostrador)`: 3 usuarios operando en 3 PCs concurrentes (ventas, cobros, consulta de stock/precios, fiados habilitados).  

---

## Sprint 1: Cimientos, Seguridad y Catálogo Multi-formato
*Objetivo: Tener la base de datos operativa, control de acceso por rol y carga completa de productos (almacén, sueltos y balanza).*

### HU-01: Autenticación y Control de Roles
* **Historia:** **Como** Dueño, **quiero** iniciar sesión con mi usuario y rol asignado, **para** proteger la información de costos, márgenes y anulaciones frente a los operadores de mostrador.
* **Criterios de Aceptación:**
  * Existen dos roles estrictos: `admin` y `cajero`.
  * Un `cajero` no puede consultar endpoints de costos de compra, márgenes ni modificar precios de venta.
  * Cada operación queda auditada con el `usuario_id` y `terminal_id` (PC 1, PC 2 o PC 3).

### HU-02: Gestión de Productos (EAN-13, Internos y Pesables)
* **Historia:** **Como** Dueño, **quiero** dar de alta productos indicando su código (de barras, interno o PLU de balanza), rubro, proveedor, unidad de medida y stock mínimo, **para** unificar todo el inventario del polirubro.
* **Criterios de Aceptación:**
  * Soporta códigos `EAN-13`, códigos internos cortos (ej. golosinas sin código) y códigos `PLU` vinculados a balanza.
  * La unidad de medida admite enteros (unidades/bultos) y decimales `NUMERIC(10,3)` (kilos/gramos para carnicería, verdulería, fiambres y caramelos sueltos).
  * El sistema impide duplicar un mismo código de barras o PLU activo.

### HU-03: Configuración de Listas de Precios y Promociones
* **Historia:** **Como** Dueño, **quiero** definir precio minorista, precio mayorista (por bulto/cajón) y reglas de promoción por cantidad (ej. 3x$X o 2kg a $Y), **para** automatizar el cobro en mostrador.
* **Criterios de Aceptación:**
  * Cada promoción especifica `producto_id`, `cantidad_activacion` y `precio_promocional`.
  * El sistema permite activar o desactivar promociones sin borrar el historial.

---

## Sprint 2: Compras Fiscales, Desposte de Carnicería y Redondeo Comercial
*Objetivo: Delegar al sistema el cálculo de costos reales, merma de media res y actualización segura de precios con vista previa.*

### HU-04: Carga de Facturas de Compra (A, B, C) y Previsualización de Precios
* **Historia:** **Como** Dueño, **quiero** cargar los ítems de una factura de proveedor (costo unitario, descuentos, percepciones e impuestos internos) y que el sistema calcule los nuevos precios sugeridos con redondeo comercial antes de guardar, **para** mantener mis márgenes actualizados sin errores manuales.
* **Criterios de Aceptación:**
  * Calcula el **costo real unitario** prorrateando impuestos no recuperables (IVA en Facturas B/C, impuestos internos) y descuentos.
  * Aplica el `% margen objetivo` y la regla de **redondeo comercial configurable** (ej. múltiplo de `$50` superior: `$2.034,34` $\rightarrow$ `$2.050`).
  * **Flujo Human-in-the-loop:** Antes de confirmar el impacto en góndola, devuelve una vista previa (`Costo Anterior vs. Nuevo | Precio Actual vs. Sugerido`) permitiendo editar o aprobar cada precio.
  * Actualiza el `stock_actual` sumando las cantidades ingresadas.

### HU-05: Actualización Masiva de Precios por Rubro o Proveedor
* **Historia:** **Como** Dueño, **quiero** aplicar un aumento porcentual masivo filtrando por Rubro (ej. Galletitas, Lácteos) o por Proveedor, **para** reaccionar rápido ante listas nuevas sin cargar una compra.
* **Criterios de Aceptación:**
  * Permite seleccionar filtro (`categoria_id` o `proveedor_id`) y porcentaje de ajuste.
  * Aplica automáticamente el redondeo comercial y exige confirmación previa antes de persistir cambios.

### HU-06: Módulo de Desposte de Media Res (Integración de Cortes)
* **Historia:** **Como** Dueño, **quiero** registrar el peso bruto comprado de medias reses y el peso limpio obtenido por corte tras el desposte, **para** que el sistema absorba la merma (hueso/grasa) y calcule el precio por kilo y por pieza según el margen de cada corte.
* **Criterios de Aceptación:**
  * Calcula automáticamente `Merma (kg) = Peso Factura - Total Kilos Limpios` y `Costo Real / kg Limpio = Costo Total Lote / Total Kilos Limpios`.
  * Aplica la fórmula de **margen sobre venta** `(Costo Real / (1 - m)) * (1 + IVA)` con resguardo estricto `-100 < m < 100` (unificada tanto en desposte como en compras generales), diferenciando cortes premium, intermedios y económicos/picada, más redondeo comercial.
  * Suma los kilos obtenidos al `stock_actual` de cada corte de carnicería.

---

## Sprint 3: Punto de Venta (POS) Concurrente, Promociones y Cuenta Corriente
*Objetivo: Operar las 3 cajas en simultáneo sin choque de stock, aplicando reglas de pago y reemplazando el cuaderno de fiados.*

### HU-07: Registro de Ventas y Bloqueo Estricto de Stock Cero
* **Historia:** **Como** Cajero, **quiero** escanear productos estándar o etiquetas de balanza y que el sistema valide el stock en tiempo real entre las 3 computadoras, **para** evitar vender mercadería inexistente.
* **Criterios de Aceptación:**
  * El backend decodifica el string de la balanza extrayendo el `PLU` y el peso exacto en kilogramos.
  * Si `stock_actual < cantidad_solicitada`, el sistema **bloquea la venta** y exige registrar primero el ingreso de stock.
  * Usa transacciones SQL atómicas (`COMMIT`/`ROLLBACK`) con bloqueo `ORDER BY id ASC FOR UPDATE` para evitar deadlocks y condiciones de carrera entre las 3 cajas.
  * Soporta header opcional `Idempotency-Key` (`X-Idempotent-Replay: true`) para evitar ventas duplicadas ante reintentos de red.
  * Guarda el `costo_historico` en `detalle_ventas` al momento de cobrar.

### HU-08: Validación de Medios de Pago, Pagos Mixtos y Regla de Promociones
* **Historia:** **Como** Cajero, **quiero** cobrar una venta combinando medios de pago (ej. Efectivo + Transferencia) y que el sistema valide si corresponde aplicar precios promocionales, **para** evitar errores de cobro en el mostrador.
* **Criterios de Aceptación:**
  * **Reglas v1.3:** Las promociones aplican pagando con `Efectivo`, `Transferencia` o `Débito` (descuentos de `15%` / `10%` / `10%` sobre ítems elegibles sin promoción). En pagos mixtos, el descuento se prorratea sobre las líneas elegibles.
  * Si el cliente abona con `Crédito (1 cuota)` o `QR`, los ítems en promoción se recalculan a precio de lista unitario.

### HU-09: Gestión de Cuenta Corriente (Fiados y Saldos a Favor)
* **Historia:** **Como** Cajero o Dueño, **quiero** asociar un cliente de confianza a una venta para registrar un saldo pendiente de pago (fiado/vuelto faltante) o un saldo a favor por devolución, **para** eliminar el cuaderno manual y llevar historial por persona.
* **Criterios de Aceptación:**
  * Solo clientes con estado `habilitado_fiado` pueden cerrar una venta con saldo deudor.
  * Registra abonos parciales o totales de deuda actualizando el balance del cliente en tiempo real.
  * Toda venta vinculada a un `cliente_id` queda disponible para análisis de frecuencia y canasta de productos.

---

## Sprint 4: Control de Caja, Alertas de Stock y Tablero Analítico (BI)
*Objetivo: Cerrar el día con arqueo exacto por medio de pago (cruzando el Posnet único) y entregar los 4 indicadores clave de negocio.*

### HU-10: Apertura, Egresos Operativos y Cierre de Caja por Medio de Pago
* **Historia:** **Como** Dueño, **quiero** registrar el monto inicial de cambio, los gastos operativos sacados de caja (fletes, insumos, servicios) y obtener el cierre discriminado por medio de pago, **para** cuadrar el efectivo físico y el lote del Posnet único.
* **Criterios de Aceptación:**
  * Separa los gastos operativos de la compra de mercadería.
  * El reporte de cierre muestra totales exactos por `Efectivo`, `Transferencia`, `Débito`, `Crédito`, `QR` y `Cuenta Corriente` por terminal y consolidado global.

### HU-11: Alertas Preventivas de Reposición y Ajuste de Mermas
* **Historia:** **Como** Dueño, **quiero** consultar una lista de productos cuyo stock actual igualó o perforó su stock mínimo, y registrar bajas por merma/vencimiento (verdulería/carnicería), **para** hacer pedidos a tiempo y mantener el inventario limpio.
* **Criterios de Aceptación:**
  * Vista filtrada donde `stock_actual <= stock_minimo` ordenada por rotación.
  * Módulo de `ajustes_stock` que descuenta mercadería dañada/vencida sin contabilizarla como venta ni ingreso de caja.

### HU-12: Tablero de Cierre Diario (Vistas SQL para Analítica de Negocio)
* **Historia:** **Como** Dueño y Analista de Datos, **quiero** consultar al cierre de la jornada los 4 indicadores principales del negocio mediante vistas SQL optimizadas, **para** evaluar la rentabilidad real y planificar compras.
* **Criterios de Aceptación:**
  * **Indicador 1 (Ganancia Bruta del Día):** `SUM((precio_aplicado - costo_historico) * cantidad)` de ventas completadas.
  * **Indicador 2 (Top 50 Productos Más Vendidos):** Ranking por unidades/kilos vendidos y facturación generada en un rango de fechas.
  * **Indicador 3 (Cuentas por Cobrar):** Listado de clientes deudores con saldo pendiente total y antigüedad de deuda.
  * **Indicador 4 (Balance Ingresos vs. Egresos):** Comparativa de ingresos netos frente a compras a proveedores + gastos operativos (incluyendo mantenimiento/energía de los 23 equipos de frío).