-- ============================================================================
-- MIGRACIÓN 002: Soporte de idempotencia transaccional en ventas
-- Motor: PostgreSQL 15+
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS idempotency_keys (
    clave         VARCHAR(128) NOT NULL,
    usuario_id    INT NOT NULL REFERENCES usuarios(id),
    endpoint      VARCHAR(100) NOT NULL,
    request_hash  CHAR(64) NOT NULL,
    venta_id      INT REFERENCES ventas(id),
    response_json JSONB,
    creado_en     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (clave, usuario_id, endpoint)
);

CREATE INDEX IF NOT EXISTS idx_idempotency_creado_en
    ON idempotency_keys (creado_en);

COMMIT;
