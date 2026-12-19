from datetime import datetime, timedelta, timezone
import secrets
from typing import Any

from fastapi import HTTPException, status
import psycopg

from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    registrar_auditoria,
    verify_password,
)
from app.database import get_db_cursor


def obtener_usuario_activo_por_id(user_id: int) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            "SELECT id, nombre, username, email, rol, activo FROM usuarios WHERE id = %s;",
            (user_id,),
        )
        user = cur.fetchone()

    if not user or not user["activo"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Usuario inexistente o dado de baja.",
        )
    return user


def autenticar_usuario(identificador: str, password: str, modo_vista_solicitado: str | None) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, nombre, username, email, password_hash, rol, activo
            FROM usuarios
            WHERE username = %s OR email = %s;
            """,
            (identificador, identificador),
        )
        user = cur.fetchone()

        if not user or not user["activo"] or not verify_password(password, user["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Credenciales inválidas o cuenta desactivada.",
            )

        modo_vista = user["rol"]
        if user["rol"] == "admin" and modo_vista_solicitado in ("admin", "cajero"):
            modo_vista = modo_vista_solicitado

        cur.execute("UPDATE usuarios SET ultimo_acceso = NOW() WHERE id = %s;", (user["id"],))

    token_jwt = create_access_token(
        user_id=user["id"],
        username=user["username"],
        rol=user["rol"],
        modo_vista=modo_vista,
    )

    return {
        "access_token": token_jwt,
        "token_type": "bearer",
        "usuario": {
            "id": user["id"],
            "nombre": user["nombre"],
            "username": user["username"],
            "rol_real": user["rol"],
            "modo_vista": modo_vista,
        },
    }


def listar_operadores() -> list[dict[str, Any]]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, nombre, username, email, rol, activo, ultimo_acceso, creado_en
            FROM usuarios
            ORDER BY id ASC;
            """
        )
        return cur.fetchall()


def crear_operador(
    nombre: str,
    username: str,
    email: str,
    password_inicial: str,
    rol: str,
    admin_id: int,
    ip_origen: str | None,
) -> dict[str, Any]:
    hashed = hash_password(password_inicial)
    try:
        with get_db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO usuarios
                    (nombre, username, email, password_hash, rol, creado_por, email_verificado)
                VALUES (%s, %s, %s, %s, %s, %s, TRUE)
                RETURNING id, nombre, username, email, rol, activo, creado_en;
                """,
                (nombre, username, email, hashed, rol, admin_id),
            )
            creado = cur.fetchone()
            assert creado is not None
            registrar_auditoria(
                cur,
                usuario_id=admin_id,
                accion="ALTA_OPERADOR",
                tabla_afectada="usuarios",
                registro_id=creado["id"],
                detalle={"username": creado["username"], "rol": creado["rol"]},
                ip_origen=ip_origen,
            )
        return {"mensaje": "Operador dado de alta correctamente.", "operador": creado}
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="El username o email ya está registrado.")


def cambiar_estado_operador(
    usuario_id: int,
    activo: bool,
    motivo: str,
    admin_id: int,
    ip_origen: str | None,
) -> dict[str, Any]:
    if usuario_id == admin_id and not activo:
        raise HTTPException(
            status_code=400,
            detail="Un administrador no puede darse de baja a sí mismo.",
        )

    with get_db_cursor() as cur:
        cur.execute(
            """
            UPDATE usuarios
            SET activo = %s
            WHERE id = %s
            RETURNING id, username, rol, activo;
            """,
            (activo, usuario_id),
        )
        actualizado = cur.fetchone()
        if not actualizado:
            raise HTTPException(status_code=404, detail="Usuario no encontrado.")

        accion = "REACTIVAR_OPERADOR" if activo else "BAJA_OPERADOR"
        registrar_auditoria(
            cur,
            usuario_id=admin_id,
            accion=accion,
            tabla_afectada="usuarios",
            registro_id=usuario_id,
            detalle={"username": actualizado["username"], "activo": activo, "motivo": motivo},
            ip_origen=ip_origen,
        )

    return {"mensaje": f"Estado actualizado ({accion}).", "operador": actualizado}


def solicitar_recuperacion_clave(identificador: str) -> dict[str, str]:
    with get_db_cursor() as cur:
        cur.execute(
            "SELECT id, username, activo FROM usuarios WHERE username = %s OR email = %s;",
            (identificador, identificador),
        )
        user = cur.fetchone()

        if not user or not user["activo"]:
            return {"mensaje": "Si la cuenta existe, la solicitud fue enviada al Administrador."}

        cur.execute(
            """
            SELECT id FROM solicitudes_seguridad
            WHERE usuario_id = %s AND tipo = 'recuperacion_password' AND estado = 'pendiente_aprobacion';
            """,
            (user["id"],),
        )
        if cur.fetchone():
            return {"mensaje": "Ya existe una solicitud pendiente de aprobación para este usuario."}

        cur.execute(
            """
            INSERT INTO solicitudes_seguridad (usuario_id, tipo, estado)
            VALUES (%s, 'recuperacion_password', 'pendiente_aprobacion')
            RETURNING id;
            """,
            (user["id"],),
        )

    return {"mensaje": "Solicitud enviada. Un Administrador debe aprobarla para continuar."}


def listar_solicitudes_pendientes() -> list[dict[str, Any]]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT s.id AS solicitud_id, u.id AS usuario_id, u.nombre, u.username, u.email,
                   s.tipo, s.estado, s.creado_en
            FROM solicitudes_seguridad s
            JOIN usuarios u ON s.usuario_id = u.id
            WHERE s.estado = 'pendiente_aprobacion'
            ORDER BY s.creado_en ASC;
            """
        )
        return cur.fetchall()


