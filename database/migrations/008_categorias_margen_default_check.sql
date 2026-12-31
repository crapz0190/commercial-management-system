-- ============================================================================
-- MIGRACIÓN 008: Restricción de rango en categorias.margen_default_pct
-- Motor: PostgreSQL 15+
-- ============================================================================

BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'chk_categorias_margen_default_rango'
          AND conrelid = 'categorias'::regclass
    ) THEN
        ALTER TABLE categorias
            ADD CONSTRAINT chk_categorias_margen_default_rango CHECK (
                margen_default_pct > -100 AND margen_default_pct < 100
            );
    END IF;
END $$;

COMMIT;
