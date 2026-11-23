"""Проверка ответов API по контракту docs/openapi.yaml.

assert_contract(response, "/listings/{listingId}", "get") проверяет, что код
ответа объявлен в схеме (для 2xx) и тело соответствует JSON-схеме ответа.
"""
import functools

import jsonschema
import yaml
from django.conf import settings

CONTRACT_PATH = settings.BASE_DIR / "docs" / "openapi.yaml"
_SKIP_KEYS = {"example", "description", "summary"}


@functools.cache
def contract() -> dict:
    with open(CONTRACT_PATH, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _to_json_schema(node):
    """OpenAPI 3.0 → JSON Schema: nullable превращается в type: [..., "null"]."""
    if isinstance(node, list):
        return [_to_json_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    result = {key: _to_json_schema(value) for key, value in node.items() if key not in _SKIP_KEYS}
    if result.pop("nullable", False):
        if "type" in result:
            result["type"] = [result["type"], "null"]
        if "enum" in result:
            result["enum"] = [*result["enum"], None]
    return result


@functools.cache
def _components() -> dict:
    return _to_json_schema(contract()["components"])


def response_schema(path: str, method: str, status_code: int) -> dict:
    responses = contract()["paths"][path][method.lower()]["responses"]
    if str(status_code) in responses:
        return responses[str(status_code)]["content"]["application/json"]["schema"]
    assert status_code >= 400, f"{method.upper()} {path}: код {status_code} не объявлен в контракте"
    return responses["default"]["content"]["application/json"]["schema"]


def assert_contract(response, path: str, method: str):
    schema = response_schema(path, method, response.status_code)
    root = {"allOf": [_to_json_schema(schema)], "components": _components()}
    jsonschema.validate(response.json(), root, cls=jsonschema.Draft7Validator)
    return response.json()
