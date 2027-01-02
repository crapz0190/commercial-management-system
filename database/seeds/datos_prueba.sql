-- NOTA: Los hashes Argon2id de usuarios seed corresponden a la clave de
-- desarrollo 'DemoDev2026!'. NO usar estos seeds en producción.

-- ============================================================================
-- DATOS DE PRUEBA SINTÉTICOS (SEEDS) — POLIRUBRO MVP v1.3
-- Archivo: database/seeds/datos_prueba.sql
-- Nota: Datos 100% ficticios para validación funcional y portafolio público.
-- ============================================================================

BEGIN;

-- 1. Usuarios (1 Admin raíz que da de alta a los Cajeros + acceso por email)
INSERT INTO usuarios (nombre, username, email, password_hash, rol, creado_por, email_verificado) VALUES
    ('Administrador Principal', 'admin', 'admin@polirubro-demo.com', '$argon2id$v=19$m=65536,t=3,p=4$kVs9xB8A03/O2REifdtu/A$g54OfXXtplbBR2YTXJdzQeDZkiPRlN/QHEovtObtG8I', 'admin',  NULL, TRUE),
    ('Operador Caja 1',         'caja1', 'caja1@polirubro-demo.com', '$argon2id$v=19$m=65536,t=3,p=4$VVtERt/pmIf8tsefsmXykw$Lvto7qEtzOQg7QbcRqROsWQa+NsJN+U+Kxz78uMORlE', 'cajero', 1,    TRUE),
    ('Operador Caja 2',         'caja2', 'caja2@polirubro-demo.com', '$argon2id$v=19$m=65536,t=3,p=4$TcpeNhjzRau2ZrqKI46fig$NQtwPgS/QF0/elJwrAwY0wynZ3IptdO/uVa0RomK5uo', 'cajero', 1,    TRUE),
    ('Operador Caja 3',         'caja3', 'caja3@polirubro-demo.com', '$argon2id$v=19$m=65536,t=3,p=4$etLr6MNAPiKzt9llYHlq2A$fL8bPWb7pk+EDl35Hzs+8oauPYFxnPon7TrToPGb3Qk', 'cajero', 1,    TRUE);

-- 2. Categorías (Rubros)
INSERT INTO categorias (nombre, margen_default_pct) VALUES
    ('Carnicería',  30.00),
    ('Bebidas',     32.00),
    ('Almacén',     35.00),
    ('Lácteos',     28.00),
    ('Verdulería',  40.00),
    ('Golosinas',   45.00),
    ('Famarcia y Perfumería',   35.00);

-- 3. Proveedores
INSERT INTO proveedores (razon_social, cuit, telefono) VALUES
    ('Frigorífico Patagónico S.A.', '30-71111111-9', '280-4000001'),
    ('Distribuidora Bebidas Sur',   '30-72222222-8', '280-4000002'),
    ('Mayorista Almacén Central',   '30-73333333-7', '280-4000003');

-- 4. Productos (EAN-13, Códigos internos, PLU de Balanza y elegibilidad de descuento por medio de pago)
INSERT INTO productos (
    codigo_barras, plu_balanza, nombre, categoria_id, proveedor_id, tipo_unidad,
    costo_unitario_actual, alicuota_iva, margen_objetivo_pct, precio_minorista, precio_mayorista,
    stock_actual, stock_minimo, aplica_descuento_medio_pago
) VALUES
    -- Carnicería (PLU Balanza, IVA 10.5%)
    (NULL, '0101', 'Nalga sin Tapa (kg)',         1, 1, 'kg',     12668.92, 10.50, 38.00, 20450.00, 19500.00, 22.000, 5.000, TRUE),
    (NULL, '0102', 'Asado de Novillo (kg)',       1, 1, 'kg',     12668.92, 10.50, 28.00, 17600.00, 16800.00, 36.000, 8.000, TRUE),
    (NULL, '0103', 'Carne Picada Especial (kg)',  1, 1, 'kg',     12668.92, 10.50, -5.00, 12100.00, 11800.00, 46.000, 10.000, FALSE), -- Excluido de dto por margen negativo
    -- Bebidas (EAN-13, IVA 21%)
    ('7790001000011', NULL, 'Cerveza Rubia Lata 473ml',   2, 2, 'unidad', 1450.00, 21.00, 35.00, 2250.00, 1950.00, 120.000, 24.000, TRUE),
    ('7790001000028', NULL, 'Gaseosa Cola 2.25L',         2, 2, 'unidad', 2100.00, 21.00, 30.00, 3000.00, 2700.00, 48.000,  12.000, TRUE),
    -- Almacén y Golosinas (EAN-13 e Internos)
    ('7790002000018', NULL, 'Papas Fritas Clásicas 75g',  3, 3, 'unidad', 1150.00, 21.00, 40.00, 2000.00, 1750.00, 30.000,  10.000, TRUE),
    ('INT-001',       NULL, 'Caramelos Surtidos Sueltos', 6, 3, 'kg',     4800.00, 21.00, 50.00, 9600.00, 8500.00, 3.500,   2.000,  TRUE),
    ('INT-002',       NULL, 'Alfajor Triple Chocolate',   6, 3, 'unidad',  750.00, 21.00, 40.00, 1250.00, 1100.00, 8.000,   12.000, TRUE); -- En alerta de stock mínimo

