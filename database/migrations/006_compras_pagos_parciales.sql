-- ============================================================================
-- MIGRACIÓN 006: Vencimiento y libro mayor de pagos parciales en compras
-- Motor: PostgreSQL 15+
-- ============================================================================

BEGIN;

-- 1. Vencimiento opcional en cabecera de compras
ALTER TABLE compras
    ADD COLUMN IF NOT EXISTS fecha_vencimiento DATE;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_compras_fecha_vencimiento'
    ) THEN
        ALTER TABLE compras
            ADD CONSTRAINT chk_compras_fecha_vencimiento CHECK (
                fecha_vencimiento IS NULL OR fecha_vencimiento >= fecha_compra
            );
    END IF;
END $$;

-- 2. Libro mayor de pagos a proveedores (soporta pagos totales, parciales y baja lógica)
CREATE TABLE IF NOT EXISTS pagos_compra (
    id SERIAL PRIMARY KEY,
    compra_id INT NOT NULL REFERENCES compras(id) ON DELETE RESTRICT,
    usuario_id INT NOT NULL REFERENCES usuarios(id),
    fecha_pago DATE NOT NULL,
    medio_pago VARCHAR(20) NOT NULL,
    monto NUMERIC(12,2) NOT NULL,
    referencia VARCHAR(80),
    observacion VARCHAR(250),
    estado VARCHAR(15) NOT NULL DEFAULT 'activo',
    anulado_por INT REFERENCES usuarios(id),
    anulado_en TIMESTAMPTZ,
    motivo_anulacion VARCHAR(250),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_pagos_compra_medio_pago CHECK (
        medio_pago IN ('efectivo', 'transferencia', 'debito', 'credito', 'cheque', 'otro')
    ),
    CONSTRAINT chk_pagos_compra_monto CHECK (monto > 0),
    CONSTRAINT chk_pagos_compra_estado CHECK (estado IN ('activo', 'anulado')),
    CONSTRAINT chk_pagos_compra_estado_anulacion CHECK (
        (
            estado = 'activo'
            AND anulado_por IS NULL
            AND anulado_en IS NULL
            AND motivo_anulacion IS NULL
        )
        OR (
            estado = 'anulado'
            AND anulado_por IS NOT NULL
            AND anulado_en IS NOT NULL
            AND motivo_anulacion IS NOT NULL
        )
    )
);

-- 3. Índices para agregación por factura, vencimientos y auditoría
CREATE INDEX IF NOT EXISTS idx_pagos_compra_compra_activos
    ON pagos_compra (compra_id)
    WHERE estado = 'activo';

CREATE INDEX IF NOT EXISTS idx_pagos_compra_compra_fecha
    ON pagos_compra (compra_id, fecha_pago DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_pagos_compra_fecha_activos
    ON pagos_compra (fecha_pago DESC, id DESC)
    WHERE estado = 'activo';

CREATE INDEX IF NOT EXISTS idx_pagos_compra_usuario
    ON pagos_compra (usuario_id);

CREATE INDEX IF NOT EXISTS idx_compras_vencimiento_activas
    ON compras (fecha_vencimiento, id)
    WHERE estado = 'activa' AND fecha_vencimiento IS NOT NULL;

COMMIT;