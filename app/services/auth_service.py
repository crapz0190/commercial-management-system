import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg import errors as pg_errors

from app.core.exceptions import (
    AppError,
    BusinessRuleError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
)
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    registrar_auditoria,
    verify_dummy_password,
    verify_password,
)
from app.database import get_db_cursor

_MSG_SOLICITUD_GENERICA = (
    "Si la cuenta existe y está activa, la solicitud fue enviada al Administrador."
)


def obtener_usuario_activo_por_id(user_id: int) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, nombre, username, email, rol, activo, token_version
            FROM usuarios
            WHERE id = %s;
            """,
            (user_id,),
        )
        user = cur.fetchone()

    if not user or not user["activo"]:
        raise ForbiddenError("Usuario inexistente o dado de baja.", code="USER_INACTIVE")
    return user


def autenticar_usuario(
    identificador: str,
    password: str,
    modo_vista_solicitado: str | None,
) -> dict[str, Any]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT id, nombre, username, email, password_hash, rol, activo, token_version
            FROM usuarios
            WHERE LOWER(username) = LOWER(%s) OR LOWER(email) = LOWER(%s);
            """,
            (identificador, identificador),
        )
        user = cur.fetchone()

        if not user:
            verify_dummy_password(password)
            raise UnauthorizedError(
                "Credenciales inválidas o cuenta desactivada.",
                code="INVALID_CREDENTIALS",
            )

        password_valida = verify_password(password, user["password_hash"])
        if not user["activo"] or not password_valida:
            raise UnauthorizedError(
                "Credenciales inválidas o cuenta desactivada.",
                code="INVALID_CREDENTIALS",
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
        token_version=user["token_version"],
    )

    return {
        "access_token": token_jwt,
        "token_type": "bearer",  # noqa: S105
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
    email_norm = email.strip().lower()
    try:
        with get_db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO usuarios (
                    nombre, username, email, password_hash, rol, creado_por, email_verificado
                )
                VALUES (%s, %s, %s, %s, %s, %s, TRUE)
                RETURNING id, nombre, username, email, rol, activo, creado_en;
                """,
                (nombre.strip(), username.strip(), email_norm, hashed, rol, admin_id),
            )
            creado = cur.fetchone()
            if creado is None:
                raise AppError("No se pudo obtener el operador recién creado.")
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
    except pg_errors.UniqueViolation as exc:
        raise ConflictError(
            "El username o email ya está registrado.",
            code="USER_ALREADY_EXISTS",
        ) from exc


def cambiar_estado_operador(
    usuario_id: int,
    activo: bool,
    motivo: str,
    admin_id: int,
    ip_origen: str | None,
) -> dict[str, Any]:
    if usuario_id == admin_id and not activo:
        raise BusinessRuleError(
            "Un administrador no puede darse de baja a sí mismo.",
            code="SELF_DEACTIVATION_NOT_ALLOWED",
        )

    with get_db_cursor() as cur:
        cur.execute(
            """
            UPDATE usuarios
            SET activo = %s,
                token_version = CASE WHEN %s = FALSE THEN token_version + 1 ELSE token_version END
            WHERE id = %s
            RETURNING id, username, rol, activo;
            """,
            (activo, activo, usuario_id),
        )
        actualizado = cur.fetchone()
        if not actualizado:
            raise NotFoundError("Usuario no encontrado.", code="USER_NOT_FOUND")

        if not activo:
            cur.execute(
                """
                UPDATE solicitudes_seguridad
                SET estado = 'expirada',
                    token_hash = NULL,
                    resuelto_en = COALESCE(resuelto_en, NOW())
                WHERE usuario_id = %s
                  AND estado IN ('pendiente_aprobacion', 'aprobada');
                """,
                (usuario_id,),
            )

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
            """
            SELECT id, activo
            FROM usuarios
            WHERE LOWER(username) = LOWER(%s) OR LOWER(email) = LOWER(%s);
            """,
            (identificador, identificador),
        )
        user = cur.fetchone()

        if not user or not user["activo"]:
            return {"mensaje": _MSG_SOLICITUD_GENERICA}

        cur.execute(
            """
            INSERT INTO solicitudes_seguridad (usuario_id, tipo, estado)
            VALUES (%s, 'recuperacion_password', 'pendiente_aprobacion')
            ON CONFLICT (usuario_id, tipo)
                WHERE estado = 'pendiente_aprobacion'
            DO NOTHING;
            """,
            (user["id"],),
        )

    return {"mensaje": _MSG_SOLICITUD_GENERICA}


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
            raise NotFoundError("Solicitud no encontrada.", code="REQUEST_NOT_FOUND")
        if sol["estado"] != "pendiente_aprobacion":
            raise BusinessRuleError(
                f"La solicitud ya fue procesada ({sol['estado']}).",
                code="REQUEST_ALREADY_PROCESSED",
            )

        if aprobar:
            token_plano = secrets.token_urlsafe(24)
            token_hasheado = hash_token(token_plano)
            expira = datetime.now(UTC) + timedelta(minutes=30)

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

        motivo_final = (motivo_rechazo or "").strip() or "Rechazada por administrador"
        cur.execute(
            """
            UPDATE solicitudes_seguridad
            SET estado = 'rechazada',
                aprobado_por = %s,
                motivo_rechazo = %s,
                resuelto_en = NOW()
            WHERE id = %s;
            """,
            (admin_id, motivo_final, solicitud_id),
        )
        registrar_auditoria(
            cur,
            usuario_id=admin_id,
            accion="RECHAZAR_RECUPERACION_CLAVE",
            tabla_afectada="solicitudes_seguridad",
            registro_id=solicitud_id,
            detalle={"usuario_afectado_id": sol["usuario_id"], "motivo": motivo_final},
            ip_origen=ip_origen,
        )
        return {"mensaje": "Solicitud rechazada y registrada en auditoría."}


def restablecer_clave_con_token(
    token: str,
    nueva_password: str,
    ip_origen: str | None,
) -> dict[str, str]:
    token_hasheado = hash_token(token)
    expirado = False

    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT s.id, s.usuario_id, s.estado, s.expira_en, u.activo
            FROM solicitudes_seguridad s
            JOIN usuarios u ON u.id = s.usuario_id
            WHERE s.token_hash = %s
            FOR UPDATE OF s;
            """,
            (token_hasheado,),
        )
        sol = cur.fetchone()
        if not sol or sol["estado"] != "aprobada" or not sol["activo"]:
            raise BusinessRuleError("Token inválido o no aprobado.", code="RESET_TOKEN_INVALID")

        if sol["expira_en"] < datetime.now(UTC):
            cur.execute(
                """
                UPDATE solicitudes_seguridad 
                SET estado = 'expirada', token_hash = NULL 
                WHERE id = %s;
                """,
                (sol["id"],),
            )
            expirado = True
        else:
            nueva_hash = hash_password(nueva_password)
            cur.execute(
                """
                UPDATE usuarios
                SET password_hash = %s,
                    token_version = token_version + 1
                WHERE id = %s;
                """,
                (nueva_hash, sol["usuario_id"]),
            )
            cur.execute(
                """
                UPDATE solicitudes_seguridad 
                SET estado = 'completada', token_hash = NULL 
                WHERE id = %s;
                """,
                (sol["id"],),
            )
            registrar_auditoria(
                cur,
                usuario_id=sol["usuario_id"],
                accion="CAMBIO_CLAVE_COMPLETADO",
                tabla_afectada="usuarios",
                registro_id=sol["usuario_id"],
                detalle={"solicitud_id": sol["id"]},
                ip_origen=ip_origen,
            )

    if expirado:
        raise BusinessRuleError(
            "El token ha expirado. Solicite uno nuevo al Admin.",
            code="RESET_TOKEN_EXPIRED",
        )

    return {"mensaje": "Contraseña actualizada correctamente. Ya puede iniciar sesión."}
