import enum
import json
import uuid
from datetime import date
from datetime import datetime
from datetime import time
from datetime import timedelta
from decimal import Decimal
from unittest import TestCase

from constance.codecs import JSONEncoder
from constance.codecs import dumps
from constance.codecs import loads
from constance.codecs import register_type


class TestJSONSerialization(TestCase):
    def setUp(self):
        self.datetime = datetime(2023, 10, 5, 15, 30, 0)
        self.date = date(2023, 10, 5)
        self.time = time(15, 30, 0)
        self.decimal = Decimal("10.5")
        self.uuid = uuid.UUID("12345678123456781234567812345678")
        self.string = "test"
        self.integer = 42
        self.float = 3.14
        self.boolean = True
        self.none = None
        self.timedelta = timedelta(days=1, hours=2, minutes=3)
        self.list = [1, 2, self.date]
        self.dict = {"key": self.date, "key2": 1}

    def test_serializes_and_deserializes_default_types(self):
        self.assertEqual(dumps(self.datetime), '{"__type__": "datetime", "__value__": "2023-10-05T15:30:00"}')
        self.assertEqual(dumps(self.date), '{"__type__": "date", "__value__": "2023-10-05"}')
        self.assertEqual(dumps(self.time), '{"__type__": "time", "__value__": "15:30:00"}')
        self.assertEqual(dumps(self.decimal), '{"__type__": "decimal", "__value__": "10.5"}')
        self.assertEqual(dumps(self.uuid), '{"__type__": "uuid", "__value__": "12345678123456781234567812345678"}')
        self.assertEqual(dumps(self.string), '{"__type__": "default", "__value__": "test"}')
        self.assertEqual(dumps(self.integer), '{"__type__": "default", "__value__": 42}')
        self.assertEqual(dumps(self.float), '{"__type__": "default", "__value__": 3.14}')
        self.assertEqual(dumps(self.boolean), '{"__type__": "default", "__value__": true}')
        self.assertEqual(dumps(self.none), '{"__type__": "default", "__value__": null}')
        self.assertEqual(dumps(self.timedelta), '{"__type__": "timedelta", "__value__": 93780.0}')
        self.assertEqual(
            dumps(self.list),
            '{"__type__": "default", "__value__": [1, 2, {"__type__": "date", "__value__": "2023-10-05"}]}',
        )
        self.assertEqual(
            dumps(self.dict),
            '{"__type__": "default", "__value__": {"key": {"__type__": "date", "__value__": "2023-10-05"}, "key2": 1}}',
        )
        for t in (
            self.datetime,
            self.date,
            self.time,
            self.decimal,
            self.uuid,
            self.string,
            self.integer,
            self.float,
            self.boolean,
            self.none,
            self.timedelta,
            self.dict,
            self.list,
        ):
            self.assertEqual(t, loads(dumps(t)))

    def test_invalid_deserialization(self):
        with self.assertRaisesRegex(ValueError, "Expecting value"):
            loads("THIS_IS_NOT_RIGHT")
        with self.assertRaisesRegex(ValueError, "Invalid object"):
            loads('{"__type__": "THIS_IS_NOT_RIGHT", "__value__": "test", "THIS_IS_NOT_RIGHT": "THIS_IS_NOT_RIGHT"}')
        with self.assertRaisesRegex(ValueError, "Unsupported type"):
            loads('{"__type__": "THIS_IS_NOT_RIGHT", "__value__": "test"}')

    def test_loads_already_parsed_structure(self):
        # With first_level=False the input is already parsed, so plain
        # scalars are returned as-is instead of being fed to json.loads.
        self.assertEqual(loads({"a": 1, "b": None, "c": "hello"}, first_level=False), {"a": 1, "b": None, "c": "hello"})
        self.assertEqual(loads([1, 2.5, True, "x"], first_level=False), [1, 2.5, True, "x"])
        self.assertEqual(loads("hello", first_level=False), "hello")
        # Encoded values nested in the structure are still decoded.
        self.assertEqual(
            loads({"when": {"__type__": "date", "__value__": "2023-10-05"}}, first_level=False),
            {"when": self.date},
        )
        self.assertEqual(
            loads({"__type__": "default", "__value__": {"a": 1}}, first_level=False),
            {"a": 1},
        )

    def test_handles_unknown_type(self):
        class UnknownType:
            pass

        with self.assertRaisesRegex(TypeError, "Object of type UnknownType is not JSON serializable"):
            dumps(UnknownType())

    def test_custom_type_serialization(self):
        class CustomType:
            def __init__(self, value):
                self.value = value

        register_type(CustomType, "custom", lambda o: o.value, lambda o: CustomType(o))
        custom_data = CustomType("test")
        json_data = dumps(custom_data)
        self.assertEqual(json_data, '{"__type__": "custom", "__value__": "test"}')
        deserialized_data = loads(json_data)
        self.assertTrue(isinstance(deserialized_data, CustomType))
        self.assertEqual(deserialized_data.value, "test")

    def test_register_known_type(self):
        with self.assertRaisesRegex(ValueError, "Discriminator must be specified"):
            register_type(int, "", lambda o: o.value, lambda o: int(o))
        with self.assertRaisesRegex(ValueError, "Type with discriminator default is already registered"):
            register_type(int, "default", lambda o: o.value, lambda o: int(o))
        register_type(int, "new_custom_type", lambda o: o.value, lambda o: int(o))
        with self.assertRaisesRegex(ValueError, "Type with discriminator new_custom_type is already registered"):
            register_type(int, "new_custom_type", lambda o: o.value, lambda o: int(o))

    def test_registered_codec_applies_to_subclasses_of_native_types(self):
        class Platform(enum.IntEnum):
            WEB = 1
            MOBILE = 2

        register_type(Platform, "platform", lambda o: int(o), lambda o: Platform(o))

        # The registered type wins over the default encoding, which would flatten it
        self.assertEqual(dumps(Platform.WEB), '{"__type__": "platform", "__value__": 1}')
        # Compared by identity: an IntEnum member compares equal to its plain int.
        self.assertIs(loads(dumps(Platform.WEB)), Platform.WEB)
        # ... also when nested in a container
        self.assertEqual(
            dumps([Platform.WEB]),
            '{"__type__": "default", "__value__": [{"__type__": "platform", "__value__": 1}]}',
        )
        round_tripped = loads(dumps([Platform.WEB, Platform.MOBILE]))
        self.assertIs(round_tripped[0], Platform.WEB)
        self.assertIs(round_tripped[1], Platform.MOBILE)
        self.assertIs(loads(dumps({"platform": Platform.MOBILE}))["platform"], Platform.MOBILE)
        # Plain values of the native type keep the default encoding
        self.assertEqual(dumps(1), '{"__type__": "default", "__value__": 1}')

    def test_codec_payload_holding_a_registered_type(self):
        class Release(enum.IntEnum):
            PATCH = 1
            MINOR = 2

        class Bundle:
            def __init__(self, releases):
                self.releases = releases

        register_type(Release, "release", lambda o: int(o), lambda o: Release(o))
        register_type(Bundle, "bundle", lambda o: {"releases": o.releases}, lambda o: Bundle(o["releases"]))

        # The payload a codec returns is encoded the same way at the top level
        self.assertEqual(
            dumps(Bundle([Release.PATCH])),
            '{"__type__": "bundle", "__value__": {"releases": [{"__type__": "release", "__value__": 1}]}}',
        )
        # ... and nested in a container, which used to leave the IntEnum to json
        self.assertEqual(
            dumps([Bundle([Release.MINOR])]),
            (
                '{"__type__": "default", "__value__": [{"__type__": "bundle", '
                '"__value__": {"releases": [{"__type__": "release", "__value__": 2}]}}]}'
            ),
        )

        standalone = loads(dumps(Bundle([Release.PATCH])))
        self.assertIs(standalone.releases[0], Release.PATCH)
        nested = loads(dumps([Bundle([Release.MINOR])]))
        self.assertIs(nested[0].releases[0], Release.MINOR)

    def test_encoder_applies_registered_codecs(self):
        class EncoderOnlyType:
            def __init__(self, value):
                self.value = value

        register_type(EncoderOnlyType, "encoder_only", lambda o: o.value, lambda o: EncoderOnlyType(o))
        self.assertEqual(
            json.dumps(EncoderOnlyType("test"), cls=JSONEncoder),
            '{"__type__": "encoder_only", "__value__": "test"}',
        )

    def test_nested_collections(self):
        data = {"key": [[[[{"key": self.date}]]]]}
        self.assertEqual(
            dumps(data),
            (
                '{"__type__": "default", '
                '"__value__": {"key": [[[[{"key": {"__type__": "date", "__value__": "2023-10-05"}}]]]]}}'
            ),
        )
        self.assertEqual(data, loads(dumps(data)))

    def test_dict_with_reserved_keys_round_trips(self):
        # Plain dicts (a supported config type) may contain the keys the
        # codec uses internally; they must not be mistaken for encoded
        # values or rejected on load.
        for data in (
            {"__type__": "foo", "other": 1},
            {"__value__": 1},
            {"__type__": "date", "__value__": "2023-10-05"},
            {"__type__": "dict", "__value__": [["a", 1]]},
            {"__type__": "dict", "__value__": [["a", 1]], "__escaped_dict__": True},
            [{"__type__": "x"}],
            {"a": {"__value__": self.date}},
        ):
            self.assertEqual(data, loads(dumps(data)))

    def test_dict_discriminator_remains_available_for_custom_types(self):
        # "dict" was a valid custom discriminator before escaped dicts, so
        # registering it must keep working and previously stored payloads
        # must still decode through the custom codec.
        class DictType:
            def __init__(self, value):
                self.value = value

        register_type(DictType, "dict", lambda o: o.value, lambda o: DictType(o))
        stored = loads('{"__type__": "dict", "__value__": "test"}')
        self.assertIsInstance(stored, DictType)
        self.assertEqual(stored.value, "test")
        self.assertEqual(loads(dumps(DictType("test"))).value, "test")
        # ... while a plain dict using the reserved keys still round-trips.
        data = {"__type__": "dict", "__value__": [["a", 1]]}
        self.assertEqual(data, loads(dumps(data)))
