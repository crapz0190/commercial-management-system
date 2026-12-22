-- 003_listados_indices.sql
-- Índices compuestos para acelerar listados paginados y filtros por operador/fecha.

CREATE INDEX IF NOT EXISTS idx_ventas_fecha_id_desc
    ON ventas (fecha_hora DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_ventas_usuario_fecha_id_desc
    ON ventas (usuario_id, fecha_hora DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_compras_fecha_id_desc
    ON compras (fecha_compra DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_compras_usuario_id
    ON compras (usuario_id);

CREATE INDEX IF NOT EXISTS idx_lotes_desposte_fecha_id_desc
    ON lotes_desposte (fecha_desposte DESC, id DESC);
