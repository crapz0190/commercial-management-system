# Minuta de Relevamiento y Alcance del MVP — Sistema de Gestión Comercial Polirubro

**Fecha:** 13 de diciembre de 2026  
**Versión:** 1.5 (Actualizada con reglas comerciales v1.3 y hardening de producción)  
**Stack Tecnológico Definido:** PostgreSQL (Motor de Datos) + Python (Backend API REST) + Entorno Servidor GNU/Linux (Debian).  

---

## 1. Contexto Operativo y Arquitectura Física
* **Rubro:** Comercio polirubro con venta minorista y mayorista (Almacén, Bebidas, Lácteos, Fiambres, Carnicería, Verdulería, Golosinas).
* **Infraestructura:** 3 puestos de venta/administración (PCs) trabajando de forma concurrente y sincronizada contra una base de datos centralizada, 1 balanza comercial con emisión de código de barras, 1 terminal Posnet compartida, controlador fiscal existente (operación paralela) y 23 equipos de frío (18 heladeras exhibidoras, 3 exhibidoras de carne/fiambre, 2 freezers).
* **Usuarios y Roles (6 operadores totales):**
  * **Rol Administrador (3 Dueños):** Acceso total a costos, carga de facturas, módulo de desposte, actualización de precios, gastos operativos, anulaciones, reportes financieros y cuenta corriente.
  * **Rol Cajero / Mostrador (3 Empleados):** Acceso exclusivo a punto de venta (POS), consulta de precios/stock, registro de cobros y movimientos de cuenta corriente habilitados. Sin acceso a costos de compra, márgenes ni borrado/anulación de ventas sin autorización.

---

## 2. Reglas de Negocio Definidas

### RN-01: Identificación de Productos y Unidades de Medida
* **Productos estándar (Almacén/Bebidas/Embalados):** Identificación por código de barras del fabricante (`EAN-13`).
* **Productos sin código (Golosinas empaquetadas s/código, sueltos):** Asignación de código interno corto (`SKU` interno). Los caramelos sueltos se ingresan por peso (bolsa/kg) y se venden por fracción de peso o importe equivalente.
* **Productos pesables (Carnicería/Verdulería/Fiambres):** El backend debe interpretar (parsear) los códigos de barras dinámicos generados por la balanza para extraer el código `PLU` del artículo y el peso exacto (`NUMERIC(10,3)`).

### RN-02: Control Estricto de Stock
* **Prohibición de stock negativo:** El sistema bloqueará cualquier intento de venta de un producto cuya existencia actual sea menor a la cantidad solicitada (`stock_actual < cantidad`). Todo ingreso de mercadería debe registrarse antes de habilitar su venta.
* **Alertas de reposición:** Cada artículo tendrá un umbral `stock_minimo` configurado para alertar preventivamente antes del quiebre de stock.

### RN-03: Esquema de Precios, Promociones y Medios de Pago
* **Listas y Promociones:** Conviven precio unitario minorista, precio mayorista (por bulto/cajón o presentación específica) y promociones por volumen/combo (ej. *3x$X en bebidas*, *2kg de milanesa a $Y*).
* **Condición financiera de promociones (v1.3):** Las promociones por cantidad/combo y por porcentaje son válidas pagando en **Efectivo**, **Transferencia** o **Débito** (con descuentos vigentes de **15% / 10% / 10%** respectivamente sobre ítems elegibles sin promo). Si el cliente abona con Crédito (1 cuota) o QR, el sistema recalcula los ítems a precio de lista unitario. Los pagos mixtos prorratean el descuento sobre ítems elegibles.
* **Comisiones financieras:** El margen de ganancia base absorberá el costo financiero de tarjetas (Débito ~0.8% + IVA / Crédito 1 cuota ~1.8% + IVA) para eliminar recargos en mostrador y habilitar cobros con QR sin pérdida de margen.
* **Pagos combinados:** Permitidos en ventas a precio de lista (ej. Efectivo + Transferencia + Saldo Cuenta Corriente).

### RN-04: Módulo de Compras, Costos y Redondeo Comercial
* **Registro de Facturas (A, B, C):** Carga detallada por ítem incluyendo costo unitario, descuentos, percepciones e impuestos internos para calcular el costo real puesto en góndola.
* **Actualización masiva e individual:** Capacidad de recalcular precios por **Rubro/Categoría** o por **Proveedor**.
* **Flujo con confirmación previa (Human-in-the-loop):** Ante una variación de costos o ajuste porcentual, el sistema propone los nuevos precios de venta aplicando una regla de **redondeo comercial configurable** (ej. redondeo al múltiplo de `$50` superior: `$2.034,34` $\rightarrow$ `$2.050`) y muestra una vista previa comparativa para aprobación manual antes de impactar en caja.

### RN-05: Módulo de Desposte de Carnicería (Integración de Cortes)
* Basado en el esquema de prorrateo de merma y subsidio cruzado:
  * A partir del peso bruto facturado (ej. medias reses) y el peso total vendible obtenido tras el desposte, el sistema calcula el porcentaje de merma (hueso/grasa) y determina el **Costo Real por Kilo Limpio** (`Costo Total Lote / Kilos Limpios`).
  * Cada corte recibe un margen objetivo diferenciado (cortes premium subsidian cortes económicos/picada de alta rotación), aplicando luego el redondeo comercial para fijar el precio por kg y el precio referencia por pieza.

### RN-06: Cuenta Corriente (Fiados) y Saldos a Favor
* Reemplazo del registro manual en cuaderno mediante perfilamiento de clientes (`nivel_confianza`: habilitado para fiado, solo saldo a favor por devolución/vuelto, o bloqueado).
* Registro histórico de cada venta asociada al cliente para habilitar analítica de frecuencia y canasta de compra.

### RN-07: Control de Caja y Gastos Operativos
* Registro de apertura de caja por turno/terminal, desglose de ingresos por medio de pago (diferenciando efectivo de cobros vía Posnet único y transferencias) y registro de egresos/gastos operativos (fletes, insumos, servicios, energía de equipos de frío) separados del costo de mercadería.

---

## 3. Alcance del MVP (Qué entra en v1 vs. Qué queda para v2)

| Módulo | Incluido en MVP (Versión 1.0) | Fuera del MVP (Fase 2) |
| :--- | :--- | :--- |
| **Catálogo y Stock** | Alta de productos, lectura EAN-13 y códigos de balanza, stock mínimo, ajustes por merma. | Impresión de etiquetas de góndola personalizadas. |
| **Compras y Precios** | Carga de facturas A/B/C, cálculo de costo real, redondeo comercial y vista previa de precios. | Importación automática de facturas electrónicas vía XML/PDF. |
| **Carnicería** | Calculadora/registro de lotes de desposte con absorción de merma y márgenes por corte. | Trazabilidad sanitaria automática por tropa/senasa. |
| **Ventas y Caja** | POS multi-terminal (3 PCs), promos efectivo/transf., pagos mixtos, cierre de caja por medio de pago. | Integración directa por driver con controlador fiscal y Posnet. |
| **Clientes** | Cuenta corriente (fiados y saldos a favor) e historial de compras por cliente. | Sistema automático de puntos/fidelización por WhatsApp. |
| **Analítica (BI)** | Vistas SQL para tablero diario: Ganancia bruta del día, Top 50 productos más vendidos, Deuda total a cobrar, Balance Ingresos vs. Gastos/Compras. | Modelos predictivos de demanda con Machine Learning y liquidación formal de DDJJ IVA/IIBB. |