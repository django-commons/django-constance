from threading import Thread
from unittest.mock import patch

from django.test import TestCase
from django.test import TransactionTestCase

from constance import settings
from constance import signals
from constance.base import Config
from tests.storage import StorageTestsMixin


class TestMemory(StorageTestsMixin, TestCase):
    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.memory.MemoryBackend"
        super().setUp()
        self.config._backend._storage = {}

    def tearDown(self):
        self.config._backend._storage = {}
        settings.BACKEND = self.old_backend

    def test_mget_empty_keys(self):
        result = self.config._backend.mget([])
        self.assertEqual(result, {})

    @patch.dict(settings.CONFIG, OPTIONAL=(None, "Optional setting", str))
    def test_reading_none_default_does_not_store_it(self):
        self.assertIsNone(self.config.OPTIONAL)
        self.assertNotIn("OPTIONAL", self.config._backend._storage)

    def test_config_updated_receiver_can_read_config(self):
        seen = []

        def receiver(sender, key, **kwargs):
            if key == "INT_VALUE":
                seen.append(self.config.STRING_VALUE)

        signals.config_updated.connect(receiver)
        self.addCleanup(signals.config_updated.disconnect, receiver)

        # A receiver that reads config used to deadlock on the backend lock; run in a thread so a regression fails
        # instead of hanging the suite.
        thread = Thread(target=setattr, args=(self.config, "INT_VALUE", 2), daemon=True)
        thread.start()
        thread.join(timeout=5)

        self.assertFalse(thread.is_alive(), "config_updated receiver deadlocked reading config")
        self.assertEqual(seen, ["Hello world"])

    def test_mutable_values_are_copied_on_set_and_get(self):
        value = {"items": [1]}
        self.config._backend.set("DICT_VALUE", value)
        value["items"].append(2)
        self.assertEqual(self.config._backend.get("DICT_VALUE"), {"items": [1]})

        returned = self.config._backend.get("DICT_VALUE")
        returned["items"].append(3)
        self.assertEqual(self.config._backend.get("DICT_VALUE"), {"items": [1]})
        self.assertEqual(
            self.config._backend.mget(["DICT_VALUE"]), {"DICT_VALUE": {"items": [1]}}
        )


class TestMemoryAsync(TransactionTestCase):
    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.memory.MemoryBackend"
        self.config = Config()
        self.config._backend._storage = {}

    def tearDown(self):
        self.config._backend._storage = {}
        settings.BACKEND = self.old_backend

    async def test_aget_returns_none_for_missing_key(self):
        result = await self.config._backend.aget("INT_VALUE")
        self.assertIsNone(result)

    @patch.dict(settings.CONFIG, OPTIONAL=(None, "Optional setting", str))
    async def test_reading_none_default_does_not_store_it(self):
        self.assertIsNone(await self.config.OPTIONAL)
        self.assertNotIn("OPTIONAL", self.config._backend._storage)

    async def test_aget_returns_value(self):
        self.config._backend.set("INT_VALUE", 42)
        result = await self.config._backend.aget("INT_VALUE")
        self.assertEqual(result, 42)

    async def test_aset_stores_value(self):
        await self.config._backend.aset("INT_VALUE", 99)
        result = self.config._backend.get("INT_VALUE")
        self.assertEqual(result, 99)

    async def test_amget_returns_empty_for_no_keys(self):
        result = await self.config._backend.amget([])
        self.assertEqual(result, {})

    async def test_amget_returns_values(self):
        self.config._backend.set("INT_VALUE", 10)
        self.config._backend.set("BOOL_VALUE", value=True)
        result = await self.config._backend.amget(["INT_VALUE", "BOOL_VALUE"])
        self.assertEqual(result, {"INT_VALUE": 10, "BOOL_VALUE": True})
