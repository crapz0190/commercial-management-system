# Arquitectura de Datos y Modelo Entidad-Relación (DER) — v1.0 MVP

**Proyecto:** Sistema de Gestión Comercial Polirubro (`commercial-management-system`)  
**Motor de Base de Datos:** PostgreSQL 15+  
**Script Fuente:** `database/schema.sql`  
**Fecha:** 13 de diciembre de 2026  

---

## 1. Visión General de la Arquitectura
El modelo relacional está normalizado hasta la **Tercera Forma Normal (3FN)** y consta de **19 tablas** diseñadas para soportar:
1. **Concurrencia multi-terminal:** Operación simultánea de 3 puestos de venta (`PC-1`, `PC-2`, `PC-3`) y 6 usuarios (`3 admin`, `3 cajero`) sin condiciones de carrera en el inventario.
2. **Integridad financiera y operativa:** Reglas de negocio blindadas directamente en el motor mediante restricciones `CHECK`, llaves foráneas (`FOREIGN KEY`) y columnas calculadas (`GENERATED ALWAYS AS`).
3. **Preparación para Analítica de Datos (BI):** Conservación de valores históricos (`costo_historico`, vigencia de promociones, movimientos de cuenta corriente) para alimentar vistas SQL, Power BI y modelos predictivos sin alterar los datos transaccionales.

---

## 2. Dominios Funcionales y Diccionario de Tablas (19 Tablas)

### Dominio A: Seguridad y Control de Acceso
* **`usuarios`**: Almacena los credenciales (`password_hash`) y roles estrictos (`admin` para dueños con acceso a costos/desposte/anulaciones; `cajero` para operadores de mostrador).

### Dominio B: Catálogo Multi-formato y Promociones Flexibles
* **`categorias`**: Rubros comerciales (Carnicería, Bebidas, Almacén, Lácteos, Verdulería, Golosinas) con su `% de margen por defecto`.
* **`proveedores`**: Registro de distribuidores y frigoríficos (`cuit`, `razon_social`).
* **`productos`**: Tabla maestra unificada que soporta:
  * Identificación por código fabricante (`codigo_barras`), código interno corto (`INT-xxx` para sueltos/sin código) y código de balanza (`plu_balanza`).
  * Cantidades enteras y fraccionables hasta el gramo (`NUMERIC(12,3)`).
  * Blindaje físico contra ventas sin existencias mediante `CHECK (stock_actual >= 0)`.
* **`promociones` y `detalle_promociones`**: Diseño desacoplado (cabecera + detalle) que soporta promociones por cantidad variable (`2x`, `3x`, `4x`, `2kg`), combos cruzados entre distintos artículos, vigencia temporal (`fecha_inicio`, `fecha_fin`) y restricción financiera (`solo_efectivo_transferencia`).

### Dominio C: Compras Fiscales, Ajustes y Desposte de Carnicería
* **`compras` y `detalle_compras`**: Registro de comprobantes (`A`, `B`, `C`, `X`) prorrateando descuentos globales, percepciones de IVA/IIBB e impuestos internos para calcular el `costo_real_calculado` puesto en góndola.
* **`ajustes_stock`**: Trazabilidad de bajas fuera de venta (`merma_vencimiento`, `desposte_hueso_grasa`, `rotura`, `conteo_fisico`).
* **`lotes_desposte` y `detalle_desposte`**: Implementación relacional del esquema de integración de cortes de media res:
  * Calcula automáticamente en motor `merma_kg` (`peso_bruto_factura_kg - peso_limpio_vendible_kg`) y `costo_real_kg_limpio` (`costo_total_lote / peso_limpio_vendible_kg`).
  * Soporta márgenes diferenciados por corte (subsidio cruzado entre cortes premium y económicos/picada) y confirmación previa de precios redondeados.

### Dominio D: Configuración Financiera, Clientes y Cuenta Corriente
* **`config_medios_pago`**: Parametrización de medios aceptados (`efectivo`, `transferencia`, `debito`, `credito_1_cuota`, `qr`, `cuenta_corriente`, `saldo_a_favor`), sus comisiones bancarias (`0.97%` débito/QR, `2.18%` crédito 1 cuota), días de acreditación y habilitación para promociones.
* **`clientes` y `movimientos_cuenta_cliente`**: Reemplazo del cuaderno manual mediante perfiles de confianza (`habilitado_fiado`, `solo_saldo_favor`, `bloqueado`), límite de crédito y libro mayor cronológico (`cargo_fiado`, `abono_pago`, `saldo_favor_devolucion`, `uso_saldo_favor`).

### Dominio E: Punto de Venta (POS), Pagos Mixtos y Control de Caja
* **`turnos_caja`**: Control de apertura y cierre por terminal (`PC-1`, `PC-2`, `PC-3`) y operador.
* **`ventas` y `detalle_ventas`**: Registro transaccional de operaciones minoristas/mayoristas. Almacena `costo_historico` y `promocion_id` en cada línea para preservar la rentabilidad exacta del momento de la venta.
* **`pagos_venta`**: Permite dividir el cobro de una misma venta en múltiples medios de pago e incluye `referencia_posnet` para conciliar el cierre del Posnet único del local.
* **`movimientos_caja`**: Registro de egresos operativos (`gasto_operativo` categorizado como `Energia_Frio`, `Flete`, `Insumos`, `Impuestos`), retiros de socios y cobros de cuenta corriente.

---

## 3. Diagrama de Relaciones Principales (Texto)

```text
[categorias] 1 ───< N [productos] N >─── 1 [proveedores]
                         │  │  │
       ┌─────────────────┘  │  └─────────────────┐
       ▼                    ▼                    ▼
[detalle_promociones] [detalle_compras]   [detalle_desposte]
       │                    │                    │
       ▼                    ▼                    ▼
  [promociones]         [compras]         [lotes_desposte]

[turnos_caja] 1 ───< N [ventas] N >─── 1 [clientes]
                          │  │               │
         ┌────────────────┘  └───────┐       ▼
         ▼                           ▼  [movimientos_cuenta_cliente]
  [detalle_ventas]            [pagos_venta] ──> [config_medios_pago]