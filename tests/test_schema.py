"""РЎРІРµСЂРєР° РєРѕРґР° СЃ РєРѕРЅС‚СЂР°РєС‚РѕРј docs/openapi.yaml С‡РµСЂРµР· СЃС…РµРјСѓ drf-spectacular."""
import pytest
from drf_spectacular.generators import SchemaGenerator

from .contract import contract

PREFIX = "/api/v1"
METHODS = {"get", "post", "put", "patch", "delete"}
# РЎР»СѓР¶РµР±РЅС‹Рµ РјРµС‚РѕРґС‹, РєРѕС‚РѕСЂС‹С… РЅРµС‚ РІ РєРѕРЅС‚СЂР°РєС‚Рµ (СЃСЃС‹Р»РєР° РёР· РїРёСЃСЊРјР° РїРѕРґС‚РІРµСЂР¶РґРµРЅРёСЏ РїРѕС‡С‚С‹)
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


def test_contract_has_44_methods():
    assert len(_operations(contract()["paths"])) == 44


def test_every_contract_method_is_implemented(generated):
    expected = _operations(contract()["paths"])
    actual = _operations(generated["paths"], PREFIX)
    missing = sorted(set(expected) - set(actual))
    assert not missing, f"РќРµ СЂРµР°Р»РёР·РѕРІР°РЅС‹: {missing}"
    extra = sorted(set(actual) - set(expected) - EXTRA_OPERATIONS)
    assert not extra, f"РњРµС‚РѕРґС‹ РІРЅРµ РєРѕРЅС‚СЂР°РєС‚Р°: {extra}"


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
        assert want == have, f"{key}: РІ РєРѕРЅС‚СЂР°РєС‚Рµ {want}, РІ РєРѕРґРµ {have}"


def test_public_methods_match(generated):
    """РњРµС‚РѕРґС‹ Р±РµР· Р°РІС‚РѕСЂРёР·Р°С†РёРё РІ РєРѕРЅС‚СЂР°РєС‚Рµ (security: []) РґРѕР»Р¶РЅС‹ Р±С‹С‚СЊ РѕС‚РєСЂС‹С‚С‹ Рё РІ РєРѕРґРµ."""
    expected = _operations(contract()["paths"])
    actual = _operations(generated["paths"], PREFIX)
    for key, op in expected.items():
        is_public = op.get("security") == []
        # drf-spectacular РЅРµ РїРёС€РµС‚ security Сѓ РѕС‚РєСЂС‹С‚С‹С… РјРµС‚РѕРґРѕРІ
        generated_public = not actual[key].get("security")
        assert is_public == generated_public, key
        if not is_public:
            assert actual[key]["security"] == [{"bearerAuth": []}], key
