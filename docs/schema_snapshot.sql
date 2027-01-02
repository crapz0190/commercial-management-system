-- ============================================================================
-- SNAPSHOT DE REFERENCIA (SOLO LECTURA) — NO EDITAR NI EJECUTAR DIRECTAMENTE
-- Fuente de verdad: database/schema.sql + database/migrations/*.sql + database/views_analiticas.sql
-- Regenerar tras aplicar nuevas migraciones con scripts/migrate.py
-- ============================================================================

--
-- PostgreSQL database dump
--


-- Dumped from database version 17.12 (Debian 17.12-0+deb13u1)
-- Dumped by pg_dump version 17.12 (Debian 17.12-0+deb13u1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

-- *not* creating schema, since initdb creates it


--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS '';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: ajustes_stock; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ajustes_stock (
    id integer NOT NULL,
    producto_id integer NOT NULL,
    usuario_id integer NOT NULL,
    motivo character varying(30) NOT NULL,
    cantidad_ajuste numeric(12,3) NOT NULL,
    observacion text,
    fecha_ajuste timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ajustes_stock_motivo_check CHECK (((motivo)::text = ANY ((ARRAY['merma_vencimiento'::character varying, 'desposte_hueso_grasa'::character varying, 'rotura'::character varying, 'conteo_fisico'::character varying])::text[]))),
    CONSTRAINT chk_ajustes_stock_no_cero CHECK ((cantidad_ajuste <> (0)::numeric))
);


--
-- Name: ajustes_stock_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ajustes_stock_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ajustes_stock_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ajustes_stock_id_seq OWNED BY public.ajustes_stock.id;


--
-- Name: categorias; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.categorias (
    id integer NOT NULL,
    nombre character varying(80) NOT NULL,
    margen_default_pct numeric(5,2) DEFAULT 30.00 NOT NULL,
    CONSTRAINT chk_categorias_margen_default_rango CHECK (((margen_default_pct > ('-100'::integer)::numeric) AND (margen_default_pct < (100)::numeric)))
);


--
-- Name: categorias_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.categorias_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: categorias_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.categorias_id_seq OWNED BY public.categorias.id;


--
-- Name: clientes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.clientes (
    id integer NOT NULL,
    nombre character varying(120) NOT NULL,
    apodo_referencia character varying(80),
    telefono character varying(30),
    nivel_confianza character varying(25) DEFAULT 'solo_saldo_favor'::character varying NOT NULL,
    limite_credito numeric(12,2) DEFAULT 0.00 NOT NULL,
    saldo_actual numeric(12,2) DEFAULT 0.00 NOT NULL,
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    CONSTRAINT clientes_limite_credito_check CHECK ((limite_credito >= (0)::numeric)),
    CONSTRAINT clientes_nivel_confianza_check CHECK (((nivel_confianza)::text = ANY ((ARRAY['habilitado_fiado'::character varying, 'solo_saldo_favor'::character varying, 'bloqueado'::character varying])::text[])))
);


--
-- Name: clientes_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.clientes_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: clientes_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.clientes_id_seq OWNED BY public.clientes.id;


--
-- Name: compras; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.compras (
    id integer NOT NULL,
    proveedor_id integer NOT NULL,
    usuario_id integer NOT NULL,
    tipo_comprobante character(1) NOT NULL,
    numero_comprobante character varying(40) NOT NULL,
    fecha_compra date DEFAULT CURRENT_DATE NOT NULL,
    subtotal_neto numeric(12,2) NOT NULL,
    descuento_global numeric(12,2) DEFAULT 0.00 NOT NULL,
    percepciones_iva_iibb numeric(12,2) DEFAULT 0.00 NOT NULL,
    impuestos_internos numeric(12,2) DEFAULT 0.00 NOT NULL,
    total_factura numeric(12,2) NOT NULL,
    estado character varying(15) DEFAULT 'activa'::character varying NOT NULL,
    anulada_por integer,
    motivo_anulacion character varying(250),
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    anulada_en timestamp with time zone,
    fecha_vencimiento date,
    CONSTRAINT chk_compras_estado_anulacion CHECK (((((estado)::text = 'activa'::text) AND (anulada_por IS NULL) AND (anulada_en IS NULL) AND (motivo_anulacion IS NULL)) OR (((estado)::text = 'anulada'::text) AND (anulada_por IS NOT NULL) AND (anulada_en IS NOT NULL) AND (motivo_anulacion IS NOT NULL)))),
    CONSTRAINT chk_compras_fecha_vencimiento CHECK (((fecha_vencimiento IS NULL) OR (fecha_vencimiento >= fecha_compra))),
    CONSTRAINT chk_compras_montos_no_negativos CHECK (((descuento_global >= (0)::numeric) AND (percepciones_iva_iibb >= (0)::numeric) AND (impuestos_internos >= (0)::numeric))),
    CONSTRAINT compras_estado_check CHECK (((estado)::text = ANY ((ARRAY['activa'::character varying, 'anulada'::character varying])::text[]))),
    CONSTRAINT compras_subtotal_neto_check CHECK ((subtotal_neto >= (0)::numeric)),
    CONSTRAINT compras_tipo_comprobante_check CHECK ((tipo_comprobante = ANY (ARRAY['A'::bpchar, 'B'::bpchar, 'C'::bpchar, 'X'::bpchar]))),
    CONSTRAINT compras_total_factura_check CHECK ((total_factura >= (0)::numeric))
);


--
-- Name: compras_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.compras_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: compras_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.compras_id_seq OWNED BY public.compras.id;


--
-- Name: config_medios_pago; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.config_medios_pago (
    medio_pago character varying(20) NOT NULL,
    descripcion character varying(60) NOT NULL,
    comision_bancaria_pct numeric(5,2) DEFAULT 0.00 NOT NULL,
    porcentaje_descuento numeric(5,2) DEFAULT 0.00 NOT NULL,
    dias_acreditacion integer DEFAULT 0 NOT NULL,
    permite_promociones boolean DEFAULT false NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    CONSTRAINT config_medios_pago_comision_bancaria_pct_check CHECK ((comision_bancaria_pct >= (0)::numeric)),
    CONSTRAINT config_medios_pago_dias_acreditacion_check CHECK ((dias_acreditacion >= 0)),
    CONSTRAINT config_medios_pago_porcentaje_descuento_check CHECK (((porcentaje_descuento >= (0)::numeric) AND (porcentaje_descuento <= (100)::numeric)))
);


--
-- Name: detalle_compras; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.detalle_compras (
    id integer NOT NULL,
    compra_id integer NOT NULL,
    producto_id integer NOT NULL,
    cantidad numeric(12,3) NOT NULL,
    costo_unitario_facturado numeric(12,2) NOT NULL,
    costo_real_calculado numeric(12,2) NOT NULL,
    CONSTRAINT detalle_compras_cantidad_check CHECK ((cantidad > (0)::numeric)),
    CONSTRAINT detalle_compras_costo_real_calculado_check CHECK ((costo_real_calculado >= (0)::numeric)),
    CONSTRAINT detalle_compras_costo_unitario_facturado_check CHECK ((costo_unitario_facturado >= (0)::numeric))
);


--
-- Name: detalle_compras_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.detalle_compras_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: detalle_compras_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.detalle_compras_id_seq OWNED BY public.detalle_compras.id;


--
-- Name: detalle_desposte; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.detalle_desposte (
    id integer NOT NULL,
    lote_id integer NOT NULL,
    producto_id integer NOT NULL,
    peso_obtenido_kg numeric(10,3) NOT NULL,
    cantidad_piezas integer DEFAULT 0,
    margen_aplicado_pct numeric(5,2) NOT NULL,
    precio_venta_kg_sugerido numeric(12,2) NOT NULL,
    precio_venta_kg_confirmado numeric(12,2) NOT NULL,
    CONSTRAINT chk_detalle_desposte_margen_rango CHECK (((margen_aplicado_pct > ('-100'::integer)::numeric) AND (margen_aplicado_pct < (100)::numeric))),
    CONSTRAINT chk_detalle_desposte_valores CHECK (((cantidad_piezas >= 0) AND (precio_venta_kg_sugerido >= (0)::numeric) AND (precio_venta_kg_confirmado >= (0)::numeric))),
    CONSTRAINT detalle_desposte_peso_obtenido_kg_check CHECK ((peso_obtenido_kg > (0)::numeric))
);


--
-- Name: detalle_desposte_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.detalle_desposte_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: detalle_desposte_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.detalle_desposte_id_seq OWNED BY public.detalle_desposte.id;


--
-- Name: detalle_promociones; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.detalle_promociones (
    id integer NOT NULL,
    promocion_id integer NOT NULL,
    producto_id integer NOT NULL,
    cantidad_requerida numeric(10,3) NOT NULL,
    CONSTRAINT detalle_promociones_cantidad_requerida_check CHECK ((cantidad_requerida > (0)::numeric))
);


--
-- Name: detalle_promociones_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.detalle_promociones_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: detalle_promociones_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.detalle_promociones_id_seq OWNED BY public.detalle_promociones.id;


--
-- Name: detalle_ventas; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.detalle_ventas (
    id integer NOT NULL,
    venta_id integer NOT NULL,
    producto_id integer NOT NULL,
    promocion_id integer,
    cantidad numeric(12,3) NOT NULL,
    precio_unitario_aplicado numeric(12,2) NOT NULL,
    costo_historico numeric(12,2) NOT NULL,
    subtotal numeric(12,2) NOT NULL,
    precio_lista_unitario numeric(12,2) NOT NULL,
    descuento_medio_pago numeric(12,2) DEFAULT 0.00 NOT NULL,
    CONSTRAINT chk_detalle_ventas_lista_desc CHECK (((precio_lista_unitario >= (0)::numeric) AND (descuento_medio_pago >= (0)::numeric))),
    CONSTRAINT detalle_ventas_cantidad_check CHECK ((cantidad > (0)::numeric)),
    CONSTRAINT detalle_ventas_costo_historico_check CHECK ((costo_historico >= (0)::numeric)),
    CONSTRAINT detalle_ventas_precio_unitario_aplicado_check CHECK ((precio_unitario_aplicado >= (0)::numeric)),
    CONSTRAINT detalle_ventas_subtotal_check CHECK ((subtotal >= (0)::numeric))
);


--
-- Name: detalle_ventas_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.detalle_ventas_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: detalle_ventas_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.detalle_ventas_id_seq OWNED BY public.detalle_ventas.id;


--
-- Name: historial_precios; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.historial_precios (
    id integer NOT NULL,
    producto_id integer NOT NULL,
    usuario_id integer NOT NULL,
    compra_id integer,
    costo_anterior numeric(12,2) NOT NULL,
    costo_nuevo numeric(12,2) NOT NULL,
    precio_minorista_anterior numeric(12,2) NOT NULL,
    precio_minorista_nuevo numeric(12,2) NOT NULL,
    motivo character varying(100) NOT NULL,
    fecha_cambio timestamp with time zone DEFAULT now() NOT NULL,
    precio_mayorista_anterior numeric(12,2),
    precio_mayorista_nuevo numeric(12,2)
);


--
-- Name: historial_precios_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.historial_precios_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: historial_precios_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.historial_precios_id_seq OWNED BY public.historial_precios.id;


--
-- Name: idempotency_keys; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.idempotency_keys (
    clave character varying(128) NOT NULL,
    usuario_id integer NOT NULL,
    endpoint character varying(100) NOT NULL,
    request_hash character(64) NOT NULL,
    venta_id integer,
    response_json jsonb,
    creado_en timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: logs_auditoria; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.logs_auditoria (
    id integer NOT NULL,
    usuario_id integer,
    terminal_id character varying(15),
    accion character varying(50) NOT NULL,
    tabla_afectada character varying(50) NOT NULL,
    registro_id integer,
    detalle_json jsonb,
    ip_origen character varying(45),
    fecha_hora timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: logs_auditoria_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.logs_auditoria_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: logs_auditoria_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.logs_auditoria_id_seq OWNED BY public.logs_auditoria.id;


--
-- Name: lotes_desposte; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.lotes_desposte (
    id integer NOT NULL,
    compra_id integer,
    usuario_id integer NOT NULL,
    fecha_desposte date DEFAULT CURRENT_DATE NOT NULL,
    peso_bruto_factura_kg numeric(10,3) NOT NULL,
    costo_total_lote numeric(12,2) NOT NULL,
    peso_limpio_vendible_kg numeric(10,3) NOT NULL,
    merma_kg numeric(10,3) GENERATED ALWAYS AS ((peso_bruto_factura_kg - peso_limpio_vendible_kg)) STORED,
    costo_real_kg_limpio numeric(12,2) GENERATED ALWAYS AS (round((costo_total_lote / peso_limpio_vendible_kg), 2)) STORED,
    CONSTRAINT chk_desposte_peso_limpio CHECK ((peso_limpio_vendible_kg <= peso_bruto_factura_kg)),
    CONSTRAINT lotes_desposte_costo_total_lote_check CHECK ((costo_total_lote > (0)::numeric)),
    CONSTRAINT lotes_desposte_peso_bruto_factura_kg_check CHECK ((peso_bruto_factura_kg > (0)::numeric)),
    CONSTRAINT lotes_desposte_peso_limpio_vendible_kg_check CHECK ((peso_limpio_vendible_kg > (0)::numeric))
);


--
-- Name: lotes_desposte_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.lotes_desposte_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: lotes_desposte_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.lotes_desposte_id_seq OWNED BY public.lotes_desposte.id;


--
-- Name: movimientos_caja; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.movimientos_caja (
    id integer NOT NULL,
    turno_caja_id integer NOT NULL,
    usuario_id integer NOT NULL,
    tipo_movimiento character varying(30) NOT NULL,
    categoria_gasto character varying(50),
    descripcion character varying(200) NOT NULL,
    medio_pago character varying(20) DEFAULT 'efectivo'::character varying NOT NULL,
    monto numeric(12,2) NOT NULL,
    fecha_hora timestamp with time zone DEFAULT now() NOT NULL,
    estado character varying(15) DEFAULT 'activa'::character varying NOT NULL,
    anulada_por integer,
    anulada_en timestamp with time zone,
    motivo_anulacion character varying(250),
    comision_pct_aplicada numeric(5,2) DEFAULT 0.00 NOT NULL,
    movimiento_cuenta_id integer,
    CONSTRAINT chk_mov_caja_comision_pct CHECK (((comision_pct_aplicada >= (0)::numeric) AND (comision_pct_aplicada <= (100)::numeric))),
    CONSTRAINT chk_mov_caja_devolucion_vinculo CHECK ((((tipo_movimiento)::text <> 'saldo_favor_devolucion'::text) OR (movimiento_cuenta_id IS NOT NULL))),
    CONSTRAINT chk_mov_caja_estado CHECK (((estado)::text = ANY ((ARRAY['activa'::character varying, 'anulada'::character varying])::text[]))),
    CONSTRAINT chk_mov_caja_estado_anulacion CHECK (((((estado)::text = 'activa'::text) AND (anulada_por IS NULL) AND (anulada_en IS NULL) AND (motivo_anulacion IS NULL)) OR (((estado)::text = 'anulada'::text) AND (anulada_por IS NOT NULL) AND (anulada_en IS NOT NULL) AND (motivo_anulacion IS NOT NULL)))),
    CONSTRAINT movimientos_caja_monto_check CHECK ((monto > (0)::numeric)),
    CONSTRAINT movimientos_caja_tipo_movimiento_check CHECK (((tipo_movimiento)::text = ANY ((ARRAY['gasto_operativo'::character varying, 'retiro_dueno'::character varying, 'cobro_fiado'::character varying, 'saldo_favor_devolucion'::character varying])::text[])))
);


--
-- Name: movimientos_caja_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.movimientos_caja_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: movimientos_caja_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.movimientos_caja_id_seq OWNED BY public.movimientos_caja.id;


--
-- Name: movimientos_cuenta_cliente; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.movimientos_cuenta_cliente (
    id integer NOT NULL,
    cliente_id integer NOT NULL,
    venta_id integer,
    turno_caja_id integer NOT NULL,
    usuario_id integer NOT NULL,
    tipo_movimiento character varying(25) NOT NULL,
    monto numeric(12,2) NOT NULL,
    saldo_resultante numeric(12,2) NOT NULL,
    observacion character varying(200),
    fecha_hora timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_mov_cuenta_tipo CHECK (((tipo_movimiento)::text = ANY ((ARRAY['cargo_fiado'::character varying, 'abono_pago'::character varying, 'saldo_favor_devolucion'::character varying, 'uso_saldo_favor'::character varying, 'reversion_anulacion'::character varying])::text[]))),
    CONSTRAINT movimientos_cuenta_cliente_monto_check CHECK ((monto > (0)::numeric))
);


--
-- Name: movimientos_cuenta_cliente_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.movimientos_cuenta_cliente_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: movimientos_cuenta_cliente_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.movimientos_cuenta_cliente_id_seq OWNED BY public.movimientos_cuenta_cliente.id;


--
-- Name: pagos_compra; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pagos_compra (
    id integer NOT NULL,
    compra_id integer NOT NULL,
    usuario_id integer NOT NULL,
    fecha_pago date NOT NULL,
    medio_pago character varying(20) NOT NULL,
    monto numeric(12,2) NOT NULL,
    referencia character varying(80),
    observacion character varying(250),
    estado character varying(15) DEFAULT 'activo'::character varying NOT NULL,
    anulado_por integer,
    anulado_en timestamp with time zone,
    motivo_anulacion character varying(250),
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT chk_pagos_compra_estado CHECK (((estado)::text = ANY ((ARRAY['activo'::character varying, 'anulado'::character varying])::text[]))),
    CONSTRAINT chk_pagos_compra_estado_anulacion CHECK (((((estado)::text = 'activo'::text) AND (anulado_por IS NULL) AND (anulado_en IS NULL) AND (motivo_anulacion IS NULL)) OR (((estado)::text = 'anulado'::text) AND (anulado_por IS NOT NULL) AND (anulado_en IS NOT NULL) AND (motivo_anulacion IS NOT NULL)))),
    CONSTRAINT chk_pagos_compra_medio_pago CHECK (((medio_pago)::text = ANY ((ARRAY['efectivo'::character varying, 'transferencia'::character varying, 'debito'::character varying, 'credito'::character varying, 'cheque'::character varying, 'otro'::character varying])::text[]))),
    CONSTRAINT chk_pagos_compra_monto CHECK ((monto > (0)::numeric))
);


--
-- Name: pagos_compra_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.pagos_compra_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: pagos_compra_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.pagos_compra_id_seq OWNED BY public.pagos_compra.id;


--
-- Name: pagos_venta; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pagos_venta (
    id integer NOT NULL,
    venta_id integer NOT NULL,
    medio_pago character varying(20) NOT NULL,
    monto numeric(12,2) NOT NULL,
    descuento_aplicado numeric(12,2) DEFAULT 0.00 NOT NULL,
    referencia_posnet character varying(50),
    comision_pct_aplicada numeric(5,2) DEFAULT 0.00 NOT NULL,
    CONSTRAINT chk_pagos_venta_comision_pct CHECK (((comision_pct_aplicada >= (0)::numeric) AND (comision_pct_aplicada <= (100)::numeric))),
    CONSTRAINT pagos_venta_descuento_aplicado_check CHECK ((descuento_aplicado >= (0)::numeric)),
    CONSTRAINT pagos_venta_monto_check CHECK ((monto > (0)::numeric))
);


--
-- Name: pagos_venta_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.pagos_venta_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: pagos_venta_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.pagos_venta_id_seq OWNED BY public.pagos_venta.id;


--
-- Name: productos; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.productos (
    id integer NOT NULL,
    codigo_barras character varying(50),
    plu_balanza character varying(10),
    nombre character varying(150) NOT NULL,
    categoria_id integer NOT NULL,
    proveedor_id integer,
    tipo_unidad character varying(15) NOT NULL,
    costo_unitario_actual numeric(12,2) DEFAULT 0.00 NOT NULL,
    alicuota_iva numeric(4,2) DEFAULT 21.00 NOT NULL,
    margen_objetivo_pct numeric(5,2) DEFAULT NULL::numeric,
    precio_minorista numeric(12,2) NOT NULL,
    precio_mayorista numeric(12,2),
    stock_actual numeric(12,3) DEFAULT 0.000 NOT NULL,
    stock_minimo numeric(12,3) DEFAULT 0.000 NOT NULL,
    aplica_descuento_medio_pago boolean DEFAULT true NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    actualizado_en timestamp with time zone DEFAULT now() NOT NULL,
    auto_actualizar_precio boolean DEFAULT true NOT NULL,
    CONSTRAINT chk_productos_identificador CHECK (((codigo_barras IS NOT NULL) OR (plu_balanza IS NOT NULL))),
    CONSTRAINT chk_productos_margen_rango CHECK (((margen_objetivo_pct > ('-100'::integer)::numeric) AND (margen_objetivo_pct < (100)::numeric))),
    CONSTRAINT productos_alicuota_iva_check CHECK ((alicuota_iva = ANY (ARRAY[0.00, 10.50, 21.00]))),
    CONSTRAINT productos_costo_unitario_actual_check CHECK ((costo_unitario_actual >= (0)::numeric)),
    CONSTRAINT productos_precio_mayorista_check CHECK ((precio_mayorista >= (0)::numeric)),
    CONSTRAINT productos_precio_minorista_check CHECK ((precio_minorista >= (0)::numeric)),
    CONSTRAINT productos_stock_actual_check CHECK ((stock_actual >= (0)::numeric)),
    CONSTRAINT productos_stock_minimo_check CHECK ((stock_minimo >= (0)::numeric)),
    CONSTRAINT productos_tipo_unidad_check CHECK (((tipo_unidad)::text = ANY ((ARRAY['unidad'::character varying, 'kg'::character varying, 'litro'::character varying])::text[])))
);


--
-- Name: productos_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.productos_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: productos_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.productos_id_seq OWNED BY public.productos.id;


--
-- Name: promocion_medios_pago; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.promocion_medios_pago (
    promocion_id integer NOT NULL,
    medio_pago character varying(20) NOT NULL
);


--
-- Name: promociones; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.promociones (
    id integer NOT NULL,
    nombre character varying(120) NOT NULL,
    tipo_promo character varying(25) NOT NULL,
    precio_promocional_total numeric(12,2),
    descuento_porcentaje numeric(5,2),
    solo_efectivo_transferencia boolean DEFAULT true NOT NULL,
    fecha_inicio timestamp with time zone DEFAULT now() NOT NULL,
    fecha_fin timestamp with time zone,
    activa boolean DEFAULT true NOT NULL,
    aplica_tipo_precio character varying(15) DEFAULT 'ambos'::character varying NOT NULL,
    CONSTRAINT chk_promociones_aplica_tipo_precio CHECK (((aplica_tipo_precio)::text = ANY ((ARRAY['minorista'::character varying, 'mayorista'::character varying, 'ambos'::character varying])::text[]))),
    CONSTRAINT chk_tipo_beneficio_promo CHECK ((((precio_promocional_total IS NOT NULL) AND (descuento_porcentaje IS NULL)) OR ((precio_promocional_total IS NULL) AND (descuento_porcentaje IS NOT NULL)))),
    CONSTRAINT promociones_descuento_porcentaje_check CHECK (((descuento_porcentaje > (0)::numeric) AND (descuento_porcentaje <= (100)::numeric))),
    CONSTRAINT promociones_precio_promocional_total_check CHECK ((precio_promocional_total > (0)::numeric)),
    CONSTRAINT promociones_tipo_promo_check CHECK (((tipo_promo)::text = ANY ((ARRAY['cantidad_mismo_producto'::character varying, 'combo_productos'::character varying, 'descuento_porcentaje'::character varying])::text[])))
);


--
-- Name: promociones_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.promociones_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: promociones_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.promociones_id_seq OWNED BY public.promociones.id;


--
-- Name: proveedores; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.proveedores (
    id integer NOT NULL,
    razon_social character varying(120) NOT NULL,
    cuit character varying(20),
    telefono character varying(30),
    activo boolean DEFAULT true NOT NULL
);


--
-- Name: proveedores_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.proveedores_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: proveedores_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.proveedores_id_seq OWNED BY public.proveedores.id;


--
-- Name: solicitudes_seguridad; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.solicitudes_seguridad (
    id integer NOT NULL,
    usuario_id integer NOT NULL,
    tipo character varying(30) NOT NULL,
    estado character varying(25) DEFAULT 'pendiente_aprobacion'::character varying NOT NULL,
    aprobado_por integer,
    token_hash character varying(255),
    expira_en timestamp with time zone,
    motivo_rechazo character varying(200),
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    resuelto_en timestamp with time zone,
    CONSTRAINT solicitudes_seguridad_estado_check CHECK (((estado)::text = ANY ((ARRAY['pendiente_aprobacion'::character varying, 'aprobada'::character varying, 'rechazada'::character varying, 'completada'::character varying, 'expirada'::character varying])::text[]))),
    CONSTRAINT solicitudes_seguridad_tipo_check CHECK (((tipo)::text = ANY ((ARRAY['verificacion_email'::character varying, 'recuperacion_password'::character varying])::text[])))
);


--
-- Name: solicitudes_seguridad_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.solicitudes_seguridad_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: solicitudes_seguridad_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.solicitudes_seguridad_id_seq OWNED BY public.solicitudes_seguridad.id;


--
-- Name: turnos_caja; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.turnos_caja (
    id integer NOT NULL,
    terminal_id character varying(15) NOT NULL,
    usuario_id integer NOT NULL,
    fecha_apertura timestamp with time zone DEFAULT now() NOT NULL,
    monto_inicial_efectivo numeric(12,2) DEFAULT 0.00 NOT NULL,
    fecha_cierre timestamp with time zone,
    efectivo_declarado_cierre numeric(12,2),
    estado character varying(15) DEFAULT 'abierta'::character varying NOT NULL,
    CONSTRAINT chk_turnos_caja_estado_cierre CHECK (((((estado)::text = 'abierta'::text) AND (fecha_cierre IS NULL) AND (efectivo_declarado_cierre IS NULL)) OR (((estado)::text = 'cerrada'::text) AND (fecha_cierre IS NOT NULL) AND (efectivo_declarado_cierre IS NOT NULL) AND (efectivo_declarado_cierre >= (0)::numeric)))),
    CONSTRAINT turnos_caja_estado_check CHECK (((estado)::text = ANY ((ARRAY['abierta'::character varying, 'cerrada'::character varying])::text[]))),
    CONSTRAINT turnos_caja_monto_inicial_efectivo_check CHECK ((monto_inicial_efectivo >= (0)::numeric)),
    CONSTRAINT turnos_caja_terminal_id_check CHECK (((terminal_id)::text = ANY ((ARRAY['PC-1'::character varying, 'PC-2'::character varying, 'PC-3'::character varying])::text[])))
);


--
-- Name: turnos_caja_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.turnos_caja_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: turnos_caja_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.turnos_caja_id_seq OWNED BY public.turnos_caja.id;


--
-- Name: usuarios; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.usuarios (
    id integer NOT NULL,
    nombre character varying(100) NOT NULL,
    username character varying(50) NOT NULL,
    email character varying(150) NOT NULL,
    password_hash character varying(255) NOT NULL,
    rol character varying(20) NOT NULL,
    creado_por integer,
    email_verificado boolean DEFAULT false NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    ultimo_acceso timestamp with time zone,
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    token_version integer DEFAULT 1 NOT NULL,
    CONSTRAINT usuarios_rol_check CHECK (((rol)::text = ANY ((ARRAY['admin'::character varying, 'cajero'::character varying])::text[])))
);


--
-- Name: usuarios_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.usuarios_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: usuarios_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.usuarios_id_seq OWNED BY public.usuarios.id;


--
-- Name: ventas; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ventas (
    id integer NOT NULL,
    turno_caja_id integer NOT NULL,
    usuario_id integer NOT NULL,
    cliente_id integer,
    fecha_hora timestamp with time zone DEFAULT now() NOT NULL,
    tipo_precio character varying(15) DEFAULT 'minorista'::character varying NOT NULL,
    total_venta numeric(12,2) NOT NULL,
    estado character varying(15) DEFAULT 'completada'::character varying NOT NULL,
    anulada_por integer,
    anulada_en timestamp with time zone,
    motivo_anulacion character varying(250),
    CONSTRAINT chk_ventas_estado_anulacion CHECK (((((estado)::text = 'completada'::text) AND (anulada_por IS NULL) AND (anulada_en IS NULL) AND (motivo_anulacion IS NULL)) OR (((estado)::text = 'anulada'::text) AND (anulada_por IS NOT NULL) AND (anulada_en IS NOT NULL) AND (motivo_anulacion IS NOT NULL)))),
    CONSTRAINT ventas_estado_check CHECK (((estado)::text = ANY ((ARRAY['completada'::character varying, 'anulada'::character varying])::text[]))),
    CONSTRAINT ventas_tipo_precio_check CHECK (((tipo_precio)::text = ANY ((ARRAY['minorista'::character varying, 'mayorista'::character varying])::text[]))),
    CONSTRAINT ventas_total_venta_check CHECK ((total_venta >= (0)::numeric))
);


--
-- Name: ventas_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.ventas_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: ventas_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.ventas_id_seq OWNED BY public.ventas.id;


--
-- Name: vw_balance_ingresos_vs_egresos; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_balance_ingresos_vs_egresos AS
 WITH meses AS (
         SELECT (date_trunc('month'::text, (ventas.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text)))::date AS mes
           FROM public.ventas
          WHERE ((ventas.estado)::text = 'completada'::text)
        UNION
         SELECT (date_trunc('month'::text, (compras.fecha_compra)::timestamp with time zone))::date AS mes
           FROM public.compras
          WHERE ((compras.estado)::text = 'activa'::text)
        UNION
         SELECT (date_trunc('month'::text, (movimientos_caja.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text)))::date AS mes
           FROM public.movimientos_caja
          WHERE ((movimientos_caja.estado)::text = 'activa'::text)
        ), ventas_devengadas_mes AS (
         SELECT (date_trunc('month'::text, (ventas.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text)))::date AS mes,
            sum(ventas.total_venta) AS total_ventas_devengadas
           FROM public.ventas
          WHERE ((ventas.estado)::text = 'completada'::text)
          GROUP BY ((date_trunc('month'::text, (ventas.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text)))::date)
        ), cobros_y_comisiones_mes AS (
         SELECT (date_trunc('month'::text, (v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text)))::date AS mes,
            COALESCE(sum(pv.monto) FILTER (WHERE ((pv.medio_pago)::text <> ALL ((ARRAY['cuenta_corriente'::character varying, 'saldo_a_favor'::character varying])::text[]))), 0.00) AS cobros_ventas_reales,
            COALESCE(sum(round((pv.monto * (pv.comision_pct_aplicada / 100.0)), 2)), 0.00) AS comisiones_ventas
           FROM (public.ventas v
             JOIN public.pagos_venta pv ON ((v.id = pv.venta_id)))
          WHERE ((v.estado)::text = 'completada'::text)
          GROUP BY ((date_trunc('month'::text, (v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text)))::date)
        ), compras_mes AS (
         SELECT (date_trunc('month'::text, (compras.fecha_compra)::timestamp with time zone))::date AS mes,
            sum(compras.total_factura) AS total_compras
           FROM public.compras
          WHERE ((compras.estado)::text = 'activa'::text)
          GROUP BY ((date_trunc('month'::text, (compras.fecha_compra)::timestamp with time zone))::date)
        ), caja_mes AS (
         SELECT (date_trunc('month'::text, (movimientos_caja.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text)))::date AS mes,
            COALESCE(sum(movimientos_caja.monto) FILTER (WHERE ((movimientos_caja.tipo_movimiento)::text = 'cobro_fiado'::text)), 0.00) AS cobros_fiado,
            COALESCE(sum(round((movimientos_caja.monto * (movimientos_caja.comision_pct_aplicada / 100.0)), 2)) FILTER (WHERE ((movimientos_caja.tipo_movimiento)::text = 'cobro_fiado'::text)), 0.00) AS comisiones_cobros_fiado,
            COALESCE(sum(movimientos_caja.monto) FILTER (WHERE ((movimientos_caja.tipo_movimiento)::text = 'gasto_operativo'::text)), 0.00) AS gastos_operativos,
            COALESCE(sum(movimientos_caja.monto) FILTER (WHERE ((movimientos_caja.tipo_movimiento)::text = 'retiro_dueno'::text)), 0.00) AS retiros_dueno,
            COALESCE(sum(movimientos_caja.monto) FILTER (WHERE ((movimientos_caja.tipo_movimiento)::text = 'saldo_favor_devolucion'::text)), 0.00) AS devoluciones_saldo_favor
           FROM public.movimientos_caja
          WHERE ((movimientos_caja.estado)::text = 'activa'::text)
          GROUP BY ((date_trunc('month'::text, (movimientos_caja.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text)))::date)
        )
 SELECT m.mes,
    COALESCE(vd.total_ventas_devengadas, 0.00) AS ventas_devengadas,
    COALESCE(cc.cobros_ventas_reales, 0.00) AS cobros_ventas_reales,
    COALESCE(cj.cobros_fiado, 0.00) AS cobros_fiado,
    COALESCE(cp.total_compras, 0.00) AS egresos_compras,
    COALESCE(cj.gastos_operativos, 0.00) AS egresos_gastos_operativos,
    COALESCE(cj.retiros_dueno, 0.00) AS retiros_dueno,
    COALESCE(cj.devoluciones_saldo_favor, 0.00) AS devoluciones_saldo_favor,
    COALESCE(cj.comisiones_cobros_fiado, 0.00) AS comisiones_cobros_fiado,
    round((COALESCE(cc.comisiones_ventas, 0.00) + COALESCE(cj.comisiones_cobros_fiado, 0.00)), 2) AS comisiones_posnet,
    round(((((COALESCE(vd.total_ventas_devengadas, 0.00) - COALESCE(cp.total_compras, 0.00)) - COALESCE(cj.gastos_operativos, 0.00)) - COALESCE(cc.comisiones_ventas, 0.00)) - COALESCE(cj.comisiones_cobros_fiado, 0.00)), 2) AS resultado_economico,
    round(((COALESCE(cc.cobros_ventas_reales, 0.00) + COALESCE(cj.cobros_fiado, 0.00)) - (((((COALESCE(cp.total_compras, 0.00) + COALESCE(cj.gastos_operativos, 0.00)) + COALESCE(cj.retiros_dueno, 0.00)) + COALESCE(cj.devoluciones_saldo_favor, 0.00)) + COALESCE(cc.comisiones_ventas, 0.00)) + COALESCE(cj.comisiones_cobros_fiado, 0.00))), 2) AS flujo_caja_neto
   FROM ((((meses m
     LEFT JOIN ventas_devengadas_mes vd ON ((m.mes = vd.mes)))
     LEFT JOIN cobros_y_comisiones_mes cc ON ((m.mes = cc.mes)))
     LEFT JOIN compras_mes cp ON ((m.mes = cp.mes)))
     LEFT JOIN caja_mes cj ON ((m.mes = cj.mes)))
  ORDER BY m.mes DESC;


--
-- Name: vw_cuentas_por_cobrar; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_cuentas_por_cobrar AS
 SELECT c.id AS cliente_id,
    c.nombre,
    c.apodo_referencia,
    c.telefono,
    c.nivel_confianza,
    c.activo,
    c.saldo_actual AS deuda_pendiente,
    c.limite_credito,
    GREATEST((c.limite_credito - c.saldo_actual), 0.00) AS credito_disponible,
    max(mcc.fecha_hora) AS ultimo_movimiento
   FROM (public.clientes c
     LEFT JOIN public.movimientos_cuenta_cliente mcc ON ((c.id = mcc.cliente_id)))
  WHERE (c.saldo_actual > (0)::numeric)
  GROUP BY c.id, c.nombre, c.apodo_referencia, c.telefono, c.nivel_confianza, c.activo, c.saldo_actual, c.limite_credito
  ORDER BY c.saldo_actual DESC;


--
-- Name: vw_resumen_financiero_diario; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_resumen_financiero_diario AS
 WITH metricas_ventas AS (
         SELECT ((v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text))::date AS fecha,
            count(DISTINCT v.id) AS cantidad_tickets,
            sum(round((dv.precio_lista_unitario * dv.cantidad), 2)) AS facturacion_precio_lista,
            sum(
                CASE
                    WHEN (dv.promocion_id IS NOT NULL) THEN GREATEST((round((dv.precio_lista_unitario * dv.cantidad), 2) - dv.subtotal), 0.00)
                    ELSE 0.00
                END) AS descuentos_promocion,
            sum(dv.subtotal) AS facturacion_neta,
            sum((dv.costo_historico * dv.cantidad)) AS costo_mercaderia_vendida,
            sum((dv.subtotal - (dv.costo_historico * dv.cantidad))) AS ganancia_bruta
           FROM (public.ventas v
             JOIN public.detalle_ventas dv ON ((v.id = dv.venta_id)))
          WHERE ((v.estado)::text = 'completada'::text)
          GROUP BY (((v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text))::date)
        ), pagos_dia AS (
         SELECT ((v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text))::date AS fecha,
            COALESCE(sum(pv.descuento_aplicado), 0.00) AS descuentos_aplicados,
            sum(round((pv.monto * (pv.comision_pct_aplicada / 100.0)), 2)) AS costo_comisiones_posnet
           FROM (public.ventas v
             JOIN public.pagos_venta pv ON ((v.id = pv.venta_id)))
          WHERE ((v.estado)::text = 'completada'::text)
          GROUP BY (((v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text))::date)
        )
 SELECT mv.fecha,
    mv.cantidad_tickets,
    round(mv.facturacion_precio_lista, 2) AS facturacion_precio_lista,
    round(mv.descuentos_promocion, 2) AS descuentos_promocion,
    round(mv.facturacion_neta, 2) AS facturacion_neta,
    COALESCE(pd.descuentos_aplicados, 0.00) AS descuentos_aplicados,
    round(mv.costo_mercaderia_vendida, 2) AS costo_mercaderia_vendida,
    round(mv.ganancia_bruta, 2) AS ganancia_bruta,
    COALESCE(pd.costo_comisiones_posnet, 0.00) AS costo_comisiones_posnet,
    round((mv.ganancia_bruta - COALESCE(pd.costo_comisiones_posnet, 0.00)), 2) AS ganancia_neta_operativa
   FROM (metricas_ventas mv
     LEFT JOIN pagos_dia pd ON ((mv.fecha = pd.fecha)))
  ORDER BY mv.fecha DESC;


--
-- Name: vw_top_50_productos; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_top_50_productos AS
 SELECT p.id AS producto_id,
    COALESCE(p.codigo_barras, (('PLU-'::text || (p.plu_balanza)::text))::character varying) AS codigo,
    p.nombre AS producto,
    c.nombre AS rubro,
    p.tipo_unidad,
    p.activo,
    sum(dv.cantidad) AS total_unidades_o_kg_vendidos,
    round(sum(dv.subtotal), 2) AS facturacion_total,
    round(sum((dv.subtotal - (dv.costo_historico * dv.cantidad))), 2) AS margen_total_generado,
    round(
        CASE
            WHEN (sum(dv.subtotal) > (0)::numeric) THEN ((sum((dv.subtotal - (dv.costo_historico * dv.cantidad))) / sum(dv.subtotal)) * 100.0)
            ELSE 0.00
        END, 2) AS margen_pct,
    max(v.fecha_hora) AS ultima_venta,
    p.stock_actual,
        CASE
            WHEN (p.stock_actual <= p.stock_minimo) THEN 'REPONER URGENTE'::text
            ELSE 'OK'::text
        END AS estado_stock
   FROM (((public.detalle_ventas dv
     JOIN public.ventas v ON ((dv.venta_id = v.id)))
     JOIN public.productos p ON ((dv.producto_id = p.id)))
     JOIN public.categorias c ON ((p.categoria_id = c.id)))
  WHERE ((v.estado)::text = 'completada'::text)
  GROUP BY p.id, p.codigo_barras, p.plu_balanza, p.nombre, c.nombre, p.tipo_unidad, p.activo, p.stock_actual, p.stock_minimo
  ORDER BY (round(sum((dv.subtotal - (dv.costo_historico * dv.cantidad))), 2)) DESC, (round(sum(dv.subtotal), 2)) DESC
 LIMIT 50;


--
-- Name: vw_top_productos_30d; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.vw_top_productos_30d AS
 SELECT p.id AS producto_id,
    COALESCE(p.codigo_barras, (('PLU-'::text || (p.plu_balanza)::text))::character varying) AS codigo,
    p.nombre AS producto,
    c.nombre AS rubro,
    p.tipo_unidad,
    p.activo,
    sum(dv.cantidad) AS total_unidades_o_kg_vendidos,
    round(sum(dv.subtotal), 2) AS facturacion_total,
    round(sum((dv.subtotal - (dv.costo_historico * dv.cantidad))), 2) AS margen_total_generado,
    round(
        CASE
            WHEN (sum(dv.subtotal) > (0)::numeric) THEN ((sum((dv.subtotal - (dv.costo_historico * dv.cantidad))) / sum(dv.subtotal)) * 100.0)
            ELSE 0.00
        END, 2) AS margen_pct,
    max(v.fecha_hora) AS ultima_venta,
    p.stock_actual,
        CASE
            WHEN (p.stock_actual <= p.stock_minimo) THEN 'REPONER URGENTE'::text
            ELSE 'OK'::text
        END AS estado_stock
   FROM (((public.detalle_ventas dv
     JOIN public.ventas v ON ((dv.venta_id = v.id)))
     JOIN public.productos p ON ((dv.producto_id = p.id)))
     JOIN public.categorias c ON ((p.categoria_id = c.id)))
  WHERE (((v.estado)::text = 'completada'::text) AND (((v.fecha_hora AT TIME ZONE 'America/Argentina/Buenos_Aires'::text))::date >= (((now() AT TIME ZONE 'America/Argentina/Buenos_Aires'::text))::date - 29)))
  GROUP BY p.id, p.codigo_barras, p.plu_balanza, p.nombre, c.nombre, p.tipo_unidad, p.activo, p.stock_actual, p.stock_minimo
  ORDER BY (round(sum((dv.subtotal - (dv.costo_historico * dv.cantidad))), 2)) DESC, (round(sum(dv.subtotal), 2)) DESC;


--
-- Name: ajustes_stock id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ajustes_stock ALTER COLUMN id SET DEFAULT nextval('public.ajustes_stock_id_seq'::regclass);


--
-- Name: categorias id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias ALTER COLUMN id SET DEFAULT nextval('public.categorias_id_seq'::regclass);


--
-- Name: clientes id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clientes ALTER COLUMN id SET DEFAULT nextval('public.clientes_id_seq'::regclass);


--
-- Name: compras id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.compras ALTER COLUMN id SET DEFAULT nextval('public.compras_id_seq'::regclass);


--
-- Name: detalle_compras id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_compras ALTER COLUMN id SET DEFAULT nextval('public.detalle_compras_id_seq'::regclass);


--
-- Name: detalle_desposte id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_desposte ALTER COLUMN id SET DEFAULT nextval('public.detalle_desposte_id_seq'::regclass);


--
-- Name: detalle_promociones id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_promociones ALTER COLUMN id SET DEFAULT nextval('public.detalle_promociones_id_seq'::regclass);


--
-- Name: detalle_ventas id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_ventas ALTER COLUMN id SET DEFAULT nextval('public.detalle_ventas_id_seq'::regclass);


--
-- Name: historial_precios id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.historial_precios ALTER COLUMN id SET DEFAULT nextval('public.historial_precios_id_seq'::regclass);


--
-- Name: logs_auditoria id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.logs_auditoria ALTER COLUMN id SET DEFAULT nextval('public.logs_auditoria_id_seq'::regclass);


--
-- Name: lotes_desposte id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lotes_desposte ALTER COLUMN id SET DEFAULT nextval('public.lotes_desposte_id_seq'::regclass);


--
-- Name: movimientos_caja id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_caja ALTER COLUMN id SET DEFAULT nextval('public.movimientos_caja_id_seq'::regclass);


--
-- Name: movimientos_cuenta_cliente id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_cuenta_cliente ALTER COLUMN id SET DEFAULT nextval('public.movimientos_cuenta_cliente_id_seq'::regclass);


--
-- Name: pagos_compra id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pagos_compra ALTER COLUMN id SET DEFAULT nextval('public.pagos_compra_id_seq'::regclass);


--
-- Name: pagos_venta id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pagos_venta ALTER COLUMN id SET DEFAULT nextval('public.pagos_venta_id_seq'::regclass);


--
-- Name: productos id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.productos ALTER COLUMN id SET DEFAULT nextval('public.productos_id_seq'::regclass);


--
-- Name: promociones id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.promociones ALTER COLUMN id SET DEFAULT nextval('public.promociones_id_seq'::regclass);


--
-- Name: proveedores id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.proveedores ALTER COLUMN id SET DEFAULT nextval('public.proveedores_id_seq'::regclass);


--
-- Name: solicitudes_seguridad id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solicitudes_seguridad ALTER COLUMN id SET DEFAULT nextval('public.solicitudes_seguridad_id_seq'::regclass);


--
-- Name: turnos_caja id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.turnos_caja ALTER COLUMN id SET DEFAULT nextval('public.turnos_caja_id_seq'::regclass);


--
-- Name: usuarios id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios ALTER COLUMN id SET DEFAULT nextval('public.usuarios_id_seq'::regclass);


--
-- Name: ventas id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ventas ALTER COLUMN id SET DEFAULT nextval('public.ventas_id_seq'::regclass);


--
-- Name: ajustes_stock ajustes_stock_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ajustes_stock
    ADD CONSTRAINT ajustes_stock_pkey PRIMARY KEY (id);


--
-- Name: categorias categorias_nombre_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias
    ADD CONSTRAINT categorias_nombre_key UNIQUE (nombre);


--
-- Name: categorias categorias_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.categorias
    ADD CONSTRAINT categorias_pkey PRIMARY KEY (id);


--
-- Name: clientes clientes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clientes
    ADD CONSTRAINT clientes_pkey PRIMARY KEY (id);


--
-- Name: clientes clientes_telefono_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clientes
    ADD CONSTRAINT clientes_telefono_key UNIQUE (telefono);


--
-- Name: compras compras_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.compras
    ADD CONSTRAINT compras_pkey PRIMARY KEY (id);


--
-- Name: config_medios_pago config_medios_pago_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.config_medios_pago
    ADD CONSTRAINT config_medios_pago_pkey PRIMARY KEY (medio_pago);


--
-- Name: detalle_compras detalle_compras_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_compras
    ADD CONSTRAINT detalle_compras_pkey PRIMARY KEY (id);


--
-- Name: detalle_desposte detalle_desposte_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_desposte
    ADD CONSTRAINT detalle_desposte_pkey PRIMARY KEY (id);


--
-- Name: detalle_promociones detalle_promociones_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_promociones
    ADD CONSTRAINT detalle_promociones_pkey PRIMARY KEY (id);


--
-- Name: detalle_promociones detalle_promociones_promocion_id_producto_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_promociones
    ADD CONSTRAINT detalle_promociones_promocion_id_producto_id_key UNIQUE (promocion_id, producto_id);


--
-- Name: detalle_ventas detalle_ventas_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_ventas
    ADD CONSTRAINT detalle_ventas_pkey PRIMARY KEY (id);


--
-- Name: historial_precios historial_precios_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.historial_precios
    ADD CONSTRAINT historial_precios_pkey PRIMARY KEY (id);


--
-- Name: idempotency_keys idempotency_keys_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.idempotency_keys
    ADD CONSTRAINT idempotency_keys_pkey PRIMARY KEY (clave, usuario_id, endpoint);


--
-- Name: logs_auditoria logs_auditoria_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.logs_auditoria
    ADD CONSTRAINT logs_auditoria_pkey PRIMARY KEY (id);


--
-- Name: lotes_desposte lotes_desposte_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lotes_desposte
    ADD CONSTRAINT lotes_desposte_pkey PRIMARY KEY (id);


--
-- Name: movimientos_caja movimientos_caja_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_caja
    ADD CONSTRAINT movimientos_caja_pkey PRIMARY KEY (id);


--
-- Name: movimientos_cuenta_cliente movimientos_cuenta_cliente_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_cuenta_cliente
    ADD CONSTRAINT movimientos_cuenta_cliente_pkey PRIMARY KEY (id);


--
-- Name: pagos_compra pagos_compra_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pagos_compra
    ADD CONSTRAINT pagos_compra_pkey PRIMARY KEY (id);


--
-- Name: pagos_venta pagos_venta_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pagos_venta
    ADD CONSTRAINT pagos_venta_pkey PRIMARY KEY (id);


--
-- Name: productos productos_codigo_barras_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.productos
    ADD CONSTRAINT productos_codigo_barras_key UNIQUE (codigo_barras);


--
-- Name: productos productos_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.productos
    ADD CONSTRAINT productos_pkey PRIMARY KEY (id);


--
-- Name: productos productos_plu_balanza_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.productos
    ADD CONSTRAINT productos_plu_balanza_key UNIQUE (plu_balanza);


--
-- Name: promocion_medios_pago promocion_medios_pago_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.promocion_medios_pago
    ADD CONSTRAINT promocion_medios_pago_pkey PRIMARY KEY (promocion_id, medio_pago);


--
-- Name: promociones promociones_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.promociones
    ADD CONSTRAINT promociones_pkey PRIMARY KEY (id);


--
-- Name: proveedores proveedores_cuit_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.proveedores
    ADD CONSTRAINT proveedores_cuit_key UNIQUE (cuit);


--
-- Name: proveedores proveedores_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.proveedores
    ADD CONSTRAINT proveedores_pkey PRIMARY KEY (id);


--
-- Name: solicitudes_seguridad solicitudes_seguridad_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solicitudes_seguridad
    ADD CONSTRAINT solicitudes_seguridad_pkey PRIMARY KEY (id);


--
-- Name: solicitudes_seguridad solicitudes_seguridad_token_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solicitudes_seguridad
    ADD CONSTRAINT solicitudes_seguridad_token_hash_key UNIQUE (token_hash);


--
-- Name: turnos_caja turnos_caja_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.turnos_caja
    ADD CONSTRAINT turnos_caja_pkey PRIMARY KEY (id);


--
-- Name: usuarios usuarios_email_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios
    ADD CONSTRAINT usuarios_email_key UNIQUE (email);


--
-- Name: usuarios usuarios_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios
    ADD CONSTRAINT usuarios_pkey PRIMARY KEY (id);


--
-- Name: usuarios usuarios_username_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios
    ADD CONSTRAINT usuarios_username_key UNIQUE (username);


--
-- Name: ventas ventas_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ventas
    ADD CONSTRAINT ventas_pkey PRIMARY KEY (id);


--
-- Name: idx_ajustes_stock_producto_fecha; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ajustes_stock_producto_fecha ON public.ajustes_stock USING btree (producto_id, fecha_ajuste DESC);


--
-- Name: idx_auditoria_fecha; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_auditoria_fecha ON public.logs_auditoria USING btree (fecha_hora DESC);


--
-- Name: idx_clientes_activo; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_clientes_activo ON public.clientes USING btree (activo);


--
-- Name: idx_compras_estado; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_compras_estado ON public.compras USING btree (estado);


--
-- Name: idx_compras_fecha_id_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_compras_fecha_id_desc ON public.compras USING btree (fecha_compra DESC, id DESC);


--
-- Name: idx_compras_proveedor; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_compras_proveedor ON public.compras USING btree (proveedor_id);


--
-- Name: idx_compras_usuario_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_compras_usuario_id ON public.compras USING btree (usuario_id);


--
-- Name: idx_compras_vencimiento_activas; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_compras_vencimiento_activas ON public.compras USING btree (fecha_vencimiento, id) WHERE (((estado)::text = 'activa'::text) AND (fecha_vencimiento IS NOT NULL));


--
-- Name: idx_detalle_compras_compra; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_detalle_compras_compra ON public.detalle_compras USING btree (compra_id);


--
-- Name: idx_detalle_compras_producto; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_detalle_compras_producto ON public.detalle_compras USING btree (producto_id);


--
-- Name: idx_detalle_desposte_lote; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_detalle_desposte_lote ON public.detalle_desposte USING btree (lote_id);


--
-- Name: idx_detalle_desposte_producto; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_detalle_desposte_producto ON public.detalle_desposte USING btree (producto_id);


--
-- Name: idx_detalle_promociones_producto; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_detalle_promociones_producto ON public.detalle_promociones USING btree (producto_id);


--
-- Name: idx_detalle_ventas_producto; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_detalle_ventas_producto ON public.detalle_ventas USING btree (producto_id);


--
-- Name: idx_detalle_ventas_venta; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_detalle_ventas_venta ON public.detalle_ventas USING btree (venta_id);


--
-- Name: idx_historial_precios_compra; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_historial_precios_compra ON public.historial_precios USING btree (compra_id) WHERE (compra_id IS NOT NULL);


--
-- Name: idx_historial_precios_producto; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_historial_precios_producto ON public.historial_precios USING btree (producto_id, fecha_cambio DESC);


--
-- Name: idx_idempotency_creado_en; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_idempotency_creado_en ON public.idempotency_keys USING btree (creado_en);


--
-- Name: idx_lotes_desposte_compra; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_lotes_desposte_compra ON public.lotes_desposte USING btree (compra_id);


--
-- Name: idx_lotes_desposte_fecha_id_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_lotes_desposte_fecha_id_desc ON public.lotes_desposte USING btree (fecha_desposte DESC, id DESC);


--
-- Name: idx_mov_caja_estado_fecha; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mov_caja_estado_fecha ON public.movimientos_caja USING btree (estado, fecha_hora DESC, id DESC);


--
-- Name: idx_mov_caja_mov_cuenta; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mov_caja_mov_cuenta ON public.movimientos_caja USING btree (movimiento_cuenta_id) WHERE (movimiento_cuenta_id IS NOT NULL);


--
-- Name: idx_mov_caja_turno; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mov_caja_turno ON public.movimientos_caja USING btree (turno_caja_id);


--
-- Name: idx_mov_cuenta_cliente; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mov_cuenta_cliente ON public.movimientos_cuenta_cliente USING btree (cliente_id, fecha_hora);


--
-- Name: idx_mov_cuenta_turno; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mov_cuenta_turno ON public.movimientos_cuenta_cliente USING btree (turno_caja_id);


--
-- Name: idx_mov_cuenta_venta; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mov_cuenta_venta ON public.movimientos_cuenta_cliente USING btree (venta_id) WHERE (venta_id IS NOT NULL);


--
-- Name: idx_pagos_compra_compra_activos; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_pagos_compra_compra_activos ON public.pagos_compra USING btree (compra_id) WHERE ((estado)::text = 'activo'::text);


--
-- Name: idx_pagos_compra_compra_fecha; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_pagos_compra_compra_fecha ON public.pagos_compra USING btree (compra_id, fecha_pago DESC, id DESC);


--
-- Name: idx_pagos_compra_fecha_activos; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_pagos_compra_fecha_activos ON public.pagos_compra USING btree (fecha_pago DESC, id DESC) WHERE ((estado)::text = 'activo'::text);


--
-- Name: idx_pagos_compra_usuario; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_pagos_compra_usuario ON public.pagos_compra USING btree (usuario_id);


--
-- Name: idx_pagos_venta_medio; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_pagos_venta_medio ON public.pagos_venta USING btree (medio_pago);


--
-- Name: idx_pagos_venta_venta; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_pagos_venta_venta ON public.pagos_venta USING btree (venta_id);


--
-- Name: idx_productos_categoria; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_productos_categoria ON public.productos USING btree (categoria_id);


--
-- Name: idx_productos_categoria_herencia; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_productos_categoria_herencia ON public.productos USING btree (categoria_id) WHERE ((margen_objetivo_pct IS NULL) AND (auto_actualizar_precio = true));


--
-- Name: idx_productos_codigo_barras; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_productos_codigo_barras ON public.productos USING btree (codigo_barras);


--
-- Name: idx_productos_plu; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_productos_plu ON public.productos USING btree (plu_balanza);


--
-- Name: idx_productos_proveedor; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_productos_proveedor ON public.productos USING btree (proveedor_id);


--
-- Name: idx_promocion_medios_pago_medio; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_promocion_medios_pago_medio ON public.promocion_medios_pago USING btree (medio_pago);


--
-- Name: idx_promociones_activas; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_promociones_activas ON public.promociones USING btree (activa, fecha_inicio, fecha_fin);


--
-- Name: idx_solicitudes_pendientes; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_solicitudes_pendientes ON public.solicitudes_seguridad USING btree (estado) WHERE ((estado)::text = 'pendiente_aprobacion'::text);


--
-- Name: idx_solicitudes_usuario; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_solicitudes_usuario ON public.solicitudes_seguridad USING btree (usuario_id);


--
-- Name: idx_usuarios_email; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_usuarios_email ON public.usuarios USING btree (email);


--
-- Name: idx_ventas_cliente; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ventas_cliente ON public.ventas USING btree (cliente_id);


--
-- Name: idx_ventas_fecha; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ventas_fecha ON public.ventas USING btree (fecha_hora);


--
-- Name: idx_ventas_fecha_id_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ventas_fecha_id_desc ON public.ventas USING btree (fecha_hora DESC, id DESC);


--
-- Name: idx_ventas_turno_caja; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ventas_turno_caja ON public.ventas USING btree (turno_caja_id);


--
-- Name: idx_ventas_usuario_fecha_id_desc; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_ventas_usuario_fecha_id_desc ON public.ventas USING btree (usuario_id, fecha_hora DESC, id DESC);


--
-- Name: uq_compras_factura_activa; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_compras_factura_activa ON public.compras USING btree (proveedor_id, tipo_comprobante, numero_comprobante) WHERE ((estado)::text = 'activa'::text);


--
-- Name: uq_mov_caja_devolucion_cuenta; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_mov_caja_devolucion_cuenta ON public.movimientos_caja USING btree (movimiento_cuenta_id) WHERE ((tipo_movimiento)::text = 'saldo_favor_devolucion'::text);


--
-- Name: uq_solicitud_pendiente_usuario_tipo; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_solicitud_pendiente_usuario_tipo ON public.solicitudes_seguridad USING btree (usuario_id, tipo) WHERE ((estado)::text = 'pendiente_aprobacion'::text);


--
-- Name: uq_turno_abierto_terminal; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_turno_abierto_terminal ON public.turnos_caja USING btree (terminal_id) WHERE ((estado)::text = 'abierta'::text);


--
-- Name: uq_usuarios_email_lower; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_usuarios_email_lower ON public.usuarios USING btree (lower((email)::text));


--
-- Name: uq_usuarios_username_lower; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_usuarios_username_lower ON public.usuarios USING btree (lower((username)::text));


--
-- Name: ajustes_stock ajustes_stock_producto_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ajustes_stock
    ADD CONSTRAINT ajustes_stock_producto_id_fkey FOREIGN KEY (producto_id) REFERENCES public.productos(id);


--
-- Name: ajustes_stock ajustes_stock_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ajustes_stock
    ADD CONSTRAINT ajustes_stock_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: compras compras_anulada_por_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.compras
    ADD CONSTRAINT compras_anulada_por_fkey FOREIGN KEY (anulada_por) REFERENCES public.usuarios(id);


--
-- Name: compras compras_proveedor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.compras
    ADD CONSTRAINT compras_proveedor_id_fkey FOREIGN KEY (proveedor_id) REFERENCES public.proveedores(id);


--
-- Name: compras compras_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.compras
    ADD CONSTRAINT compras_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: detalle_compras detalle_compras_compra_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_compras
    ADD CONSTRAINT detalle_compras_compra_id_fkey FOREIGN KEY (compra_id) REFERENCES public.compras(id) ON DELETE CASCADE;


--
-- Name: detalle_compras detalle_compras_producto_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_compras
    ADD CONSTRAINT detalle_compras_producto_id_fkey FOREIGN KEY (producto_id) REFERENCES public.productos(id);


--
-- Name: detalle_desposte detalle_desposte_lote_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_desposte
    ADD CONSTRAINT detalle_desposte_lote_id_fkey FOREIGN KEY (lote_id) REFERENCES public.lotes_desposte(id) ON DELETE CASCADE;


--
-- Name: detalle_desposte detalle_desposte_producto_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_desposte
    ADD CONSTRAINT detalle_desposte_producto_id_fkey FOREIGN KEY (producto_id) REFERENCES public.productos(id);


--
-- Name: detalle_promociones detalle_promociones_producto_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_promociones
    ADD CONSTRAINT detalle_promociones_producto_id_fkey FOREIGN KEY (producto_id) REFERENCES public.productos(id);


--
-- Name: detalle_promociones detalle_promociones_promocion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_promociones
    ADD CONSTRAINT detalle_promociones_promocion_id_fkey FOREIGN KEY (promocion_id) REFERENCES public.promociones(id) ON DELETE CASCADE;


--
-- Name: detalle_ventas detalle_ventas_producto_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_ventas
    ADD CONSTRAINT detalle_ventas_producto_id_fkey FOREIGN KEY (producto_id) REFERENCES public.productos(id);


--
-- Name: detalle_ventas detalle_ventas_promocion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_ventas
    ADD CONSTRAINT detalle_ventas_promocion_id_fkey FOREIGN KEY (promocion_id) REFERENCES public.promociones(id);


--
-- Name: detalle_ventas detalle_ventas_venta_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.detalle_ventas
    ADD CONSTRAINT detalle_ventas_venta_id_fkey FOREIGN KEY (venta_id) REFERENCES public.ventas(id) ON DELETE CASCADE;


--
-- Name: historial_precios historial_precios_compra_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.historial_precios
    ADD CONSTRAINT historial_precios_compra_id_fkey FOREIGN KEY (compra_id) REFERENCES public.compras(id);


--
-- Name: historial_precios historial_precios_producto_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.historial_precios
    ADD CONSTRAINT historial_precios_producto_id_fkey FOREIGN KEY (producto_id) REFERENCES public.productos(id);


--
-- Name: historial_precios historial_precios_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.historial_precios
    ADD CONSTRAINT historial_precios_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: idempotency_keys idempotency_keys_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.idempotency_keys
    ADD CONSTRAINT idempotency_keys_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: idempotency_keys idempotency_keys_venta_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.idempotency_keys
    ADD CONSTRAINT idempotency_keys_venta_id_fkey FOREIGN KEY (venta_id) REFERENCES public.ventas(id);


--
-- Name: logs_auditoria logs_auditoria_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.logs_auditoria
    ADD CONSTRAINT logs_auditoria_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: lotes_desposte lotes_desposte_compra_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lotes_desposte
    ADD CONSTRAINT lotes_desposte_compra_id_fkey FOREIGN KEY (compra_id) REFERENCES public.compras(id);


--
-- Name: lotes_desposte lotes_desposte_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.lotes_desposte
    ADD CONSTRAINT lotes_desposte_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: movimientos_caja movimientos_caja_anulada_por_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_caja
    ADD CONSTRAINT movimientos_caja_anulada_por_fkey FOREIGN KEY (anulada_por) REFERENCES public.usuarios(id);


--
-- Name: movimientos_caja movimientos_caja_medio_pago_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_caja
    ADD CONSTRAINT movimientos_caja_medio_pago_fkey FOREIGN KEY (medio_pago) REFERENCES public.config_medios_pago(medio_pago);


--
-- Name: movimientos_caja movimientos_caja_movimiento_cuenta_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_caja
    ADD CONSTRAINT movimientos_caja_movimiento_cuenta_id_fkey FOREIGN KEY (movimiento_cuenta_id) REFERENCES public.movimientos_cuenta_cliente(id);


--
-- Name: movimientos_caja movimientos_caja_turno_caja_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_caja
    ADD CONSTRAINT movimientos_caja_turno_caja_id_fkey FOREIGN KEY (turno_caja_id) REFERENCES public.turnos_caja(id);


--
-- Name: movimientos_caja movimientos_caja_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_caja
    ADD CONSTRAINT movimientos_caja_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: movimientos_cuenta_cliente movimientos_cuenta_cliente_cliente_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_cuenta_cliente
    ADD CONSTRAINT movimientos_cuenta_cliente_cliente_id_fkey FOREIGN KEY (cliente_id) REFERENCES public.clientes(id);


--
-- Name: movimientos_cuenta_cliente movimientos_cuenta_cliente_turno_caja_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_cuenta_cliente
    ADD CONSTRAINT movimientos_cuenta_cliente_turno_caja_id_fkey FOREIGN KEY (turno_caja_id) REFERENCES public.turnos_caja(id);


--
-- Name: movimientos_cuenta_cliente movimientos_cuenta_cliente_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_cuenta_cliente
    ADD CONSTRAINT movimientos_cuenta_cliente_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: movimientos_cuenta_cliente movimientos_cuenta_cliente_venta_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.movimientos_cuenta_cliente
    ADD CONSTRAINT movimientos_cuenta_cliente_venta_id_fkey FOREIGN KEY (venta_id) REFERENCES public.ventas(id);


--
-- Name: pagos_compra pagos_compra_anulado_por_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pagos_compra
    ADD CONSTRAINT pagos_compra_anulado_por_fkey FOREIGN KEY (anulado_por) REFERENCES public.usuarios(id);


--
-- Name: pagos_compra pagos_compra_compra_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pagos_compra
    ADD CONSTRAINT pagos_compra_compra_id_fkey FOREIGN KEY (compra_id) REFERENCES public.compras(id) ON DELETE RESTRICT;


--
-- Name: pagos_compra pagos_compra_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pagos_compra
    ADD CONSTRAINT pagos_compra_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: pagos_venta pagos_venta_medio_pago_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pagos_venta
    ADD CONSTRAINT pagos_venta_medio_pago_fkey FOREIGN KEY (medio_pago) REFERENCES public.config_medios_pago(medio_pago);


--
-- Name: pagos_venta pagos_venta_venta_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pagos_venta
    ADD CONSTRAINT pagos_venta_venta_id_fkey FOREIGN KEY (venta_id) REFERENCES public.ventas(id) ON DELETE CASCADE;


--
-- Name: productos productos_categoria_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.productos
    ADD CONSTRAINT productos_categoria_id_fkey FOREIGN KEY (categoria_id) REFERENCES public.categorias(id);


--
-- Name: productos productos_proveedor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.productos
    ADD CONSTRAINT productos_proveedor_id_fkey FOREIGN KEY (proveedor_id) REFERENCES public.proveedores(id);


--
-- Name: promocion_medios_pago promocion_medios_pago_medio_pago_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.promocion_medios_pago
    ADD CONSTRAINT promocion_medios_pago_medio_pago_fkey FOREIGN KEY (medio_pago) REFERENCES public.config_medios_pago(medio_pago);


--
-- Name: promocion_medios_pago promocion_medios_pago_promocion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.promocion_medios_pago
    ADD CONSTRAINT promocion_medios_pago_promocion_id_fkey FOREIGN KEY (promocion_id) REFERENCES public.promociones(id) ON DELETE CASCADE;


--
-- Name: solicitudes_seguridad solicitudes_seguridad_aprobado_por_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solicitudes_seguridad
    ADD CONSTRAINT solicitudes_seguridad_aprobado_por_fkey FOREIGN KEY (aprobado_por) REFERENCES public.usuarios(id);


--
-- Name: solicitudes_seguridad solicitudes_seguridad_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solicitudes_seguridad
    ADD CONSTRAINT solicitudes_seguridad_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id) ON DELETE CASCADE;


--
-- Name: turnos_caja turnos_caja_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.turnos_caja
    ADD CONSTRAINT turnos_caja_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- Name: usuarios usuarios_creado_por_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usuarios
    ADD CONSTRAINT usuarios_creado_por_fkey FOREIGN KEY (creado_por) REFERENCES public.usuarios(id);


--
-- Name: ventas ventas_anulada_por_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ventas
    ADD CONSTRAINT ventas_anulada_por_fkey FOREIGN KEY (anulada_por) REFERENCES public.usuarios(id);


--
-- Name: ventas ventas_cliente_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ventas
    ADD CONSTRAINT ventas_cliente_id_fkey FOREIGN KEY (cliente_id) REFERENCES public.clientes(id);


--
-- Name: ventas ventas_turno_caja_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ventas
    ADD CONSTRAINT ventas_turno_caja_id_fkey FOREIGN KEY (turno_caja_id) REFERENCES public.turnos_caja(id);


--
-- Name: ventas ventas_usuario_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ventas
    ADD CONSTRAINT ventas_usuario_id_fkey FOREIGN KEY (usuario_id) REFERENCES public.usuarios(id);


--
-- PostgreSQL database dump complete
--


