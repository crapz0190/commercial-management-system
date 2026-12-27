from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.schemas.errors import ProblemDetails

PROBLEM_MEDIA = "application/problem+json"
PROBLEM_REF = {"$ref": "#/components/schemas/ProblemDetails"}


def problem_response(description: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {PROBLEM_MEDIA: {"schema": PROBLEM_REF}},
    }


AUTH_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: problem_response("No autenticado o token inválido/revocado."),
    403: problem_response("Usuario inactivo o permisos insuficientes."),
}

ADMIN_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: problem_response("No autenticado o token inválido/revocado."),
    403: problem_response("Permisos insuficientes (requiere rol admin) o usuario inactivo."),
}

BAD_REQUEST_RESPONSE: dict[int | str, dict[str, Any]] = {
    400: problem_response("Regla de negocio incumplida o parámetro inválido."),
}

NOT_FOUND_RESPONSE: dict[int | str, dict[str, Any]] = {
    404: problem_response("Recurso no encontrado."),
}

CONFLICT_RESPONSE: dict[int | str, dict[str, Any]] = {
    409: problem_response("Conflicto de unicidad, estado o clave de idempotencia."),
}


def install_custom_openapi(app: FastAPI) -> None:
    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema

        schema = get_openapi(
            title=app.title,
            version=app.version,
            summary=app.summary,
            description=app.description,
            routes=app.routes,
            tags=app.openapi_tags,
        )

        problem_schema = ProblemDetails.model_json_schema(
            ref_template="#/components/schemas/{model}"
        )
        defs = problem_schema.pop("$defs", {})
        components_schemas = schema.setdefault("components", {}).setdefault("schemas", {})
        components_schemas.update(defs)
        components_schemas["ProblemDetails"] = problem_schema

        for path_item in schema.get("paths", {}).values():
            for operation in path_item.values():
                if not isinstance(operation, dict):
                    continue
                responses = operation.get("responses", {})
                if "422" in responses:
                    responses["422"] = problem_response("Error de validación del request.")

        components_schemas.pop("HTTPValidationError", None)
        components_schemas.pop("ValidationError", None)

        app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
