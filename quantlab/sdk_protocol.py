"""Versioned, bounded JSON-lines transport for trusted local SDK processes."""
import base64
import binascii
import hashlib
import json
import math
import re

PROTOCOL = "quantlab2.sdk.v1"
MAX_REQUEST_BYTES = 128 * 1024 * 1024
MAX_RESPONSE_BYTES = 256 * 1024 * 1024
MAX_BINARY_BYTES = 64 * 1024 * 1024
MAX_DEPTH = 40
MAX_INTEGER_DIGITS = 4096
TYPE_KEY = "$ql2_type"

REQUEST_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object", "additionalProperties": False,
    "required": ["protocol", "id", "method"],
    "properties": {
        "protocol": {"const": PROTOCOL},
        "id": {"oneOf": [{"type": "string", "minLength": 1, "maxLength": 128},
                          {"type": "integer", "minimum": 0, "maximum": 9007199254740991}]},
        "method": {"type": "string", "minLength": 1, "maxLength": 128},
        "args": {"type": "array"}, "kwargs": {"type": "object"}
    }
}
RESPONSE_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "oneOf": [
        {"type": "object", "additionalProperties": False, "required": ["protocol", "id", "ok", "result"],
         "properties": {"protocol": {"const": PROTOCOL}, "id": {}, "ok": {"const": True}, "result": {}}},
        {"type": "object", "additionalProperties": False, "required": ["protocol", "id", "ok", "error"],
         "properties": {"protocol": {"const": PROTOCOL}, "id": {}, "ok": {"const": False},
                        "error": {"type": "object", "required": ["code", "type", "message"],
                                  "properties": {"code": {"type": "string"}, "type": {"type": "string"},
                                                 "message": {"type": "string"}}, "additionalProperties": False}}}
    ]
}


class ProtocolError(ValueError):
    """A message violates the declared SDK transport contract."""


def _depth(depth):
    if depth > MAX_DEPTH:
        raise ProtocolError("SDK values exceed the nesting limit")


def encode_value(value, _level=0):
    """Preserve binary files, tuples and dictionaries containing the reserved tag."""
    _depth(_level)
    if value is None or type(value) in (bool, str):
        return value
    if type(value) is int:
        if abs(value) <= 9007199254740991:
            return value
        try:
            decimal = str(value)
        except ValueError:
            raise ProtocolError("SDK integer exceeds its decimal length limit") from None
        if len(decimal.lstrip("-")) > MAX_INTEGER_DIGITS:
            raise ProtocolError("SDK integer exceeds its decimal length limit")
        return {TYPE_KEY: "integer", "decimal": decimal}
    if type(value) is float:
        if not math.isfinite(value):
            raise ProtocolError("SDK values must contain finite numbers")
        return value
    if isinstance(value, bytes):
        if len(value) > MAX_BINARY_BYTES:
            raise ProtocolError("Binary SDK values exceed 64 MiB")
        return {TYPE_KEY: "bytes", "encoding": "base64", "data": base64.b64encode(value).decode("ascii"),
                "size": len(value), "sha256": hashlib.sha256(value).hexdigest()}
    if isinstance(value, tuple):
        return {TYPE_KEY: "tuple", "items": [encode_value(item, _level + 1) for item in value]}
    if isinstance(value, list):
        return [encode_value(item, _level + 1) for item in value]
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ProtocolError("SDK dictionary keys must be strings")
        if TYPE_KEY in value:
            return {TYPE_KEY: "dict", "items": [[key, encode_value(item, _level + 1)] for key, item in value.items()]}
        return {key: encode_value(item, _level + 1) for key, item in value.items()}
    raise ProtocolError("The SDK cannot encode this result type")


