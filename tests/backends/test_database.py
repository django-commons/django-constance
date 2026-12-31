from unittest import mock

from django.db import OperationalError
from django.test import TestCase
from django.test import TransactionTestCase

from constance import LazyConfig
from constance import settings
from constance.backends.database import DatabaseBackend
from constance.base import Config
from constance.models import Constance
from constance.signals import config_updated
from tests.storage import StorageTestsMixin


class TestDatabase(StorageTestsMixin, TestCase):
    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.database.DatabaseBackend"
        super().setUp()

    def test_read_does_not_reset_a_concurrent_write(self):
        backend = self.config._backend
        get = backend.get
        saved_value = False

        def read_then_write(key):
            value = get(key)
            backend.set(key, saved_value)
            return value

        with (
            mock.patch.object(backend, "get", side_effect=read_then_write),
            mock.patch.object(config_updated, "send", wraps=config_updated.send) as updated,
        ):
            self.assertIs(self.config.BOOL_VALUE, saved_value)

        self.assertIs(backend.get("BOOL_VALUE"), saved_value)
        updated.assert_called_once()

    def test_default_survives_an_unavailable_database_on_initialization(self):
        queryset = type(Constance.objects.all())
        with mock.patch.object(queryset, "get", side_effect=OperationalError):
            self.assertEqual(self.config.INT_VALUE, 1)
        self.assertFalse(Constance.objects.exists())

    def test_database_queries(self):
        # Read and set to default value
        with self.assertNumQueries(5):
            self.assertEqual(self.config.INT_VALUE, 1)

        # Read again
        with self.assertNumQueries(1):
            self.assertEqual(self.config.INT_VALUE, 1)

        # Set value
        with self.assertNumQueries(2):
            self.config.INT_VALUE = 15

    def tearDown(self):
        settings.BACKEND = self.old_backend


class TestDatabaseWithCache(StorageTestsMixin, TestCase):
    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.database.DatabaseBackend"
        self.old_cache_backend = settings.DATABASE_CACHE_BACKEND
        settings.DATABASE_CACHE_BACKEND = "default"
        super().setUp()
        self.config._backend._cache.clear()

    def test_database_queries(self):
        # Read and set to default value
        with self.assertNumQueries(6):
            self.assertEqual(self.config.INT_VALUE, 1)

        # Read again
        with self.assertNumQueries(0):
            self.assertEqual(self.config.INT_VALUE, 1)

        # Set value
        with self.assertNumQueries(3):
            self.config.INT_VALUE = 15

    def test_default_does_not_replace_a_newer_cached_value(self):
        backend = self.config._backend
        queryset = type(Constance.objects.all())
        create = queryset.create

        def create_then_write(*args, **kwargs):
            row = create(*args, **kwargs)
            # Another request saves the setting before the default is cached.
            backend.set("INT_VALUE", 42)
            return row

        with mock.patch.object(queryset, "create", autospec=True, side_effect=create_then_write):
            self.config.INT_VALUE  # noqa: B018

        self.assertEqual(backend.mget(["INT_VALUE"]), {"INT_VALUE": 42})
        self.assertEqual(backend.get("INT_VALUE"), 42)

    def tearDown(self):
        settings.BACKEND = self.old_backend
        settings.DATABASE_CACHE_BACKEND = self.old_cache_backend


class TestDatabaseWithPrefix(TestCase):
    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.database.DatabaseBackend"
        self.old_prefix = settings.DATABASE_PREFIX
        settings.DATABASE_PREFIX = "constance:"
        self.config = Config()

    def tearDown(self):
        settings.BACKEND = self.old_backend
        settings.DATABASE_PREFIX = self.old_prefix

    def test_config_updated_key_has_no_prefix(self):
        updates = []

        def receiver(sender, key, old_value, new_value, **kwargs):
            updates.append((key, old_value, new_value))

        config_updated.connect(receiver)
        self.addCleanup(config_updated.disconnect, receiver)

        self.config.INT_VALUE = 2
        self.config.INT_VALUE = 3

        self.assertEqual(updates, [("INT_VALUE", None, 2), ("INT_VALUE", 2, 3)])
        self.assertEqual(Constance.objects.get().key, "constance:INT_VALUE")


class TestDatabaseBackendConstruction(TestCase):
    """Regression tests for #667: backend construction must not perform I/O."""

    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.database.DatabaseBackend"

    def tearDown(self):
        settings.BACKEND = self.old_backend

    def test_backend_init_does_no_queries(self):
        with self.assertNumQueries(0):
            DatabaseBackend()

    def test_autofill_is_noop_without_cache(self):
        backend = DatabaseBackend()
        with self.assertNumQueries(0):
            backend.autofill()

    def test_backend_init_does_no_queries_with_cache(self):
        old_cache_backend = settings.DATABASE_CACHE_BACKEND
        settings.DATABASE_CACHE_BACKEND = "default"
        try:
            with self.assertNumQueries(0):
                DatabaseBackend()
        finally:
            settings.DATABASE_CACHE_BACKEND = old_cache_backend


