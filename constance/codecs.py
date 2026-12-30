from __future__ import annotations

import json
import logging
import uuid
from datetime import date
from datetime import datetime
from datetime import time
from datetime import timedelta
from decimal import Decimal
from typing import Any
from typing import Protocol
from typing import TypeVar

logger = logging.getLogger(__name__)

DEFAULT_DISCRIMINATOR = "default"
# Third key marking the escape envelope for plain dicts that contain the
# reserved "__type__" / "__value__" keys. An object with "__type__" plus
# extra keys was always rejected by object_hook, so no previously stored
# value can have this shape and no discriminator (e.g. "dict") is reserved.
ESCAPED_DICT_KEY = "__escaped_dict__"


class JSONEncoder(json.JSONEncoder):
    """Django-constance custom json encoder."""

    def default(self, o):
        codec = _registered_codec(o)
        if codec:
            discriminator, encoder = codec
            return _as(discriminator, encoder(o))
        raise TypeError(f"Object of type {o.__class__.__name__} is not JSON serializable")


def _as(discriminator: str, v: Any) -> dict[str, Any]:
    return {"__type__": discriminator, "__value__": v}


# Types the default encoding already handles. A codec registered for one of them
# would shadow every value of that type, so the default encoding keeps them.
_NATIVE_TYPES = (list, dict, str, int, bool, float, type(None))


def _registered_codec(o):
    for discriminator, (t, _, encoder) in _codecs.items():
        if t in _NATIVE_TYPES:
            continue
        if isinstance(o, t):
            return discriminator, encoder
    return None


def _encode_registered(o):
    """
    Apply registered codecs to a value and to any of them nested in a container.

    The payload a codec produces is encoded the same way whether the value is
    passed to dumps() directly or sits inside a container, so a codec that
    returns a container holding a registered type keeps its discriminator in
    both cases.
    """
    codec = _registered_codec(o)
    if codec:
        discriminator, encoder = codec
        return _as(discriminator, _encode_registered(encoder(o)))
    if isinstance(o, tuple):
        # Tuples get their own discriminator so they do not come back as
        # lists; a codec registered for tuple (checked above) still wins.
        return _as("tuple", [_encode_registered(v) for v in o])
    if isinstance(o, list):
        return [_encode_registered(v) for v in o]
    if isinstance(o, dict):
        if "__type__" in o or "__value__" in o:
            # Escape dicts using the reserved keys as a list of pairs, so
            # they round-trip instead of being read back as encoded values
            # (or rejected as invalid objects).
            return {
                "__type__": "dict",
                "__value__": [[k, _encode_registered(v)] for k, v in o.items()],
                ESCAPED_DICT_KEY: True,
            }
        return {k: _encode_registered(v) for k, v in o.items()}
    return o


def dumps(obj, _dumps=json.dumps, cls=JSONEncoder, default_kwargs=None, **kwargs):
    """Serialize object to json string."""
    default_kwargs = default_kwargs or {}
    # A registered type wins over the default encoding, which would otherwise
    # flatten subclasses of JSON-native types (an IntEnum becomes its int value).
    if _registered_codec(obj) or not isinstance(obj, _NATIVE_TYPES):
        payload = _encode_registered(obj)
    else:
        payload = _as(DEFAULT_DISCRIMINATOR, _encode_registered(obj))
    return _dumps(payload, cls=cls, **dict(default_kwargs, **kwargs))


def loads(s, _loads=json.loads, *, first_level=True, **kwargs):
    """Deserialize json string to object."""
    if first_level:
        return _loads(s, object_hook=object_hook, **kwargs)
    if isinstance(s, dict) and "__type__" not in s and "__value__" not in s:
        return {k: loads(v, first_level=False) for k, v in s.items()}
    if isinstance(s, list):
        return list(loads(v, first_level=False) for v in s)
    return _loads(s, object_hook=object_hook, **kwargs)


def object_hook(o: dict) -> Any:
    """Hook function to perform custom deserialization."""
    if o.keys() == {"__type__", "__value__", ESCAPED_DICT_KEY} and o[ESCAPED_DICT_KEY] is True:
        return dict(o["__value__"])
    if o.keys() == {"__type__", "__value__"}:
        if o["__type__"] == DEFAULT_DISCRIMINATOR:
            return o["__value__"]
        codec = _codecs.get(o["__type__"])
        if codec:
            return codec[1](o["__value__"])
        if o["__type__"] == "tuple":
            return tuple(o["__value__"])
        raise ValueError(f"Unsupported type: {o['__type__']}")
    if "__type__" not in o and "__value__" not in o:
        return o
    logger.error("Cannot deserialize object: %s", o)
    raise ValueError(f"Invalid object: {o}")


T = TypeVar("T")


class Encoder(Protocol[T]):
    def __call__(self, value: T, /) -> str: ...  # pragma: no cover


class Decoder(Protocol[T]):
    def __call__(self, value: str, /) -> T: ...  # pragma: no cover


def register_type(t: type[T], discriminator: str, encoder: Encoder[T], decoder: Decoder[T]):
    if not discriminator:
        raise ValueError("Discriminator must be specified")
    if _codecs.get(discriminator) or discriminator == DEFAULT_DISCRIMINATOR:
        raise ValueError(f"Type with discriminator {discriminator} is already registered")
    _codecs[discriminator] = (t, decoder, encoder)


_codecs: dict[str, tuple[type, Decoder, Encoder]] = {}


def _register_default_types():
    # NOTE: datetime should be registered before date, because datetime is also instance of date.
    register_type(datetime, "datetime", datetime.isoformat, datetime.fromisoformat)
    register_type(date, "date", lambda o: o.isoformat(), lambda o: datetime.fromisoformat(o).date())
    register_type(time, "time", lambda o: o.isoformat(), time.fromisoformat)
    register_type(Decimal, "decimal", str, Decimal)
    register_type(uuid.UUID, "uuid", lambda o: o.hex, uuid.UUID)
    register_type(timedelta, "timedelta", lambda o: o.total_seconds(), lambda o: timedelta(seconds=o))


_register_default_types()
