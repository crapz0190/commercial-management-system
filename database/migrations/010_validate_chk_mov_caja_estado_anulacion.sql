-- ============================================================================
-- Migración 010: Validar constraint chk_mov_caja_estado_anulacion
-- Ejecutar vía: uv run python scripts/migrate.py
-- Nota: VALIDATE CONSTRAINT toma SHARE UPDATE EXCLUSIVE (no bloquea lectura/escritura).
-- ============================================================================

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'chk_mov_caja_estado_anulacion'
          AND conrelid = 'public.movimientos_caja'::regclass
          AND NOT convalidated
    ) THEN
        ALTER TABLE movimientos_caja
            VALIDATE CONSTRAINT chk_mov_caja_estado_anulacion;
    END IF;
END $$;