-- 5. Promociones Flexibles (Efectivo / Transferencia / Débito)
INSERT INTO promociones (nombre, tipo_promo, precio_promocional_total, solo_efectivo_transferencia) VALUES
    ('Promo 3x Cerveza Lata 473ml', 'cantidad_mismo_producto', 5700.00, TRUE),
    ('Promo 2x Papas Fritas 75g',   'cantidad_mismo_producto', 3000.00, TRUE);

INSERT INTO detalle_promociones (promocion_id, producto_id, cantidad_requerida) VALUES
    (1, 4, 3.000),
    (2, 6, 2.000);

-- 6. Compra Fiscal (Factura A) y Lote de Desposte de Media Res
INSERT INTO compras (proveedor_id, usuario_id, tipo_comprobante, numero_comprobante, subtotal_neto, percepciones_iva_iibb, total_factura) VALUES
    (1, 1, 'A', '0001-00045821', 3000000.00, 90000.00, 3090000.00),
    (2, 1, 'A', '0004-00012900',  274800.00,  8244.00,  283044.00);

INSERT INTO lotes_desposte (compra_id, usuario_id, peso_bruto_factura_kg, costo_total_lote, peso_limpio_vendible_kg) VALUES
    (1, 1, 300.000, 3000000.00, 236.800);

INSERT INTO detalle_desposte (lote_id, producto_id, peso_obtenido_kg, cantidad_piezas, margen_aplicado_pct, precio_venta_kg_sugerido, precio_venta_kg_confirmado) VALUES
    (1, 1, 22.000, 3, 38.00, 20433.74, 20450.00),
    (1, 2, 36.000, 3, 28.00, 17595.72, 17600.00),
    (1, 3, 46.000, 1, -5.00, 12065.64, 12100.00);

-- 7. Clientes (Cuenta Corriente / Fiados)
INSERT INTO clientes (nombre, apodo_referencia, telefono, nivel_confianza, limite_credito, saldo_actual) VALUES
    ('Carlos Gómez',  'Carlos el mecánico', '280-4551122', 'habilitado_fiado', 80000.00, 25450.00),
    ('María Fernández','María del kiosco',   '280-4553344', 'habilitado_fiado', 50000.00, 12100.00),
    ('Juan Pérez',    'Vecino esquina',     '280-4559988', 'solo_saldo_favor',     0.00, -1500.00);

-- 8. Apertura de Turnos de Caja (PC-1 y PC-2 operando en simultáneo)
INSERT INTO turnos_caja (terminal_id, usuario_id, monto_inicial_efectivo, estado) VALUES
    ('PC-1', 1, 50000.00, 'abierta'),
    ('PC-2', 4, 30000.00, 'abierta');

-- 9. Ventas Simuladas (Mostrador, Promo + Efectivo 15%, Débito 10% y Fiado 0%)
-- Venta 1 (PC-1): Promo 3x Cervezas ($5700, gana promo sobre -15%) + 2kg Asado ($35200 - 15% = $29920)
INSERT INTO ventas (turno_caja_id, usuario_id, cliente_id, tipo_precio, total_venta) VALUES
    (1, 1, NULL, 'minorista', 35620.00);
INSERT INTO detalle_ventas (
    venta_id, producto_id, promocion_id, cantidad,
    precio_lista_unitario, precio_unitario_aplicado, descuento_medio_pago,
    costo_historico, subtotal
) VALUES
    (1, 4, 1,    3.000,  2250.00,  1900.00,    0.00,  1450.00,  5700.00),
    (1, 2, NULL, 2.000, 17600.00, 14960.00, 5280.00, 12668.92, 29920.00);
INSERT INTO pagos_venta (venta_id, medio_pago, monto, descuento_aplicado) VALUES
    (1, 'efectivo', 35620.00, 5280.00);
