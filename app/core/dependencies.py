from typing import Annotated, Any

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.database import get_db_cursor

security_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)],
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Se requiere token Bearer.", code="AUTH_TOKEN_MISSING")

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
        token_version = payload["tv"]
    except (jwt.PyJWTError, KeyError, ValueError, TypeError) as exc:
        raise UnauthorizedError("Token inválido o expirado.", code="AUTH_TOKEN_INVALID") from exc

    if isinstance(token_version, bool) or not isinstance(token_version, int):
        raise UnauthorizedError("Token inválido o expirado.", code="AUTH_TOKEN_INVALID")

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

    if user["token_version"] != token_version:
        raise UnauthorizedError(
            "La sesión fue invalidada. Inicia sesión nuevamente.",
            code="AUTH_TOKEN_REVOKED",
        )

    modo_vista = payload.get("modo_vista", user["rol"])
    if not isinstance(modo_vista, str) or modo_vista not in ("admin", "cajero"):
        raise UnauthorizedError("Token inválido o expirado.", code="AUTH_TOKEN_INVALID")
    if user["rol"] != "admin":
        modo_vista = user["rol"]
    user["modo_vista"] = modo_vista
    return user


def require_admin(
    current_user: Annotated[dict[str, Any], Depends(get_current_user)],
) -> dict[str, Any]:
    if current_user["rol"] != "admin":
        raise ForbiddenError(
            "Acción restringida exclusivamente a Administradores.",
            code="ADMIN_REQUIRED",
        )
    if current_user["modo_vista"] != "admin":
        raise ForbiddenError(
            "Cambiá a modo vista admin para acceder a esta operación.",
            code="ADMIN_VIEW_REQUIRED",
        )
    return current_user


CurrentUser = Annotated[dict[str, Any], Depends(get_current_user)]
AdminUser = Annotated[dict[str, Any], Depends(require_admin)]
