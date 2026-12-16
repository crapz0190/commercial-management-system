-- ============================================================================
-- SISTEMA DE GESTIÓN COMERCIAL POLIRUBRO (MVP v1.3)
-- Motor: PostgreSQL 15+
-- Archivo: database/schema.sql
-- ============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- 1. SEGURIDAD, OPERADORES Y RECUPERACIÓN CON APROBACIÓN ADMIN
-- ----------------------------------------------------------------------------
CREATE TABLE usuarios (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(150) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,      -- Hash Argon2id / Bcrypt
    rol VARCHAR(20) NOT NULL CHECK (rol IN ('admin', 'cajero')),
    creado_por INT REFERENCES usuarios(id),   -- NULL en el admin raíz; ID del admin en cajeros
    email_verificado BOOLEAN NOT NULL DEFAULT FALSE,
    activo BOOLEAN NOT NULL DEFAULT TRUE,     -- Baja lógica (Soft Delete), nunca DELETE físico
    ultimo_acceso TIMESTAMPTZ,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE solicitudes_seguridad (
    id SERIAL PRIMARY KEY,
    usuario_id INT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    tipo VARCHAR(30) NOT NULL CHECK (tipo IN ('verificacion_email', 'recuperacion_password')),
    estado VARCHAR(25) NOT NULL DEFAULT 'pendiente_aprobacion' CHECK (
        estado IN ('pendiente_aprobacion', 'aprobada', 'rechazada', 'completada', 'expirada')
    ),
    aprobado_por INT REFERENCES usuarios(id), -- NULL hasta que un admin autorice la solicitud
    token_hash VARCHAR(255) UNIQUE,           -- NULL mientras esté pendiente; se genera recién al aprobar
    expira_en TIMESTAMPTZ,
    motivo_rechazo VARCHAR(200),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resuelto_en TIMESTAMPTZ
);

-- ----------------------------------------------------------------------------
-- 2. CATÁLOGO MULTI-FORMATO (EAN-13, Internos, PLU Balanza) Y PROMOCIONES
-- ----------------------------------------------------------------------------
CREATE TABLE categorias (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(80) UNIQUE NOT NULL, -- Ej: Carnicería, Bebidas, Almacén, Lácteos, Verdulería
    margen_default_pct NUMERIC(5,2) NOT NULL DEFAULT 30.00
);

CREATE TABLE proveedores (
    id SERIAL PRIMARY KEY,
    razon_social VARCHAR(120) NOT NULL,
    cuit VARCHAR(20) UNIQUE,
    telefono VARCHAR(30),
    activo BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE productos (
    id SERIAL PRIMARY KEY,
    codigo_barras VARCHAR(50) UNIQUE,        -- EAN-13 o código interno corto (ej. INT-001)
    plu_balanza VARCHAR(10) UNIQUE,          -- Código PLU para carnicería/verdulería/fiambres
    nombre VARCHAR(150) NOT NULL,
    categoria_id INT NOT NULL REFERENCES categorias(id),
    proveedor_id INT REFERENCES proveedores(id),
    tipo_unidad VARCHAR(15) NOT NULL CHECK (tipo_unidad IN ('unidad', 'kg', 'litro')),
    costo_unitario_actual NUMERIC(12,2) NOT NULL DEFAULT 0.00 CHECK (costo_unitario_actual >= 0),
    alicuota_iva NUMERIC(4,2) NOT NULL DEFAULT 21.00 CHECK (alicuota_iva IN (0.00, 10.50, 21.00)),
    margen_objetivo_pct NUMERIC(5,2) NOT NULL DEFAULT 30.00,
    precio_minorista NUMERIC(12,2) NOT NULL CHECK (precio_minorista >= 0),
    precio_mayorista NUMERIC(12,2) CHECK (precio_mayorista >= 0),
    stock_actual NUMERIC(12,3) NOT NULL DEFAULT 0.000 CHECK (stock_actual >= 0), -- Blindaje RN-02
    stock_minimo NUMERIC(12,3) NOT NULL DEFAULT 0.000 CHECK (stock_minimo >= 0),
    aplica_descuento_medio_pago BOOLEAN NOT NULL DEFAULT TRUE, -- Permite excluir artículos sin margen (ej. cigarrillos)
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Cabecera flexible de promociones (soporta 2x, 3x, 4x, combos y trazabilidad histórica)
CREATE TABLE promociones (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(120) NOT NULL,                 -- Ej: "Promo 3x Cerveza", "Combo Fernet + Coca", "2kg Milanesa"
    tipo_promo VARCHAR(25) NOT NULL CHECK (
        tipo_promo IN ('cantidad_mismo_producto', 'combo_productos', 'descuento_porcentaje')
    ),
    precio_promocional_total NUMERIC(12,2) CHECK (precio_promocional_total > 0),
    descuento_porcentaje NUMERIC(5,2) CHECK (descuento_porcentaje > 0 AND descuento_porcentaje <= 100),
    solo_efectivo_transferencia BOOLEAN NOT NULL DEFAULT TRUE, -- Regla RN-03 (medios habilitados en config_medios_pago)
    fecha_inicio TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    fecha_fin TIMESTAMPTZ,                        -- NULL = vigente hasta nuevo aviso
    activa BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT chk_tipo_beneficio_promo CHECK (
        (precio_promocional_total IS NOT NULL AND descuento_porcentaje IS NULL) OR
        (precio_promocional_total IS NULL AND descuento_porcentaje IS NOT NULL)
    )
);

-- Detalle de productos y cantidades mínimas que activan cada promoción
CREATE TABLE detalle_promociones (
    id SERIAL PRIMARY KEY,
    promocion_id INT NOT NULL REFERENCES promociones(id) ON DELETE CASCADE,
    producto_id INT NOT NULL REFERENCES productos(id),
    cantidad_requerida NUMERIC(10,3) NOT NULL CHECK (cantidad_requerida > 0),
    UNIQUE (promocion_id, producto_id)
);

-- ----------------------------------------------------------------------------
-- 3. COMPRAS FISCALES (Facturas A, B, C), AUDITORÍA DE PRECIOS Y AJUSTES DE STOCK
-- ----------------------------------------------------------------------------
CREATE TABLE compras (
    id SERIAL PRIMARY KEY,
    proveedor_id INT NOT NULL REFERENCES proveedores(id),
    usuario_id INT NOT NULL REFERENCES usuarios(id),
    tipo_comprobante CHAR(1) NOT NULL CHECK (tipo_comprobante IN ('A', 'B', 'C', 'X')),
    numero_comprobante VARCHAR(40) NOT NULL,
    fecha_compra DATE NOT NULL DEFAULT CURRENT_DATE,
    subtotal_neto NUMERIC(12,2) NOT NULL CHECK (subtotal_neto >= 0),
    descuento_global NUMERIC(12,2) NOT NULL DEFAULT 0.00,
    percepciones_iva_iibb NUMERIC(12,2) NOT NULL DEFAULT 0.00,
    impuestos_internos NUMERIC(12,2) NOT NULL DEFAULT 0.00,
    total_factura NUMERIC(12,2) NOT NULL CHECK (total_factura >= 0),
    estado VARCHAR(15) NOT NULL DEFAULT 'activa' CHECK (estado IN ('activa', 'anulada')),
    anulada_por INT REFERENCES usuarios(id),
    motivo_anulacion VARCHAR(250),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE detalle_compras (
    id SERIAL PRIMARY KEY,
    compra_id INT NOT NULL REFERENCES compras(id) ON DELETE CASCADE,
    producto_id INT NOT NULL REFERENCES productos(id),
    cantidad NUMERIC(12,3) NOT NULL CHECK (cantidad > 0),
    costo_unitario_facturado NUMERIC(12,2) NOT NULL CHECK (costo_unitario_facturado >= 0),
    costo_real_calculado NUMERIC(12,2) NOT NULL CHECK (costo_real_calculado >= 0)
);

-- Caja negra de auditoría y reversión de precios ante errores de carga o aumentos masivos
CREATE TABLE historial_precios (
    id SERIAL PRIMARY KEY,
    producto_id INT NOT NULL REFERENCES productos(id),
    usuario_id INT NOT NULL REFERENCES usuarios(id),
    compra_id INT REFERENCES compras(id), -- NULL si fue ajuste manual o masivo por rubro/proveedor
    costo_anterior NUMERIC(12,2) NOT NULL,
    costo_nuevo NUMERIC(12,2) NOT NULL,
    precio_minorista_anterior NUMERIC(12,2) NOT NULL,
    precio_minorista_nuevo NUMERIC(12,2) NOT NULL,
    motivo VARCHAR(100) NOT NULL, -- Ej: 'Compra #45', 'Anulación Compra #45', 'Ajuste manual'
    fecha_cambio TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE ajustes_stock (
    id SERIAL PRIMARY KEY,
    producto_id INT NOT NULL REFERENCES productos(id),
    usuario_id INT NOT NULL REFERENCES usuarios(id),
    motivo VARCHAR(30) NOT NULL CHECK (motivo IN ('merma_vencimiento', 'desposte_hueso_grasa', 'rotura', 'conteo_fisico')),
    cantidad_ajuste NUMERIC(12,3) NOT NULL, -- Negativo para bajas, positivo para hallazgos
    observacion TEXT,
    fecha_ajuste TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ----------------------------------------------------------------------------
-- 4. MÓDULO DE DESPOSTE DE CARNICERÍA (Esquema Excel Media Res)
-- ----------------------------------------------------------------------------
CREATE TABLE lotes_desposte (
    id SERIAL PRIMARY KEY,
    compra_id INT REFERENCES compras(id),
    usuario_id INT NOT NULL REFERENCES usuarios(id),
    fecha_desposte DATE NOT NULL DEFAULT CURRENT_DATE,
    peso_bruto_factura_kg NUMERIC(10,3) NOT NULL CHECK (peso_bruto_factura_kg > 0),
    costo_total_lote NUMERIC(12,2) NOT NULL CHECK (costo_total_lote > 0),
    peso_limpio_vendible_kg NUMERIC(10,3) NOT NULL CHECK (peso_limpio_vendible_kg > 0),
    merma_kg NUMERIC(10,3) GENERATED ALWAYS AS (peso_bruto_factura_kg - peso_limpio_vendible_kg) STORED,
    costo_real_kg_limpio NUMERIC(12,2) GENERATED ALWAYS AS (ROUND(costo_total_lote / peso_limpio_vendible_kg, 2)) STORED
);

CREATE TABLE detalle_desposte (
    id SERIAL PRIMARY KEY,
    lote_id INT NOT NULL REFERENCES lotes_desposte(id) ON DELETE CASCADE,
    producto_id INT NOT NULL REFERENCES productos(id), -- Corte: Nalga, Asado, Vacío, Picada, etc.
    peso_obtenido_kg NUMERIC(10,3) NOT NULL CHECK (peso_obtenido_kg > 0),
    cantidad_piezas INT DEFAULT 0,
    margen_aplicado_pct NUMERIC(5,2) NOT NULL,        -- Permite negativos (ej. -5% en picada)
    precio_venta_kg_sugerido NUMERIC(12,2) NOT NULL,
    precio_venta_kg_confirmado NUMERIC(12,2) NOT NULL
);

-- ----------------------------------------------------------------------------
-- 5. CONFIGURACIÓN FINANCIERA, CLIENTES Y CUENTA CORRIENTE (FIADOS)
-- ----------------------------------------------------------------------------
CREATE TABLE config_medios_pago (
    medio_pago VARCHAR(20) PRIMARY KEY,
    descripcion VARCHAR(60) NOT NULL,
    comision_bancaria_pct NUMERIC(5,2) NOT NULL DEFAULT 0.00 CHECK (comision_bancaria_pct >= 0),
    porcentaje_descuento NUMERIC(5,2) NOT NULL DEFAULT 0.00 CHECK (porcentaje_descuento >= 0 AND porcentaje_descuento <= 100),
    dias_acreditacion INT NOT NULL DEFAULT 0 CHECK (dias_acreditacion >= 0),
    permite_promociones BOOLEAN NOT NULL DEFAULT FALSE,
    activo BOOLEAN NOT NULL DEFAULT TRUE
);

-- Carga inicial de reglas financieras del comercio (Débito 0.8%+IVA=0.97%, Crédito 1.8%+IVA=2.18%)
INSERT INTO config_medios_pago (medio_pago, descripcion, comision_bancaria_pct, porcentaje_descuento, dias_acreditacion, permite_promociones) VALUES
    ('efectivo',         'Efectivo en Caja',           0.00, 15.00, 0,  TRUE),
    ('transferencia',    'Transferencia Bancaria/CVU', 0.00, 10.00, 0,  TRUE),
    ('debito',           'Tarjeta de Débito (Posnet)', 0.97, 10.00, 1,  TRUE),
    ('credito_1_cuota',  'Tarjeta Crédito 1 Cuota',    2.18,  0.00, 10, FALSE),
    ('qr',               'Pago QR (Posnet)',           0.97,  0.00, 0,  FALSE),
    ('cuenta_corriente', 'Fiado / Cuenta Corriente',   0.00,  0.00, 0,  FALSE),
    ('saldo_a_favor',    'Uso de Saldo a Favor',       0.00,  0.00, 0,  FALSE);

CREATE TABLE clientes (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(120) NOT NULL,
    apodo_referencia VARCHAR(80),
    telefono VARCHAR(30) UNIQUE,
    nivel_confianza VARCHAR(25) NOT NULL DEFAULT 'solo_saldo_favor'
        CHECK (nivel_confianza IN ('habilitado_fiado', 'solo_saldo_favor', 'bloqueado')),
    limite_credito NUMERIC(12,2) NOT NULL DEFAULT 0.00 CHECK (limite_credito >= 0),
    saldo_actual NUMERIC(12,2) NOT NULL DEFAULT 0.00, -- Positivo = Nos debe (fiado) | Negativo = Saldo a favor
    creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE turnos_caja (
    id SERIAL PRIMARY KEY,
    terminal_id VARCHAR(15) NOT NULL CHECK (terminal_id IN ('PC-1', 'PC-2', 'PC-3')),
    usuario_id INT NOT NULL REFERENCES usuarios(id),
    fecha_apertura TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    monto_inicial_efectivo NUMERIC(12,2) NOT NULL DEFAULT 0.00 CHECK (monto_inicial_efectivo >= 0),
    fecha_cierre TIMESTAMPTZ,
    efectivo_declarado_cierre NUMERIC(12,2),
    estado VARCHAR(15) NOT NULL DEFAULT 'abierta' CHECK (estado IN ('abierta', 'cerrada'))
);

-- ----------------------------------------------------------------------------
-- 6. VENTAS CONCURRENTES, PAGOS MIXTOS Y LIBRO MAYOR DE CLIENTES
-- ----------------------------------------------------------------------------
CREATE TABLE ventas (
    id SERIAL PRIMARY KEY,
    turno_caja_id INT NOT NULL REFERENCES turnos_caja(id),
    usuario_id INT NOT NULL REFERENCES usuarios(id),
    cliente_id INT REFERENCES clientes(id),         -- Opcional en venta rápida, obligatorio en fiados
    fecha_hora TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    tipo_precio VARCHAR(15) NOT NULL DEFAULT 'minorista' CHECK (tipo_precio IN ('minorista', 'mayorista')),
    total_venta NUMERIC(12,2) NOT NULL CHECK (total_venta >= 0),
    estado VARCHAR(15) NOT NULL DEFAULT 'completada' CHECK (estado IN ('completada', 'anulada'))
);

CREATE TABLE detalle_ventas (
    id SERIAL PRIMARY KEY,
    venta_id INT NOT NULL REFERENCES ventas(id) ON DELETE CASCADE,
    producto_id INT NOT NULL REFERENCES productos(id),
    promocion_id INT REFERENCES promociones(id),      -- Trazabilidad de qué promo exacta se aplicó
    cantidad NUMERIC(12,3) NOT NULL CHECK (cantidad > 0),
    precio_unitario_aplicado NUMERIC(12,2) NOT NULL CHECK (precio_unitario_aplicado >= 0),
    costo_historico NUMERIC(12,2) NOT NULL CHECK (costo_historico >= 0), -- Vital para Analítica BI
    subtotal NUMERIC(12,2) NOT NULL CHECK (subtotal >= 0)
);

CREATE TABLE pagos_venta (
    id SERIAL PRIMARY KEY,
    venta_id INT NOT NULL REFERENCES ventas(id) ON DELETE CASCADE,
    medio_pago VARCHAR(20) NOT NULL REFERENCES config_medios_pago(medio_pago),
    monto NUMERIC(12,2) NOT NULL CHECK (monto > 0),
    descuento_aplicado NUMERIC(12,2) NOT NULL DEFAULT 0.00 CHECK (descuento_aplicado >= 0),
    referencia_posnet VARCHAR(50) -- Lote/Cupón para cruzar el Posnet único al cierre del día
);

CREATE TABLE movimientos_cuenta_cliente (
    id SERIAL PRIMARY KEY,
    cliente_id INT NOT NULL REFERENCES clientes(id),
    venta_id INT REFERENCES ventas(id),            -- NULL si es una entrega de dinero suelta
    turno_caja_id INT NOT NULL REFERENCES turnos_caja(id),
    usuario_id INT NOT NULL REFERENCES usuarios(id),
    tipo_movimiento VARCHAR(25) NOT NULL CHECK (
        tipo_movimiento IN ('cargo_fiado', 'abono_pago', 'saldo_favor_devolucion', 'uso_saldo_favor')
    ),
    monto NUMERIC(12,2) NOT NULL CHECK (monto > 0),
    saldo_resultante NUMERIC(12,2) NOT NULL,
    observacion VARCHAR(200),
    fecha_hora TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE movimientos_caja (
    id SERIAL PRIMARY KEY,
    turno_caja_id INT NOT NULL REFERENCES turnos_caja(id),
    usuario_id INT NOT NULL REFERENCES usuarios(id),
    tipo_movimiento VARCHAR(20) NOT NULL CHECK (tipo_movimiento IN ('gasto_operativo', 'retiro_dueno', 'cobro_fiado')),
    categoria_gasto VARCHAR(50), -- Ej: 'Energia_Frio', 'Flete', 'Insumos', 'Impuestos'
    descripcion VARCHAR(200) NOT NULL,
    medio_pago VARCHAR(20) NOT NULL DEFAULT 'efectivo' REFERENCES config_medios_pago(medio_pago),
    monto NUMERIC(12,2) NOT NULL CHECK (monto > 0),
    fecha_hora TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ----------------------------------------------------------------------------
-- 7. AUDITORÍA INMUTABLE DE OPERACIONES CRÍTICAS (Seguridad Interna)
-- ----------------------------------------------------------------------------
CREATE TABLE logs_auditoria (
    id SERIAL PRIMARY KEY,
    usuario_id INT REFERENCES usuarios(id),
    terminal_id VARCHAR(15),
    accion VARCHAR(50) NOT NULL,        -- Ej: 'ANULAR_VENTA', 'APROBAR_CLAVE', 'BAJA_CAJERO', 'AJUSTE_STOCK'
    tabla_afectada VARCHAR(50) NOT NULL,
    registro_id INT,
    detalle_json JSONB,
    ip_origen VARCHAR(45),
    fecha_hora TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ----------------------------------------------------------------------------
-- 8. ÍNDICES PARA VELOCIDAD EN MOSTRADOR Y CONSULTAS ANALÍTICAS (BI)
-- ----------------------------------------------------------------------------
CREATE INDEX idx_usuarios_email ON usuarios(email);
CREATE INDEX idx_solicitudes_pendientes ON solicitudes_seguridad(estado) WHERE estado = 'pendiente_aprobacion';
CREATE INDEX idx_productos_codigo_barras ON productos(codigo_barras);
CREATE INDEX idx_productos_plu ON productos(plu_balanza);
CREATE INDEX idx_promociones_activas ON promociones(activa, fecha_inicio, fecha_fin);
CREATE INDEX idx_detalle_promociones_producto ON detalle_promociones(producto_id);
CREATE INDEX idx_compras_estado ON compras(estado);
CREATE INDEX idx_historial_precios_producto ON historial_precios(producto_id, fecha_cambio DESC);
CREATE INDEX idx_ventas_fecha ON ventas(fecha_hora);
CREATE INDEX idx_detalle_ventas_producto ON detalle_ventas(producto_id);
CREATE INDEX idx_pagos_venta_medio ON pagos_venta(medio_pago);
CREATE INDEX idx_mov_cuenta_cliente ON movimientos_cuenta_cliente(cliente_id, fecha_hora);
CREATE INDEX idx_auditoria_fecha ON logs_auditoria(fecha_hora DESC);

COMMIT;