def decode_value(value, _level=0):
    """Validate the wire representation before producing local Python objects."""
    _depth(_level)
    if value is None or type(value) in (bool, int, str):
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise ProtocolError("SDK values must contain finite numbers")
        return value
    if isinstance(value, list):
        return [decode_value(item, _level + 1) for item in value]
    if not isinstance(value, dict):
        raise ProtocolError("SDK values must use JSON or declared binary types")
    if TYPE_KEY not in value:
        return {key: decode_value(item, _level + 1) for key, item in value.items()}
    kind = value[TYPE_KEY]
    if kind == "integer":
        decimal = value.get("decimal")
        if (set(value) != {TYPE_KEY, "decimal"} or not isinstance(decimal, str)
                or not re.fullmatch(r"(?:0|-?[1-9][0-9]{0,4095})", decimal)):
            raise ProtocolError("Invalid exact SDK integer")
        return int(decimal)
    if kind == "bytes":
        if (set(value) != {TYPE_KEY, "encoding", "data", "size", "sha256"} or value["encoding"] != "base64"
                or type(value["size"]) is not int or not 0 <= value["size"] <= MAX_BINARY_BYTES
                or not isinstance(value["data"], str) or len(value["data"]) != 4 * ((value["size"] + 2) // 3)
                or not isinstance(value["sha256"], str) or len(value["sha256"]) != 64):
            raise ProtocolError("Invalid binary SDK value")
        try:
            decoded = base64.b64decode(value["data"], validate=True)
        except (ValueError, binascii.Error):
            raise ProtocolError("Invalid base64 SDK value") from None
        if len(decoded) != value["size"] or hashlib.sha256(decoded).hexdigest() != value["sha256"]:
            raise ProtocolError("Binary SDK value integrity check failed")
        return decoded
    if kind == "tuple" and set(value) == {TYPE_KEY, "items"} and isinstance(value["items"], list):
        return tuple(decode_value(item, _level + 1) for item in value["items"])
    if kind == "dict" and set(value) == {TYPE_KEY, "items"} and isinstance(value["items"], list):
        result = {}
        for pair in value["items"]:
            if not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[0], str) or pair[0] in result:
                raise ProtocolError("Invalid escaped SDK dictionary")
            result[pair[0]] = decode_value(pair[1], _level + 1)
        return result
    raise ProtocolError("Unknown or malformed SDK wire type")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolError("Duplicate JSON field")
        result[key] = value
    return result


def loads(payload):
    try:
        return json.loads(payload, object_pairs_hook=_pairs,
                          parse_constant=lambda _: (_ for _ in ()).throw(ProtocolError("Non-finite JSON value")))
    except (ValueError, UnicodeError, RecursionError) as error:
        raise ProtocolError("Invalid finite UTF-8 JSON message") from error


def dumps(value, *, limit=MAX_RESPONSE_BYTES):
    try:
        payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError, UnicodeError) as error:
        raise ProtocolError("SDK response is not finite UTF-8 JSON") from error
    if len(payload) > limit:
        raise ProtocolError("SDK message exceeds its size limit")
    return payload


def request(payload):
    if not isinstance(payload, (bytes, str)) or len(payload) > MAX_REQUEST_BYTES:
        raise ProtocolError("SDK request exceeds its size limit")
    document = loads(payload)
    if (not isinstance(document, dict) or set(document) - {"protocol", "id", "method", "args", "kwargs"}
            or not {"protocol", "id", "method"} <= set(document) or document["protocol"] != PROTOCOL):
        raise ProtocolError("Invalid SDK request envelope")
    identifier = document["id"]
    if not ((type(identifier) is int and 0 <= identifier <= 9007199254740991)
            or (isinstance(identifier, str) and 1 <= len(identifier) <= 128 and "\x00" not in identifier)):
        raise ProtocolError("Invalid SDK request ID")
    if not isinstance(document["method"], str) or not 1 <= len(document["method"]) <= 128:
        raise ProtocolError("Invalid SDK operation name")
    args, kwargs = document.get("args", []), document.get("kwargs", {})
    if not isinstance(args, list) or not isinstance(kwargs, dict) or TYPE_KEY in kwargs:
        raise ProtocolError("SDK arguments require an array and keyword object")
    document["args"], document["kwargs"] = decode_value(args), decode_value(kwargs)
    return document


def success(identifier, result):
    return {"protocol": PROTOCOL, "id": identifier, "ok": True, "result": encode_value(result)}


def failure(identifier, code, error_type, message):
    return {"protocol": PROTOCOL, "id": identifier, "ok": False,
            "error": {"code": code, "type": error_type, "message": message}}
