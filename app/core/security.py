from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any

import jwt
from pwdlib import PasswordHash
import psycopg

from app.config import settings

password_hasher = PasswordHash.recommended()  # Argon2id


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(plain_password: str, stored_hash: str) -> bool:
    if stored_hash.startswith("$argon2"):
        return password_hasher.verify(plain_password, stored_hash)
    if settings.app_env == "development":
        return plain_password == stored_hash
    return False


def hash_token(token_plano: str) -> str:
    return hashlib.sha256(token_plano.encode("utf-8")).hexdigest()


def create_access_token(user_id: int, username: str, rol: str, modo_vista: str) -> str:
    expiracion = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {
        "sub": str(user_id),
        "username": username,
        "rol": rol,
        "modo_vista": modo_vista,
        "exp": expiracion,
    }
    return jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[settings.jwt_algorithm],
    )


def registrar_auditoria(
    cur: psycopg.Cursor,
    usuario_id: int | None,
    accion: str,
    tabla_afectada: str,
    registro_id: int | None,
    detalle: dict[str, Any],
    ip_origen: str | None,
    terminal_id: str | None = None,
) -> None:
    cur.execute(
        """
        INSERT INTO logs_auditoria
            (usuario_id, terminal_id, accion, tabla_afectada, registro_id, detalle_json, ip_origen)
        VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s);
        """,
        (usuario_id, terminal_id, accion, tabla_afectada, registro_id, json.dumps(detalle), ip_origen),
    )
