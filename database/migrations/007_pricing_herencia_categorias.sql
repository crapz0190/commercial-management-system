-- ============================================================================
-- MIGRACIÓN 007: Herencia de margen (Categoría -> Producto) y precio fijo
-- Motor: PostgreSQL 15+
-- ============================================================================

BEGIN;

-- 1. NULL = hereda de categorias.margen_default_pct (0.00 = 0% explícito)
--    El CHECK chk_productos_margen_rango permite NULL de forma nativa.
ALTER TABLE productos
    ALTER COLUMN margen_objetivo_pct DROP NOT NULL,
    ALTER COLUMN margen_objetivo_pct SET DEFAULT NULL;

-- 2. Permite excluir productos (precio regulado/fijo) del recálculo en compras
ALTER TABLE productos
    ADD COLUMN IF NOT EXISTS auto_actualizar_precio BOOLEAN NOT NULL DEFAULT TRUE;

-- 3. Migra a herencia solo los productos cuyo margen coincide exactamente con su categoría
--    (preserva excepciones reales como 40.00% o -5.00% en productos puntuales)
UPDATE productos p
SET margen_objetivo_pct = NULL
FROM categorias c
WHERE p.categoria_id = c.id
  AND p.margen_objetivo_pct IS NOT NULL
  AND p.margen_objetivo_pct = c.margen_default_pct;

-- 4. Índice parcial para consultas de herencia y futuro recálculo por categoría
CREATE INDEX IF NOT EXISTS idx_productos_categoria_herencia
    ON productos (categoria_id)
    WHERE margen_objetivo_pct IS NULL AND auto_actualizar_precio = TRUE;

COMMIT;
