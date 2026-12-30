-- ============================================================================
-- MIGRACIÓN 005: Alcance de promociones por lista de precio y medios de pago
-- Motor: PostgreSQL 15+
-- ============================================================================

BEGIN;

-- 1. Alcance por tipo de precio (minorista / mayorista / ambos)
-- Default 'ambos' conserva el comportamiento actual de promos existentes
-- (ej. "Promo 3x Cerveza Lata 473ml"); luego se restringe por PATCH.
ALTER TABLE promociones
    ADD COLUMN IF NOT EXISTS aplica_tipo_precio VARCHAR(15) NOT NULL DEFAULT 'ambos';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_promociones_aplica_tipo_precio'
    ) THEN
        ALTER TABLE promociones
            ADD CONSTRAINT chk_promociones_aplica_tipo_precio CHECK (
                aplica_tipo_precio IN ('minorista', 'mayorista', 'ambos')
            );
    END IF;
END $$;

-- 2. Medios de pago habilitados por promoción
CREATE TABLE IF NOT EXISTS promocion_medios_pago (
    promocion_id INT NOT NULL REFERENCES promociones(id) ON DELETE CASCADE,
    medio_pago   VARCHAR(20) NOT NULL REFERENCES config_medios_pago(medio_pago),
    PRIMARY KEY (promocion_id, medio_pago)
);

-- Índice sobre la segunda columna de la PK (PostgreSQL no indexa esa FK sola)
CREATE INDEX IF NOT EXISTS idx_promocion_medios_pago_medio
    ON promocion_medios_pago (medio_pago);

-- 3. Backfill idempotente: asigna los medios con permite_promociones = TRUE
-- solo a promociones que todavía no tengan filas cargadas (no pisa ediciones posteriores).
INSERT INTO promocion_medios_pago (promocion_id, medio_pago)
SELECT p.id, cmp.medio_pago
FROM promociones p
CROSS JOIN config_medios_pago cmp
WHERE cmp.permite_promociones = TRUE
  AND NOT EXISTS (
      SELECT 1
      FROM promocion_medios_pago pmp
      WHERE pmp.promocion_id = p.id
  )
ON CONFLICT (promocion_id, medio_pago) DO NOTHING;

COMMIT;
