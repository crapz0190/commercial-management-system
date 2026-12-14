-- ============================================================================
-- VISTAS ANALÍTICAS (BI) — TABLERO DE CIERRE DIARIO (v1.1)
-- Archivo: database/views_analiticas.sql
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- VISTA 1: Ganancia Bruta y Neta Diaria (Descontando comisiones del Posnet)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_resumen_financiero_diario AS
WITH metricas_ventas AS (
    SELECT
        DATE(v.fecha_hora) AS fecha,
        COUNT(DISTINCT v.id) AS cantidad_tickets,
        SUM(dv.subtotal) AS facturacion_bruta,
        SUM(dv.costo_historico * dv.cantidad) AS costo_mercaderia_vendida,
        SUM(dv.subtotal - (dv.costo_historico * dv.cantidad)) AS ganancia_bruta
    FROM ventas v
    JOIN detalle_ventas dv ON v.id = dv.venta_id
    WHERE v.estado = 'completada'
    GROUP BY DATE(v.fecha_hora)
),
comisiones_dia AS (
    SELECT
        DATE(v.fecha_hora) AS fecha,
        SUM(ROUND(pv.monto * (cmp.comision_bancaria_pct / 100.0), 2)) AS costo_comisiones_posnet
    FROM ventas v
    JOIN pagos_venta pv ON v.id = pv.venta_id
    JOIN config_medios_pago cmp ON pv.medio_pago = cmp.medio_pago
    WHERE v.estado = 'completada'
    GROUP BY DATE(v.fecha_hora)
)
SELECT
    mv.fecha,
    mv.cantidad_tickets,
    mv.facturacion_bruta,
    ROUND(mv.costo_mercaderia_vendida, 2) AS costo_mercaderia_vendida,
    ROUND(mv.ganancia_bruta, 2) AS ganancia_bruta,
    COALESCE(cd.costo_comisiones_posnet, 0.00) AS costo_comisiones_posnet,
    ROUND(mv.ganancia_bruta - COALESCE(cd.costo_comisiones_posnet, 0.00), 2) AS ganancia_neta_operativa
FROM metricas_ventas mv
LEFT JOIN comisiones_dia cd ON mv.fecha = cd.fecha
ORDER BY mv.fecha DESC;

-- ----------------------------------------------------------------------------
-- VISTA 2: Top 50 Productos Más Vendidos (Ranking por volumen y margen)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_top_50_productos AS
SELECT
    p.id AS producto_id,
    COALESCE(p.codigo_barras, 'PLU-' || p.plu_balanza) AS codigo,
    p.nombre AS producto,
    c.nombre AS rubro,
    p.tipo_unidad,
    SUM(dv.cantidad) AS total_unidades_o_kg_vendidos,
    SUM(dv.subtotal) AS facturacion_total,
    ROUND(SUM(dv.subtotal - (dv.costo_historico * dv.cantidad)), 2) AS margen_total_generado,
    p.stock_actual,
    CASE WHEN p.stock_actual <= p.stock_minimo THEN 'REPONER URGENTE' ELSE 'OK' END AS estado_stock
FROM detalle_ventas dv
JOIN ventas v ON dv.venta_id = v.id
JOIN productos p ON dv.producto_id = p.id
JOIN categorias c ON p.categoria_id = c.id
WHERE v.estado = 'completada'
GROUP BY p.id, p.codigo_barras, p.plu_balanza, p.nombre, c.nombre, p.tipo_unidad, p.stock_actual, p.stock_minimo
ORDER BY total_unidades_o_kg_vendidos DESC, facturacion_total DESC
LIMIT 50;

-- ----------------------------------------------------------------------------
-- VISTA 3: Cuentas por Cobrar (Deudores de Cuenta Corriente / Fiados)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_cuentas_por_cobrar AS
SELECT
    c.id AS cliente_id,
    c.nombre,
    c.apodo_referencia,
    c.telefono,
    c.nivel_confianza,
    c.saldo_actual AS deuda_pendiente,
    c.limite_credito,
    (c.limite_credito - c.saldo_actual) AS credito_disponible,
    MAX(mcc.fecha_hora) AS ultimo_movimiento
FROM clientes c
LEFT JOIN movimientos_cuenta_cliente mcc ON c.id = mcc.cliente_id
WHERE c.saldo_actual > 0
GROUP BY c.id, c.nombre, c.apodo_referencia, c.telefono, c.nivel_confianza, c.saldo_actual, c.limite_credito
ORDER BY c.saldo_actual DESC;

-- ----------------------------------------------------------------------------
-- VISTA 4: Balance Mensual de Ingresos vs. Egresos (Compras Activas + Gastos)
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_balance_ingresos_vs_egresos AS
WITH meses AS (
    SELECT DATE_TRUNC('month', fecha_hora)::DATE AS mes FROM ventas WHERE estado = 'completada'
    UNION
    SELECT DATE_TRUNC('month', fecha_compra)::DATE AS mes FROM compras WHERE estado = 'activa'
    UNION
    SELECT DATE_TRUNC('month', fecha_hora)::DATE AS mes FROM movimientos_caja
),
ingresos_mes AS (
    SELECT DATE_TRUNC('month', fecha_hora)::DATE AS mes, SUM(total_venta) AS total_ingresos_ventas
    FROM ventas WHERE estado = 'completada'
    GROUP BY 1
),
compras_mes AS (
    SELECT DATE_TRUNC('month', fecha_compra)::DATE AS mes, SUM(total_factura) AS total_compras_mercaderia
    FROM compras WHERE estado = 'activa'
    GROUP BY 1
),
gastos_mes AS (
    SELECT DATE_TRUNC('month', fecha_hora)::DATE AS mes, SUM(monto) AS total_gastos_operativos
    FROM movimientos_caja WHERE tipo_movimiento = 'gasto_operativo'
    GROUP BY 1
)
SELECT
    m.mes,
    COALESCE(i.total_ingresos_ventas, 0.00) AS ingresos_ventas,
    COALESCE(c.total_compras_mercaderia, 0.00) AS egresos_compras,
    COALESCE(g.total_gastos_operativos, 0.00) AS egresos_gastos_operativos,
    (COALESCE(c.total_compras_mercaderia, 0.00) + COALESCE(g.total_gastos_operativos, 0.00)) AS egresos_totales,
    (COALESCE(i.total_ingresos_ventas, 0.00) - (COALESCE(c.total_compras_mercaderia, 0.00) + COALESCE(g.total_gastos_operativos, 0.00))) AS flujo_neto_caja
FROM meses m
LEFT JOIN ingresos_mes i ON m.mes = i.mes
LEFT JOIN compras_mes c ON m.mes = c.mes
LEFT JOIN gastos_mes g ON m.mes = g.mes
ORDER BY m.mes DESC;

COMMIT;