UPDATE productos SET stock_actual = stock_actual - 3 WHERE id = 4;
UPDATE productos SET stock_actual = stock_actual - 2 WHERE id = 2;

-- Venta 2 (PC-2): 1kg Nalga ($20450) + 1 Gaseosa ($3000) pagado con Débito (-10% = -$2345)
INSERT INTO ventas (turno_caja_id, usuario_id, cliente_id, tipo_precio, total_venta) VALUES
    (2, 4, NULL, 'minorista', 21105.00);
INSERT INTO detalle_ventas (
    venta_id, producto_id, promocion_id, cantidad,
    precio_lista_unitario, precio_unitario_aplicado, descuento_medio_pago,
    costo_historico, subtotal
) VALUES
    (2, 1, NULL, 1.000, 20450.00, 18405.00, 2045.00, 12668.92, 18405.00),
    (2, 5, NULL, 1.000,  3000.00,  2700.00,  300.00,  2100.00,  2700.00);
INSERT INTO pagos_venta (venta_id, medio_pago, monto, descuento_aplicado, referencia_posnet) VALUES
    (2, 'debito', 21105.00, 2345.00, 'LOTE-014-CUPON-882');
UPDATE productos SET stock_actual = stock_actual - 1 WHERE id = 1;
UPDATE productos SET stock_actual = stock_actual - 1 WHERE id = 5;

-- Venta 3 (PC-1): Venta fiada a Carlos Gómez (Cuenta Corriente, sin descuento por medio de pago)
INSERT INTO ventas (turno_caja_id, usuario_id, cliente_id, tipo_precio, total_venta) VALUES
    (1, 1, 1, 'minorista', 12100.00);
INSERT INTO detalle_ventas (
    venta_id, producto_id, promocion_id, cantidad,
    precio_lista_unitario, precio_unitario_aplicado, descuento_medio_pago,
    costo_historico, subtotal
) VALUES
    (3, 3, NULL, 1.000, 12100.00, 12100.00, 0.00, 12668.92, 12100.00);
INSERT INTO pagos_venta (venta_id, medio_pago, monto, descuento_aplicado) VALUES
    (3, 'cuenta_corriente', 12100.00, 0.00);
UPDATE productos SET stock_actual = stock_actual - 1 WHERE id = 3;
UPDATE clientes SET saldo_actual = saldo_actual + 12100.00 WHERE id = 1;

INSERT INTO movimientos_cuenta_cliente (cliente_id, venta_id, turno_caja_id, usuario_id, tipo_movimiento, monto, saldo_resultante, observacion) VALUES
    (1, 3, 1, 1, 'cargo_fiado', 12100.00, 37550.00, 'Compra 1kg carne picada');

-- 10. Gastos Operativos (Energía de los 23 equipos de frío e insumos)
INSERT INTO movimientos_caja (turno_caja_id, usuario_id, tipo_movimiento, categoria_gasto, descripcion, medio_pago, monto) VALUES
    (1, 1, 'gasto_operativo', 'Energia_Frio', 'Pago parcial factura luz cámaras y 18 heladeras', 'transferencia', 185000.00),
    (1, 1, 'gasto_operativo', 'Insumos',      'Rollos de bolsas camiseta y papel film carnicería', 'efectivo',       18500.00);

-- 11. Auditoría de Precios (Tabla historial_precios v1.1+)
INSERT INTO historial_precios (producto_id, usuario_id, compra_id, costo_anterior, costo_nuevo, precio_minorista_anterior, precio_minorista_nuevo, motivo) VALUES
    (1, 1, 1, 11800.00, 12668.92, 19000.00, 20450.00, 'Compra #1 - Desposte Media Res'),
    (4, 1, 2,  1320.00,  1450.00,  2050.00,  2250.00, 'Compra #2 - Distribuidora Bebidas Sur');

-- 12. Solicitud de clave pendiente de aprobación y log de auditoría (v1.2)
INSERT INTO solicitudes_seguridad (usuario_id, tipo, estado) VALUES
    (3, 'recuperacion_password', 'pendiente_aprobacion'); -- Operador Caja 2 pidió blanqueo de clave

INSERT INTO logs_auditoria (usuario_id, terminal_id, accion, tabla_afectada, registro_id, detalle_json, ip_origen) VALUES
    (1, 'PC-1', 'ALTA_CAJERO', 'usuarios', 2, '{"username": "caja1", "rol": "cajero"}', '192.168.1.10');

COMMIT;
