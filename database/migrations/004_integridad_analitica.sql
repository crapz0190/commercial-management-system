-- ============================================================================
-- MIGRACIÓN 004: Integridad contable, snapshots BI y bajas lógicas
-- Motor: PostgreSQL 15+
-- ============================================================================

BEGIN;

-- 1. Ventas: trazabilidad completa de anulación
ALTER TABLE ventas
    ADD COLUMN IF NOT EXISTS anulada_por INT REFERENCES usuarios(id),
    ADD COLUMN IF NOT EXISTS anulada_en TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS motivo_anulacion VARCHAR(250);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_ventas_estado_anulacion'
    ) THEN
        ALTER TABLE ventas
            ADD CONSTRAINT chk_ventas_estado_anulacion CHECK (
                (
                    estado = 'completada'
                    AND anulada_por IS NULL
                    AND anulada_en IS NULL
                    AND motivo_anulacion IS NULL
                )
                OR (
                    estado = 'anulada'
                    AND anulada_por IS NOT NULL
                    AND anulada_en IS NOT NULL
                    AND motivo_anulacion IS NOT NULL
                )
            ) NOT VALID;
    END IF;
END $$;

-- 2. Compras: fecha exacta de anulación y consistencia de estado
ALTER TABLE compras
    ADD COLUMN IF NOT EXISTS anulada_en TIMESTAMPTZ;

UPDATE compras
SET anulada_en = creado_en
WHERE estado = 'anulada' AND anulada_en IS NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_compras_estado_anulacion'
    ) THEN
        ALTER TABLE compras
            ADD CONSTRAINT chk_compras_estado_anulacion CHECK (
                (
                    estado = 'activa'
                    AND anulada_por IS NULL
                    AND anulada_en IS NULL
                    AND motivo_anulacion IS NULL
                )
                OR (
                    estado = 'anulada'
                    AND anulada_por IS NOT NULL
                    AND anulada_en IS NOT NULL
                    AND motivo_anulacion IS NOT NULL
                )
            ) NOT VALID;
    END IF;
END $$;

-- 3. Snapshots analíticos inmutables en detalle_ventas y pagos_venta
ALTER TABLE detalle_ventas
    ADD COLUMN IF NOT EXISTS precio_lista_unitario NUMERIC(12,2),
    ADD COLUMN IF NOT EXISTS descuento_medio_pago NUMERIC(12,2) NOT NULL DEFAULT 0.00;

UPDATE detalle_ventas
SET precio_lista_unitario = precio_unitario_aplicado
WHERE precio_lista_unitario IS NULL;

ALTER TABLE detalle_ventas
    ALTER COLUMN precio_lista_unitario SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_detalle_ventas_lista_desc'
    ) THEN
        ALTER TABLE detalle_ventas
            ADD CONSTRAINT chk_detalle_ventas_lista_desc CHECK (
                precio_lista_unitario >= 0 AND descuento_medio_pago >= 0
            );
    END IF;
END $$;

ALTER TABLE pagos_venta
    ADD COLUMN IF NOT EXISTS comision_pct_aplicada NUMERIC(5,2);

UPDATE pagos_venta pv
SET comision_pct_aplicada = cmp.comision_bancaria_pct
FROM config_medios_pago cmp
WHERE pv.medio_pago = cmp.medio_pago
  AND pv.comision_pct_aplicada IS NULL;

UPDATE pagos_venta
SET comision_pct_aplicada = 0.00
WHERE comision_pct_aplicada IS NULL;

ALTER TABLE pagos_venta
    ALTER COLUMN comision_pct_aplicada SET DEFAULT 0.00,
    ALTER COLUMN comision_pct_aplicada SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_pagos_venta_comision_pct'
    ) THEN
        ALTER TABLE pagos_venta
            ADD CONSTRAINT chk_pagos_venta_comision_pct CHECK (
                comision_pct_aplicada >= 0 AND comision_pct_aplicada <= 100
            );
    END IF;
END $$;

-- 4. Clientes: baja lógica (nunca DELETE físico)
ALTER TABLE clientes
    ADD COLUMN IF NOT EXISTS activo BOOLEAN NOT NULL DEFAULT TRUE;

CREATE INDEX IF NOT EXISTS idx_clientes_activo ON clientes (activo);