class TestDatabaseAsync(TransactionTestCase):
    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.database.DatabaseBackend"
        self.config = Config()

    async def test_lazy_config_first_access_in_async(self):
        # End-to-end: LazyConfig _setup() runs from inside the loop and the
        # awaited value resolves. Companion to TestDatabaseBackendConstruction
        # which is the strict #667 regression test.
        lazy = LazyConfig()
        value = await lazy.INT_VALUE
        self.assertEqual(value, 1)

    def tearDown(self):
        settings.BACKEND = self.old_backend

    async def test_async_read_does_not_reset_a_concurrent_write(self):
        backend = self.config._backend
        aget = backend.aget

        async def read_then_write(key):
            value = await aget(key)
            await backend.aset(key, 42)
            return value

        with mock.patch.object(backend, "aget", side_effect=read_then_write):
            self.assertEqual(await self.config.INT_VALUE, 42)

        self.assertEqual(await backend.aget("INT_VALUE"), 42)

    async def test_aget_returns_none_for_missing_key(self):
        result = await self.config._backend.aget("INT_VALUE")
        self.assertIsNone(result)

    async def test_aget_returns_value(self):
        await self.config._backend.aset("INT_VALUE", 42)
        result = await self.config._backend.aget("INT_VALUE")
        self.assertEqual(result, 42)

    async def test_aset_stores_value(self):
        await self.config._backend.aset("INT_VALUE", 99)
        result = await self.config._backend.aget("INT_VALUE")
        self.assertEqual(result, 99)

    async def test_amget_returns_empty_for_no_keys(self):
        result = await self.config._backend.amget([])
        self.assertEqual(result, {})

    async def test_amget_returns_values(self):
        await self.config._backend.aset("INT_VALUE", 10)
        await self.config._backend.aset("BOOL_VALUE", value=True)
        result = await self.config._backend.amget(["INT_VALUE", "BOOL_VALUE"])
        self.assertEqual(result, {"INT_VALUE": 10, "BOOL_VALUE": True})


class TestDatabaseWithCacheAsync(TransactionTestCase):
    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.database.DatabaseBackend"
        self.old_cache_backend = settings.DATABASE_CACHE_BACKEND
        settings.DATABASE_CACHE_BACKEND = "default"
        self.config = Config()
        self.config._backend._cache.clear()

    def tearDown(self):
        settings.BACKEND = self.old_backend
        settings.DATABASE_CACHE_BACKEND = self.old_cache_backend

    async def test_aget_returns_none_for_missing_key(self):
        result = await self.config._backend.aget("INT_VALUE")
        self.assertIsNone(result)

    async def test_aget_returns_value_from_cache(self):
        # First set a value using async
        await self.config._backend.aset("INT_VALUE", 42)
        # Clear cache and re-fetch to test aget path
        self.config._backend._cache.clear()
        result = await self.config._backend.aget("INT_VALUE")
        self.assertEqual(result, 42)

    async def test_aget_populates_cache(self):
        await self.config._backend.aset("INT_VALUE", 42)
        self.config._backend._cache.clear()

        # aget should populate the cache
        result = await self.config._backend.aget("INT_VALUE")
        self.assertEqual(result, 42)

    async def test_aset_stores_value(self):
        await self.config._backend.aset("INT_VALUE", 99)
        result = await self.config._backend.aget("INT_VALUE")
        self.assertEqual(result, 99)

    async def test_amget_returns_empty_for_no_keys(self):
        result = await self.config._backend.amget([])
        self.assertEqual(result, {})

    async def test_amget_returns_values(self):
        await self.config._backend.aset("INT_VALUE", 10)
        await self.config._backend.aset("BOOL_VALUE", value=True)
        result = await self.config._backend.amget(["INT_VALUE", "BOOL_VALUE"])
        self.assertEqual(result, {"INT_VALUE": 10, "BOOL_VALUE": True})

    async def test_amget_uses_cache(self):
        # Set values using async and ensure they're cached
        await self.config._backend.aset("INT_VALUE", 10)
        await self.config._backend.aset("BOOL_VALUE", value=True)

        result = await self.config._backend.amget(["INT_VALUE", "BOOL_VALUE"])
        self.assertEqual(result["INT_VALUE"], 10)
        self.assertEqual(result["BOOL_VALUE"], True)


def fail_bulk_reads(model):
    """Make the ``key__in`` query used by mget/amget fail like a lost connection."""
    queryset = model._default_manager.all()
    return mock.patch.object(
        type(queryset),
        "_fetch_all",
        side_effect=OperationalError("server closed the connection unexpectedly"),
    )


class TestDatabaseBulkReadErrors(TestCase):
    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.database.DatabaseBackend"
        self.config = Config()

    def tearDown(self):
        settings.BACKEND = self.old_backend

    def test_mget_raises_database_errors(self):
        self.config.INT_VALUE = 42
        with fail_bulk_reads(self.config._backend._model), self.assertRaises(OperationalError):
            self.config._backend.mget(["INT_VALUE"])

    def test_get_values_raises_database_errors(self):
        from constance import utils

        self.config.INT_VALUE = 42
        # utils.get_values() reads through its own LazyConfig, so point it at this backend.
        with (
            mock.patch.object(utils, "config", self.config),
            fail_bulk_reads(self.config._backend._model),
            self.assertRaises(OperationalError),
        ):
            utils.get_values()


class TestDatabaseBulkReadErrorsAsync(TransactionTestCase):
    def setUp(self):
        self.old_backend = settings.BACKEND
        settings.BACKEND = "constance.backends.database.DatabaseBackend"
        self.config = Config()

    def tearDown(self):
        settings.BACKEND = self.old_backend

    async def test_amget_raises_database_errors(self):
        await self.config._backend.aset("INT_VALUE", 42)
        with fail_bulk_reads(self.config._backend._model), self.assertRaises(OperationalError):
            await self.config._backend.amget(["INT_VALUE"])
