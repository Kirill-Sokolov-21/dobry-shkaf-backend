"""Сверка кода с контрактом docs/openapi.yaml через схему drf-spectacular."""
import pytest
from drf_spectacular.generators import SchemaGenerator

from .contract import contract

PREFIX = "/api/v1"
METHODS = {"get", "post", "put", "patch", "delete"}
# Служебные методы, которых нет в контракте (ссылка из письма подтверждения почты)
EXTRA_OPERATIONS = {("/auth/email/confirm", "get")}


def _operations(paths, strip_prefix=""):
    result = {}
    for path, item in paths.items():
        for method, operation in item.items():
            if method in METHODS:
                result[(path.removeprefix(strip_prefix), method)] = operation
    return result


@pytest.fixture(scope="module")
def generated():
    return SchemaGenerator().get_schema(request=None, public=True)


def test_contract_has_27_methods():
    assert len(_operations(contract()["paths"])) == 27


def test_every_contract_method_is_implemented(generated):
    expected = _operations(contract()["paths"])
    actual = _operations(generated["paths"], PREFIX)
    missing = sorted(set(expected) - set(actual))
    assert not missing, f"Не реализованы: {missing}"
    extra = sorted(set(actual) - set(expected) - EXTRA_OPERATIONS)
    assert not extra, f"Методы вне контракта: {extra}"


def test_operation_ids_match(generated):
    expected = _operations(contract()["paths"])
    actual = _operations(generated["paths"], PREFIX)
    mismatched = {
        key: (op["operationId"], actual[key].get("operationId"))
        for key, op in expected.items()
        if actual[key].get("operationId") != op["operationId"]
    }
    assert not mismatched


def test_success_codes_match(generated):
    expected = _operations(contract()["paths"])
    actual = _operations(generated["paths"], PREFIX)
    for key, op in expected.items():
        want = {code for code in op["responses"] if code.startswith("2")}
        have = {str(code) for code in actual[key]["responses"] if str(code).startswith("2")}
        assert want == have, f"{key}: в контракте {want}, в коде {have}"


def test_public_methods_match(generated):
    """Методы без авторизации в контракте (security: []) должны быть открыты и в коде."""
    expected = _operations(contract()["paths"])
    actual = _operations(generated["paths"], PREFIX)
    for key, op in expected.items():
        is_public = op.get("security") == []
        # drf-spectacular не пишет security у открытых методов
        generated_public = not actual[key].get("security")
        assert is_public == generated_public, key
        if not is_public:
            assert actual[key]["security"] == [{"bearerAuth": []}], key