-- 5. Movimientos de cuenta cliente: soportar reversión por anulación
DO $$
DECLARE
    r RECORD;
BEGIN
    FOR r IN
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'movimientos_cuenta_cliente'::regclass
          AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%tipo_movimiento%'
    LOOP
        EXECUTE format('ALTER TABLE movimientos_cuenta_cliente DROP CONSTRAINT %I', r.conname);
    END LOOP;

    ALTER TABLE movimientos_cuenta_cliente
        ADD CONSTRAINT chk_mov_cuenta_tipo CHECK (
            tipo_movimiento IN (
                'cargo_fiado',
                'abono_pago',
                'saldo_favor_devolucion',
                'uso_saldo_favor',
                'reversion_anulacion'
            )
        );
END $$;

CREATE INDEX IF NOT EXISTS idx_mov_cuenta_venta
    ON movimientos_cuenta_cliente (venta_id)
    WHERE venta_id IS NOT NULL;

-- 6. Movimientos de caja: baja lógica, snapshot de comisión y vínculo a cuenta corriente
ALTER TABLE movimientos_caja
    ADD COLUMN IF NOT EXISTS estado VARCHAR(15) NOT NULL DEFAULT 'activa',
    ADD COLUMN IF NOT EXISTS anulada_por INT REFERENCES usuarios(id),
    ADD COLUMN IF NOT EXISTS anulada_en TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS motivo_anulacion VARCHAR(250),
    ADD COLUMN IF NOT EXISTS comision_pct_aplicada NUMERIC(5,2),
    ADD COLUMN IF NOT EXISTS movimiento_cuenta_id INT REFERENCES movimientos_cuenta_cliente(id);

UPDATE movimientos_caja mc
SET comision_pct_aplicada = CASE
    WHEN mc.tipo_movimiento = 'cobro_fiado' THEN cmp.comision_bancaria_pct
    ELSE 0.00
END
FROM config_medios_pago cmp
WHERE mc.medio_pago = cmp.medio_pago
  AND mc.comision_pct_aplicada IS NULL;

UPDATE movimientos_caja
SET comision_pct_aplicada = 0.00
WHERE comision_pct_aplicada IS NULL;

ALTER TABLE movimientos_caja
    ALTER COLUMN comision_pct_aplicada SET DEFAULT 0.00,
    ALTER COLUMN comision_pct_aplicada SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_mov_caja_estado'
    ) THEN
        ALTER TABLE movimientos_caja
            ADD CONSTRAINT chk_mov_caja_estado CHECK (estado IN ('activa', 'anulada'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_mov_caja_estado_anulacion'
    ) THEN
        ALTER TABLE movimientos_caja
            ADD CONSTRAINT chk_mov_caja_estado_anulacion CHECK (
                (
                    estado = 'activa'
                    AND anulada_por IS NULL
                    AND anulada_en IS NULL
                    AND motivo_anulacion IS NULL
                )
                OR (
                    estado = 'anulada'
                    AND anulada_por IS NOT NULL
                    AND anulada_en IS NOT NULL
                    AND motivo_anulacion IS NOT NULL
                )
            ) NOT VALID;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_mov_caja_comision_pct'
    ) THEN
        ALTER TABLE movimientos_caja
            ADD CONSTRAINT chk_mov_caja_comision_pct CHECK (
                comision_pct_aplicada >= 0 AND comision_pct_aplicada <= 100
            );
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_mov_caja_estado_fecha
    ON movimientos_caja (estado, fecha_hora DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_mov_caja_mov_cuenta
    ON movimientos_caja (movimiento_cuenta_id)
    WHERE movimiento_cuenta_id IS NOT NULL;

-- 7. Ajustes de stock e historial de precios: guardas e índices de soporte
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_ajustes_stock_no_cero'
    ) THEN
        ALTER TABLE ajustes_stock
            ADD CONSTRAINT chk_ajustes_stock_no_cero CHECK (cantidad_ajuste <> 0);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_ajustes_stock_producto_fecha
    ON ajustes_stock (producto_id, fecha_ajuste DESC);

CREATE INDEX IF NOT EXISTS idx_historial_precios_compra
    ON historial_precios (compra_id)
    WHERE compra_id IS NOT NULL;

COMMIT;
