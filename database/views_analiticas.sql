-- ============================================================================
-- VISTAS ANALÍTICAS (BI) — TABLERO DE CIERRE DIARIO (v1.7 - Hardened)
-- Archivo: database/views_analiticas.sql
-- ============================================================================

BEGIN;

DROP VIEW IF EXISTS vw_resumen_financiero_diario;
DROP VIEW IF EXISTS vw_top_50_productos;
DROP VIEW IF EXISTS vw_top_productos_30d;
DROP VIEW IF EXISTS vw_cuentas_por_cobrar;
DROP VIEW IF EXISTS vw_balance_ingresos_vs_egresos;

-- ----------------------------------------------------------------------------
-- VISTA 1: Resumen Financiero Diario (hora local AR, snapshots inmutables)
-- ----------------------------------------------------------------------------
CREATE VIEW vw_resumen_financiero_diario AS
WITH metricas_ventas AS (
    SELECT
        (v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires')::DATE AS fecha,
        COUNT(DISTINCT v.id) AS cantidad_tickets,
        SUM(ROUND(dv.precio_lista_unitario * dv.cantidad, 2)) AS facturacion_precio_lista,
        SUM(
            CASE
                WHEN dv.promocion_id IS NOT NULL
                THEN GREATEST(ROUND(dv.precio_lista_unitario * dv.cantidad, 2) - dv.subtotal, 0.00)
                ELSE 0.00
            END
        ) AS descuentos_promocion,
        SUM(dv.subtotal) AS facturacion_neta,
        SUM(dv.costo_historico * dv.cantidad) AS costo_mercaderia_vendida,
        SUM(dv.subtotal - (dv.costo_historico * dv.cantidad)) AS ganancia_bruta
    FROM ventas v
    JOIN detalle_ventas dv ON v.id = dv.venta_id
    WHERE v.estado = 'completada'
    GROUP BY 1
),
pagos_dia AS (
    SELECT
        (v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires')::DATE AS fecha,
        COALESCE(SUM(pv.descuento_aplicado), 0.00) AS descuentos_aplicados,
        SUM(ROUND(pv.monto * (pv.comision_pct_aplicada / 100.0), 2)) AS costo_comisiones_posnet
    FROM ventas v
    JOIN pagos_venta pv ON v.id = pv.venta_id
    WHERE v.estado = 'completada'
    GROUP BY 1
)
SELECT
    mv.fecha,
    mv.cantidad_tickets,
    ROUND(mv.facturacion_precio_lista, 2) AS facturacion_precio_lista,
    ROUND(mv.descuentos_promocion, 2) AS descuentos_promocion,
    ROUND(mv.facturacion_neta, 2) AS facturacion_neta,
    COALESCE(pd.descuentos_aplicados, 0.00) AS descuentos_aplicados,
    ROUND(mv.costo_mercaderia_vendida, 2) AS costo_mercaderia_vendida,
    ROUND(mv.ganancia_bruta, 2) AS ganancia_bruta,
    COALESCE(pd.costo_comisiones_posnet, 0.00) AS costo_comisiones_posnet,
    ROUND(mv.ganancia_bruta - COALESCE(pd.costo_comisiones_posnet, 0.00), 2) AS ganancia_neta_operativa
FROM metricas_ventas mv
LEFT JOIN pagos_dia pd ON mv.fecha = pd.fecha
ORDER BY mv.fecha DESC;

-- ----------------------------------------------------------------------------
-- VISTA 2: Top 50 Productos (histórico acumulado por margen generado)
-- ----------------------------------------------------------------------------
CREATE VIEW vw_top_50_productos AS
SELECT
    p.id AS producto_id,
    COALESCE(p.codigo_barras, 'PLU-' || p.plu_balanza) AS codigo,
    p.nombre AS producto,
    c.nombre AS rubro,
    p.tipo_unidad,
    p.activo,
    SUM(dv.cantidad) AS total_unidades_o_kg_vendidos,
    ROUND(SUM(dv.subtotal), 2) AS facturacion_total,
    ROUND(SUM(dv.subtotal - (dv.costo_historico * dv.cantidad)), 2) AS margen_total_generado,
    ROUND(
        CASE
            WHEN SUM(dv.subtotal) > 0
            THEN (SUM(dv.subtotal - (dv.costo_historico * dv.cantidad)) / SUM(dv.subtotal)) * 100.0
            ELSE 0.00
        END,
        2
    ) AS margen_pct,
    MAX(v.fecha_hora) AS ultima_venta,
    p.stock_actual,
    CASE WHEN p.stock_actual <= p.stock_minimo THEN 'REPONER URGENTE' ELSE 'OK' END AS estado_stock
FROM detalle_ventas dv
JOIN ventas v ON dv.venta_id = v.id
JOIN productos p ON dv.producto_id = p.id
JOIN categorias c ON p.categoria_id = c.id
WHERE v.estado = 'completada'
GROUP BY
    p.id,
    p.codigo_barras,
    p.plu_balanza,
    p.nombre,
    c.nombre,
    p.tipo_unidad,
    p.activo,
    p.stock_actual,
    p.stock_minimo
ORDER BY margen_total_generado DESC, facturacion_total DESC
LIMIT 50;

-- ----------------------------------------------------------------------------
-- VISTA 3: Ranking de Productos Últimos 30 Días (hora local AR)
-- ----------------------------------------------------------------------------
CREATE VIEW vw_top_productos_30d AS
SELECT
    p.id AS producto_id,
    COALESCE(p.codigo_barras, 'PLU-' || p.plu_balanza) AS codigo,
    p.nombre AS producto,
    c.nombre AS rubro,
    p.tipo_unidad,
    p.activo,
    SUM(dv.cantidad) AS total_unidades_o_kg_vendidos,
    ROUND(SUM(dv.subtotal), 2) AS facturacion_total,
    ROUND(SUM(dv.subtotal - (dv.costo_historico * dv.cantidad)), 2) AS margen_total_generado,
    ROUND(
        CASE
            WHEN SUM(dv.subtotal) > 0
            THEN (SUM(dv.subtotal - (dv.costo_historico * dv.cantidad)) / SUM(dv.subtotal)) * 100.0
            ELSE 0.00
        END,
        2
    ) AS margen_pct,
    MAX(v.fecha_hora) AS ultima_venta,
    p.stock_actual,
    CASE WHEN p.stock_actual <= p.stock_minimo THEN 'REPONER URGENTE' ELSE 'OK' END AS estado_stock
FROM detalle_ventas dv
JOIN ventas v ON dv.venta_id = v.id
JOIN productos p ON dv.producto_id = p.id
JOIN categorias c ON p.categoria_id = c.id
WHERE v.estado = 'completada'
  AND (v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires')::DATE
      >= ((NOW() AT TIME ZONE 'America/Argentina/Buenos_Aires')::DATE - 29)
GROUP BY
    p.id,
    p.codigo_barras,
    p.plu_balanza,
    p.nombre,
    c.nombre,
    p.tipo_unidad,
    p.activo,
    p.stock_actual,
    p.stock_minimo
ORDER BY margen_total_generado DESC, facturacion_total DESC;

-- ----------------------------------------------------------------------------
-- VISTA 4: Cuentas por Cobrar (Deudores de Cuenta Corriente / Fiados)
-- ----------------------------------------------------------------------------
CREATE VIEW vw_cuentas_por_cobrar AS
SELECT
    c.id AS cliente_id,
    c.nombre,
    c.apodo_referencia,
    c.telefono,
    c.nivel_confianza,
    c.activo,
    c.saldo_actual AS deuda_pendiente,
    c.limite_credito,
    GREATEST(c.limite_credito - c.saldo_actual, 0.00) AS credito_disponible,
    MAX(mcc.fecha_hora) AS ultimo_movimiento
FROM clientes c
LEFT JOIN movimientos_cuenta_cliente mcc ON c.id = mcc.cliente_id
WHERE c.saldo_actual > 0
GROUP BY
    c.id,
    c.nombre,
    c.apodo_referencia,
    c.telefono,
    c.nivel_confianza,
    c.activo,
    c.saldo_actual,
    c.limite_credito
ORDER BY c.saldo_actual DESC;

-- ----------------------------------------------------------------------------
-- VISTA 5: Balance Mensual — Devengado vs. Percibido (snapshots inmutables)
-- ----------------------------------------------------------------------------
CREATE VIEW vw_balance_ingresos_vs_egresos AS
WITH meses AS (
    SELECT DATE_TRUNC('month', fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires')::DATE AS mes
    FROM ventas WHERE estado = 'completada'
    UNION
    SELECT DATE_TRUNC('month', fecha_compra)::DATE AS mes
    FROM compras WHERE estado = 'activa'
    UNION
    SELECT DATE_TRUNC('month', fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires')::DATE AS mes
    FROM movimientos_caja WHERE estado = 'activa'
),
ventas_devengadas_mes AS (
    SELECT
        DATE_TRUNC('month', fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires')::DATE AS mes,
        SUM(total_venta) AS total_ventas_devengadas
    FROM ventas
    WHERE estado = 'completada'
    GROUP BY 1
),
cobros_y_comisiones_mes AS (
    SELECT
        DATE_TRUNC('month', v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires')::DATE AS mes,
        COALESCE(
            SUM(pv.monto) FILTER (WHERE pv.medio_pago NOT IN ('cuenta_corriente', 'saldo_a_favor')),
            0.00
        ) AS cobros_ventas_reales,
        COALESCE(SUM(ROUND(pv.monto * (pv.comision_pct_aplicada / 100.0), 2)), 0.00) AS comisiones_ventas
    FROM ventas v
    JOIN pagos_venta pv ON v.id = pv.venta_id
    WHERE v.estado = 'completada'
    GROUP BY 1
),
compras_mes AS (
    SELECT
        DATE_TRUNC('month', fecha_compra)::DATE AS mes,
        SUM(total_factura) AS total_compras
    FROM compras
    WHERE estado = 'activa'
    GROUP BY 1
),
caja_mes AS (
    SELECT
        DATE_TRUNC('month', fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires')::DATE AS mes,
        COALESCE(SUM(monto) FILTER (WHERE tipo_movimiento = 'cobro_fiado'), 0.00) AS cobros_fiado,
        COALESCE(
            SUM(ROUND(monto * (comision_pct_aplicada / 100.0), 2))
                FILTER (WHERE tipo_movimiento = 'cobro_fiado'),
            0.00
        ) AS comisiones_cobros_fiado,
        COALESCE(SUM(monto) FILTER (WHERE tipo_movimiento = 'gasto_operativo'), 0.00) AS gastos_operativos,
        COALESCE(SUM(monto) FILTER (WHERE tipo_movimiento = 'retiro_dueno'), 0.00) AS retiros_dueno,
        COALESCE(
            SUM(monto) FILTER (WHERE tipo_movimiento = 'saldo_favor_devolucion'),
            0.00
        ) AS devoluciones_saldo_favor
    FROM movimientos_caja
    WHERE estado = 'activa'
    GROUP BY 1
)
SELECT
    m.mes,
    COALESCE(vd.total_ventas_devengadas, 0.00) AS ventas_devengadas,
    COALESCE(cc.cobros_ventas_reales, 0.00) AS cobros_ventas_reales,
    COALESCE(cj.cobros_fiado, 0.00) AS cobros_fiado,
    COALESCE(cp.total_compras, 0.00) AS egresos_compras,
    COALESCE(cj.gastos_operativos, 0.00) AS egresos_gastos_operativos,
    COALESCE(cj.retiros_dueno, 0.00) AS retiros_dueno,
    COALESCE(cj.devoluciones_saldo_favor, 0.00) AS devoluciones_saldo_favor,
    COALESCE(cj.comisiones_cobros_fiado, 0.00) AS comisiones_cobros_fiado,
    ROUND(
        COALESCE(cc.comisiones_ventas, 0.00) + COALESCE(cj.comisiones_cobros_fiado, 0.00),
        2
    ) AS comisiones_posnet,
    ROUND(
        COALESCE(vd.total_ventas_devengadas, 0.00)
        - COALESCE(cp.total_compras, 0.00)
        - COALESCE(cj.gastos_operativos, 0.00)
        - COALESCE(cc.comisiones_ventas, 0.00)
        - COALESCE(cj.comisiones_cobros_fiado, 0.00),
        2
    ) AS resultado_economico,
    ROUND(
        (COALESCE(cc.cobros_ventas_reales, 0.00) + COALESCE(cj.cobros_fiado, 0.00))
        - (
            COALESCE(cp.total_compras, 0.00)
            + COALESCE(cj.gastos_operativos, 0.00)
            + COALESCE(cj.retiros_dueno, 0.00)
            + COALESCE(cj.devoluciones_saldo_favor, 0.00)
            + COALESCE(cc.comisiones_ventas, 0.00)
            + COALESCE(cj.comisiones_cobros_fiado, 0.00)
        ),
        2
    ) AS flujo_caja_neto
FROM meses m
LEFT JOIN ventas_devengadas_mes vd ON m.mes = vd.mes
LEFT JOIN cobros_y_comisiones_mes cc ON m.mes = cc.mes
LEFT JOIN compras_mes cp ON m.mes = cp.mes
LEFT JOIN caja_mes cj ON m.mes = cj.mes
ORDER BY m.mes DESC;

COMMIT;
