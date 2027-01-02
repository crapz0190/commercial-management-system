-- ============================================================================
-- Migración 011: Validar constraints chk_compras_estado_anulacion y
-- chk_ventas_estado_anulacion
-- Ejecutar vía: uv run python scripts/migrate.py
-- Nota: VALIDATE CONSTRAINT toma SHARE UPDATE EXCLUSIVE (no bloquea lectura/escritura).
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'chk_compras_estado_anulacion'
          AND conrelid = 'public.compras'::regclass
          AND NOT convalidated
    ) THEN
        ALTER TABLE compras
            VALIDATE CONSTRAINT chk_compras_estado_anulacion;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'chk_ventas_estado_anulacion'
          AND conrelid = 'public.ventas'::regclass
          AND NOT convalidated
    ) THEN
        ALTER TABLE ventas
            VALIDATE CONSTRAINT chk_ventas_estado_anulacion;
    END IF;
END $$;
