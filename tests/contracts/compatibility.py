"""Backward-compatibility checks for versioned OpenAPI contracts."""
from __future__ import annotations

from typing import Any


_LOWER_BOUNDS = ("minimum", "exclusiveMinimum", "minLength", "minItems", "minProperties", "minContains")
_UPPER_BOUNDS = ("maximum", "exclusiveMaximum", "maxLength", "maxItems", "maxProperties", "maxContains")
_SEMANTIC_KEYS = (
    "type", "format", "pattern", "const", "default", "readOnly", "writeOnly",
    "contentEncoding", "contentMediaType", "uniqueItems",
)


def resolve_schema(schema: Any, components: dict[str, Any], seen: frozenset[str] = frozenset()) -> Any:
    """Resolve local OpenAPI component references while preserving $ref siblings."""
    if isinstance(schema, list):
        return [resolve_schema(item, components, seen) for item in schema]
    if not isinstance(schema, dict):
        return schema
    if "$ref" in schema:
        ref = schema["$ref"]
        prefix = "#/components/schemas/"
        if not isinstance(ref, str) or not ref.startswith(prefix):
            return {"$unsupported_ref": ref}
        name = ref[len(prefix):]
        if name not in components:
            return {"$missing_ref": ref}
        if name in seen:
            return {"$ref": ref}
        resolved = resolve_schema(components[name], components, seen | {name})
        if isinstance(resolved, dict):
            siblings = {key: value for key, value in schema.items() if key != "$ref"}
            resolved.update(resolve_schema(siblings, components, seen | {name}))
        return resolved
    return {key: resolve_schema(value, components, seen) for key, value in schema.items()}


def compare_schema(
    previous: Any,
    current: Any,
    previous_components: dict[str, Any] | None = None,
    current_components: dict[str, Any] | None = None,
    path: str = "$",
) -> list[str]:
    """Return compatibility violations; additive optional object fields are allowed."""
    old_components = previous_components or {}
    new_components = current_components or {}
    old = resolve_schema(previous, old_components)
    new = resolve_schema(current, new_components)
    errors: list[str] = []
    if not isinstance(old, dict) or not isinstance(new, dict):
        if old != new:
            errors.append(f"{path}: schema shape changed")
        return errors

    for key in _SEMANTIC_KEYS:
        if key in old or key in new:
            if old.get(key) != new.get(key):
                errors.append(f"{path}: semantic keyword {key!r} changed")

    if "enum" in old:
        if "enum" in new and any(value not in new["enum"] for value in old["enum"]):
            errors.append(f"{path}: previously accepted enum value was removed")
    elif "enum" in new:
        errors.append(f"{path}: a new enum restricts previously unrestricted values")

    old_required = set(old.get("required", []))
    new_required = set(new.get("required", []))
    if old_required != new_required:
        errors.append(f"{path}: required-field semantics changed")

    old_properties = old.get("properties", {})
    new_properties = new.get("properties", {})
    if isinstance(old_properties, dict) and isinstance(new_properties, dict):
        for name, old_property in old_properties.items():
            if name not in new_properties:
                errors.append(f"{path}.{name}: previously defined field was removed")
                continue
            errors.extend(compare_schema(
                old_property, new_properties[name], old_components, new_components,
                f"{path}.{name}",
            ))
        for name in set(new_properties) - set(old_properties):
            if name in new_required:
                errors.append(f"{path}.{name}: newly added field is required")

    old_additional = old.get("additionalProperties", True)
    new_additional = new.get("additionalProperties", True)
    if old_additional is True and new_additional is not True:
        errors.append(f"{path}: additionalProperties became restrictive")
    elif isinstance(old_additional, dict):
        if new_additional is False:
            errors.append(f"{path}: additionalProperties schema became restrictive")
        elif isinstance(new_additional, dict):
            errors.extend(compare_schema(
                old_additional, new_additional, old_components, new_components,
                f"{path}.*",
            ))

    for key in _LOWER_BOUNDS:
        old_value, new_value = old.get(key), new.get(key)
        if new_value is not None and (old_value is None or new_value > old_value):
            errors.append(f"{path}: constraint {key!r} became stricter")
    for key in _UPPER_BOUNDS:
        old_value, new_value = old.get(key), new.get(key)
        if new_value is not None and (old_value is None or new_value < old_value):
            errors.append(f"{path}: constraint {key!r} became stricter")

    if "items" in old and "items" in new:
        errors.extend(compare_schema(old["items"], new["items"], old_components, new_components, f"{path}[]"))
    elif "items" not in old and "items" in new:
        errors.append(f"{path}: new item constraint narrows accepted values")

    for key in ("allOf", "anyOf", "oneOf", "not", "if", "then", "else",
                "patternProperties", "propertyNames", "dependentRequired", "dependentSchemas"):
        if key in old or key in new:
            if old.get(key) != new.get(key):
                errors.append(f"{path}: semantic composition {key!r} changed")
    return errors


