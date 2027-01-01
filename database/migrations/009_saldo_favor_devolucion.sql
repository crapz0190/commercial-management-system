-- ============================================================================
-- Migración 009: Soporte de 'saldo_favor_devolucion' en movimientos_caja
-- Ejecutar vía: uv run python scripts/migrate.py
-- (El runner recrea database/views_analiticas.sql automáticamente al finalizar.)
-- ============================================================================

ALTER TABLE movimientos_caja
    DROP CONSTRAINT IF EXISTS movimientos_caja_tipo_movimiento_check;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'movimientos_caja'
          AND column_name = 'tipo_movimiento'
          AND character_maximum_length < 30
    ) THEN
        -- vw_balance_ingresos_vs_egresos depende de tipo_movimiento;
        -- scripts/migrate.py la recrea al finalizar todas las migraciones.
        DROP VIEW IF EXISTS vw_balance_ingresos_vs_egresos;
        ALTER TABLE movimientos_caja
            ALTER COLUMN tipo_movimiento TYPE VARCHAR(30);
    END IF;
END $$;

ALTER TABLE movimientos_caja
    ADD CONSTRAINT movimientos_caja_tipo_movimiento_check
    CHECK (
        tipo_movimiento IN (
            'gasto_operativo',
            'retiro_dueno',
            'cobro_fiado',
            'saldo_favor_devolucion'
        )
    );

-- Invariante contable: toda devolución de saldo a favor en caja debe apuntar
-- a su asiento en movimientos_cuenta_cliente (relación 1:1).
ALTER TABLE movimientos_caja
    DROP CONSTRAINT IF EXISTS chk_mov_caja_devolucion_vinculo;

ALTER TABLE movimientos_caja
    ADD CONSTRAINT chk_mov_caja_devolucion_vinculo
    CHECK (
        tipo_movimiento <> 'saldo_favor_devolucion'
        OR movimiento_cuenta_id IS NOT NULL
    );

CREATE UNIQUE INDEX IF NOT EXISTS uq_mov_caja_devolucion_cuenta
    ON movimientos_caja (movimiento_cuenta_id)
    WHERE tipo_movimiento = 'saldo_favor_devolucion';