def resolver_solicitud_seguridad(
    solicitud_id: int,
    aprobar: bool,
    motivo_rechazo: str | None,
    admin_id: int,
    ip_origen: str | None,
) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, usuario_id, estado
            FROM solicitudes_seguridad
            WHERE id = %s FOR UPDATE;
            """,
            (solicitud_id,),
        )
        sol = cur.fetchone()
        if not sol:
            raise HTTPException(status_code=404, detail="Solicitud no encontrada.")
        if sol["estado"] != "pendiente_aprobacion":
            raise HTTPException(status_code=400, detail=f"La solicitud ya fue procesada ({sol['estado']}).")

        if aprobar:
            token_plano = secrets.token_urlsafe(24)
            token_hasheado = hash_token(token_plano)
            expira = datetime.now(timezone.utc) + timedelta(minutes=30)

            cur.execute(
                """
                UPDATE solicitudes_seguridad
                SET estado = 'aprobada',
                    aprobado_por = %s,
                    token_hash = %s,
                    expira_en = %s,
                    resuelto_en = NOW()
                WHERE id = %s;
                """,
                (admin_id, token_hasheado, expira, solicitud_id),
            )
            registrar_auditoria(
                cur,
                usuario_id=admin_id,
                accion="APROBAR_RECUPERACION_CLAVE",
                tabla_afectada="solicitudes_seguridad",
                registro_id=solicitud_id,
                detalle={"usuario_afectado_id": sol["usuario_id"]},
                ip_origen=ip_origen,
            )
            return {
                "mensaje": "Solicitud aprobada. Token temporal generado (válido por 30 min).",
                "token_temporal": token_plano,
                "expira_en": expira,
            }

        cur.execute(
            """
            UPDATE solicitudes_seguridad
            SET estado = 'rechazada',
                aprobado_por = %s,
                motivo_rechazo = %s,
                resuelto_en = NOW()
            WHERE id = %s;
            """,
            (admin_id, motivo_rechazo or "Rechazada por administrador", solicitud_id),
        )
        registrar_auditoria(
            cur,
            usuario_id=admin_id,
            accion="RECHAZAR_RECUPERACION_CLAVE",
            tabla_afectada="solicitudes_seguridad",
            registro_id=solicitud_id,
            detalle={"usuario_afectado_id": sol["usuario_id"], "motivo": motivo_rechazo},
            ip_origen=ip_origen,
        )
        return {"mensaje": "Solicitud rechazada y registrada en auditoría."}


def restablecer_clave_con_token(token: str, nueva_password: str, ip_origen: str | None) -> dict[str, str]:
    token_hasheado = hash_token(token)
    nueva_hash = hash_password(nueva_password)

    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, usuario_id, estado, expira_en
            FROM solicitudes_seguridad
            WHERE token_hash = %s FOR UPDATE;
            """,
            (token_hasheado,),
        )
        sol = cur.fetchone()
        if not sol or sol["estado"] != "aprobada":
            raise HTTPException(status_code=400, detail="Token inválido o no aprobado.")

        if sol["expira_en"] < datetime.now(timezone.utc):
            cur.execute("UPDATE solicitudes_seguridad SET estado = 'expirada' WHERE id = %s;", (sol["id"],))
            raise HTTPException(status_code=400, detail="El token ha expirado. Solicite uno nuevo al Admin.")

        cur.execute("UPDATE usuarios SET password_hash = %s WHERE id = %s;", (nueva_hash, sol["usuario_id"]))
        cur.execute("UPDATE solicitudes_seguridad SET estado = 'completada' WHERE id = %s;", (sol["id"],))

        registrar_auditoria(
            cur,
            usuario_id=sol["usuario_id"],
            accion="CAMBIO_CLAVE_COMPLETADO",
            tabla_afectada="usuarios",
            registro_id=sol["usuario_id"],
            detalle={"solicitud_id": sol["id"]},
            ip_origen=ip_origen,
        )

    return {"mensaje": "Contraseña actualizada correctamente. Ya puede iniciar sesión."}