def _compare_content(
    old_content: dict[str, Any],
    new_content: dict[str, Any],
    old_components: dict[str, Any],
    new_components: dict[str, Any],
    path: str,
) -> list[str]:
    errors: list[str] = []
    for media_type, old_media in old_content.items():
        if media_type not in new_content:
            errors.append(f"{path}: media type {media_type!r} was removed")
            continue
        old_schema = old_media.get("schema")
        new_schema = new_content[media_type].get("schema")
        if old_schema is not None:
            if new_schema is None:
                errors.append(f"{path}/{media_type}: response/request schema was removed")
            else:
                errors.extend(compare_schema(
                    old_schema, new_schema, old_components, new_components,
                    f"{path}/{media_type}",
                ))
        elif new_schema is not None:
            errors.append(f"{path}/{media_type}: a new schema restricts an unspecified contract")
    return errors


def compare_openapi(baseline: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Compare one service's current OpenAPI artifact against its pinned v1 baseline."""
    errors: list[str] = []
    if current.get("openapi") != baseline.get("openapi"):
        errors.append("OpenAPI dialect changed; establish a reviewed baseline")
    old_major = str(baseline.get("api_version", "")).split(".", 1)[0]
    current_major = str(current.get("info", {}).get("version", "")).split(".", 1)[0]
    if not old_major or current_major != old_major:
        errors.append("API major version changed; add an explicit versioned baseline")

    old_components = baseline.get("schemas", {})
    new_components = current.get("components", {}).get("schemas", {})
    for name, old_schema in old_components.items():
        if name not in new_components:
            errors.append(f"components.schemas.{name}: schema was removed")
            continue
        errors.extend(compare_schema(
            old_schema, new_components[name], old_components, new_components,
            f"components.schemas.{name}",
        ))

    old_operations = baseline.get("operations", {})
    new_paths = current.get("paths", {})
    for path, methods in old_operations.items():
        if path not in new_paths:
            errors.append(f"{path}: API path was removed")
            continue
        for method, old_operation in methods.items():
            new_operation = new_paths[path].get(method)
            operation_path = f"{method.upper()} {path}"
            if new_operation is None:
                errors.append(f"{operation_path}: operation was removed")
                continue
            if old_operation.get("operationId") != new_operation.get("operationId"):
                errors.append(f"{operation_path}: operationId changed")
            current_security = new_operation.get("security", current.get("security", []))
            if old_operation.get("security", []) != current_security:
                errors.append(f"{operation_path}: authorization requirements changed")
            if bool(old_operation.get("deprecated")) != bool(new_operation.get("deprecated")):
                errors.append(f"{operation_path}: deprecation state changed")

            old_parameters = {
                (item.get("in"), item.get("name")): item
                for item in old_operation.get("parameters", [])
            }
            new_parameters = {
                (item.get("in"), item.get("name")): item
                for item in new_operation.get("parameters", [])
            }
            for key, old_parameter in old_parameters.items():
                new_parameter = new_parameters.get(key)
                if new_parameter is None:
                    errors.append(f"{operation_path}: parameter {key} was removed")
                    continue
                if bool(old_parameter.get("required")) != bool(new_parameter.get("required")):
                    errors.append(f"{operation_path}: parameter {key} requiredness changed")
                old_parameter_schema = old_parameter.get("schema")
                new_parameter_schema = new_parameter.get("schema")
                if old_parameter_schema is None and new_parameter_schema is not None:
                    errors.append(f"{operation_path}: parameter {key} gained a restrictive schema")
                elif old_parameter_schema is not None and new_parameter_schema is None:
                    errors.append(f"{operation_path}: parameter {key} schema was removed")
                elif old_parameter_schema is not None:
                    errors.extend(compare_schema(
                        old_parameter_schema, new_parameter_schema,
                        old_components, new_components, f"{operation_path} parameter {key}",
                    ))
            for key, new_parameter in new_parameters.items():
                if key not in old_parameters and new_parameter.get("required"):
                    errors.append(f"{operation_path}: new required parameter {key}")

            old_body = old_operation.get("requestBody")
            new_body = new_operation.get("requestBody")
            if old_body is not None and new_body is None:
                errors.append(f"{operation_path}: request body was removed")
            elif old_body is None and new_body is not None and new_body.get("required"):
                errors.append(f"{operation_path}: new required request body was added")
            elif old_body is not None and new_body is not None:
                if bool(old_body.get("required")) != bool(new_body.get("required")):
                    errors.append(f"{operation_path}: request-body requiredness changed")
                errors.extend(_compare_content(
                    old_body.get("content", {}),
                    new_body.get("content", {}),
                    old_components, new_components, f"{operation_path} request",
                ))

            old_responses = old_operation.get("responses", {})
            new_responses = new_operation.get("responses", {})
            for status, old_response in old_responses.items():
                new_response = new_responses.get(status)
                if new_response is None:
                    errors.append(f"{operation_path}: response {status} was removed")
                    continue
                errors.extend(_compare_content(
                    old_response.get("content", {}),
                    (new_response.get("content") or {}),
                    old_components, new_components, f"{operation_path} response {status}",
                ))
    return errors
