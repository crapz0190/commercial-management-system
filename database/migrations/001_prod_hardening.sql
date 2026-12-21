-- ============================================================================
-- MIGRACIÓN 001: Hardening de integridad, concurrencia e índices FK
-- Motor: PostgreSQL 15+
-- ============================================================================

BEGIN;

-- 1. Seguridad: revocación de JWT y unicidad case-insensitive en usuarios
ALTER TABLE usuarios
    ADD COLUMN token_version INT NOT NULL DEFAULT 1;

CREATE UNIQUE INDEX uq_usuarios_username_lower
    ON usuarios (LOWER(username));

CREATE UNIQUE INDEX uq_usuarios_email_lower
    ON usuarios (LOWER(email));

-- 2. Solicitudes de seguridad: evita doble solicitud pendiente por carrera
CREATE UNIQUE INDEX uq_solicitud_pendiente_usuario_tipo
    ON solicitudes_seguridad (usuario_id, tipo)
    WHERE estado = 'pendiente_aprobacion';

-- 3. Productos: identificador obligatorio y margen seguro para margen s/ venta
ALTER TABLE productos
    ADD CONSTRAINT chk_productos_identificador
        CHECK (codigo_barras IS NOT NULL OR plu_balanza IS NOT NULL),
    ADD CONSTRAINT chk_productos_margen_rango
        CHECK (margen_objetivo_pct > -100 AND margen_objetivo_pct < 100);

-- 4. Compras: montos no negativos y sin facturas activas duplicadas
ALTER TABLE compras
    ADD CONSTRAINT chk_compras_montos_no_negativos
        CHECK (descuento_global >= 0 AND percepciones_iva_iibb >= 0 AND impuestos_internos >= 0);

CREATE UNIQUE INDEX uq_compras_factura_activa
    ON compras (proveedor_id, tipo_comprobante, numero_comprobante)
    WHERE estado = 'activa';

-- 5. Desposte: merma no negativa y margen seguro en denominador (1 - m)
ALTER TABLE lotes_desposte
    ADD CONSTRAINT chk_desposte_peso_limpio
        CHECK (peso_limpio_vendible_kg <= peso_bruto_factura_kg);

ALTER TABLE detalle_desposte
    ADD CONSTRAINT chk_detalle_desposte_valores
        CHECK (
            cantidad_piezas >= 0
            AND precio_venta_kg_sugerido >= 0
            AND precio_venta_kg_confirmado >= 0
        ),
    ADD CONSTRAINT chk_detalle_desposte_margen_rango
        CHECK (margen_aplicado_pct > -100 AND margen_aplicado_pct < 100);

-- 6. Turnos de caja: un solo turno abierto por terminal y cierre consistente
CREATE UNIQUE INDEX uq_turno_abierto_terminal
    ON turnos_caja (terminal_id)
    WHERE estado = 'abierta';

ALTER TABLE turnos_caja
    ADD CONSTRAINT chk_turnos_caja_estado_cierre CHECK (
        (estado = 'abierta' AND fecha_cierre IS NULL AND efectivo_declarado_cierre IS NULL)
        OR (
            estado = 'cerrada'
            AND fecha_cierre IS NOT NULL
            AND efectivo_declarado_cierre IS NOT NULL
            AND efectivo_declarado_cierre >= 0
        )
    );

-- 7. Historial de precios: soporte opcional para trazabilidad mayorista
ALTER TABLE historial_precios
    ADD COLUMN precio_mayorista_anterior NUMERIC(12,2),
    ADD COLUMN precio_mayorista_nuevo NUMERIC(12,2);

-- 8. Índices en llaves foráneas (PostgreSQL no los crea automáticamente)
CREATE INDEX idx_solicitudes_usuario ON solicitudes_seguridad (usuario_id);
CREATE INDEX idx_productos_categoria ON productos (categoria_id);
CREATE INDEX idx_productos_proveedor ON productos (proveedor_id);
CREATE INDEX idx_compras_proveedor ON compras (proveedor_id);
CREATE INDEX idx_detalle_compras_compra ON detalle_compras (compra_id);
CREATE INDEX idx_detalle_compras_producto ON detalle_compras (producto_id);
CREATE INDEX idx_lotes_desposte_compra ON lotes_desposte (compra_id);
CREATE INDEX idx_detalle_desposte_lote ON detalle_desposte (lote_id);
CREATE INDEX idx_detalle_desposte_producto ON detalle_desposte (producto_id);
CREATE INDEX idx_ventas_turno_caja ON ventas (turno_caja_id);
CREATE INDEX idx_ventas_cliente ON ventas (cliente_id);
CREATE INDEX idx_detalle_ventas_venta ON detalle_ventas (venta_id);
CREATE INDEX idx_pagos_venta_venta ON pagos_venta (venta_id);
CREATE INDEX idx_mov_caja_turno ON movimientos_caja (turno_caja_id);
CREATE INDEX idx_mov_cuenta_turno ON movimientos_cuenta_cliente (turno_caja_id);

COMMIT;
