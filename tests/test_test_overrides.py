import asyncio
import threading
from unittest import TestResult
from unittest.mock import patch

from asgiref.sync import async_to_sync
from asgiref.sync import iscoroutinefunction
from django.test import Client
from django.test import TestCase
from django.test import TransactionTestCase

from constance import config
from constance.backends.database import DatabaseBackend
from constance.backends.memory import MemoryBackend
from constance.signals import config_updated
from constance.test import override_config


class OverrideConfigFunctionDecoratorTestCase(TestCase):
    """
    Test that the override_config decorator works correctly.

    Test usage of override_config on test method and as context manager.
    """

    def test_default_value_is_true(self):
        """Assert that the default value of config.BOOL_VALUE is True."""
        self.assertTrue(config.BOOL_VALUE)

    @override_config(BOOL_VALUE=False)
    def test_override_config_on_method_changes_config_value(self):
        """Assert that the method decorator changes config.BOOL_VALUE."""
        self.assertFalse(config.BOOL_VALUE)

    def test_override_config_as_context_manager_changes_config_value(self):
        """Assert that the context manager changes config.BOOL_VALUE."""
        with override_config(BOOL_VALUE=False):
            self.assertFalse(config.BOOL_VALUE)

        self.assertTrue(config.BOOL_VALUE)


@override_config(BOOL_VALUE=False)
class OverrideConfigClassDecoratorTestCase(TestCase):
    """Test that the override_config decorator works on classes."""

    def test_override_config_on_class_changes_config_value(self):
        """Assert that the class decorator changes config.BOOL_VALUE."""
        self.assertFalse(config.BOOL_VALUE)


@override_config(INT_VALUE=10, STRING_VALUE="parent")
class OverrideConfigParentTestCase(TestCase):
    expected_int_value = 10

    def test_uses_values_of_nearest_decorator(self):
        self.assertEqual(config.INT_VALUE, self.expected_int_value)
        self.assertEqual(config.STRING_VALUE, "parent")


class OverrideConfigUndecoratedSubclassTestCase(OverrideConfigParentTestCase):
    class client_class(Client):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.int_value_during_setup = config.INT_VALUE

    def test_uses_client_class_of_subclass(self):
        self.assertIsInstance(self.client, self.client_class)

    def test_value_during_setup(self):
        # Django creates the client in _pre_setup
        self.assertEqual(self.client.int_value_during_setup, self.expected_int_value)


@override_config(INT_VALUE=20)
class OverrideConfigDecoratedSubclassTestCase(OverrideConfigUndecoratedSubclassTestCase):
    expected_int_value = 20


class OverrideConfigSubclassTeardownTestCase(TestCase):
    def test_sets_and_restores_values_once(self):
        updates = []

        def on_update(sender, key, old_value, new_value, **kwargs):
            updates.append((key, new_value))

        result = TestResult()
        with override_config(INT_VALUE=1, STRING_VALUE="stored"):
            config_updated.connect(on_update)
            self.addCleanup(config_updated.disconnect, on_update)
            OverrideConfigDecoratedSubclassTestCase("test_uses_values_of_nearest_decorator")(result)
            config_updated.disconnect(on_update)
            self.assertEqual(result.testsRun, 1)
            self.assertTrue(result.wasSuccessful())
            self.assertEqual(config.INT_VALUE, 1)
            self.assertEqual(config.STRING_VALUE, "stored")
        self.assertCountEqual(
            updates,
            [("INT_VALUE", 20), ("STRING_VALUE", "parent"), ("INT_VALUE", 1), ("STRING_VALUE", "stored")],
        )


class OverrideConfigAsyncDecoratorTestCase(TransactionTestCase):
    @override_config(BOOL_VALUE=False)
    async def test_override_config_on_async_method(self):
        self.assertFalse(await config.BOOL_VALUE)
        await asyncio.sleep(0)
        self.assertFalse(await config.BOOL_VALUE)

    def test_async_override_lasts_until_await_completes(self):
        @override_config(BOOL_VALUE=False)
        async def decorated():
            self.assertFalse(await config.BOOL_VALUE)
            await asyncio.sleep(0)
            self.assertFalse(await config.BOOL_VALUE)
            return "completed"

        self.assertTrue(iscoroutinefunction(decorated))
        self.assertEqual(async_to_sync(decorated)(), "completed")
        self.assertTrue(config.BOOL_VALUE)

    def test_async_override_restores_after_exception(self):
        @override_config(BOOL_VALUE=False)
        async def decorated():
            self.assertFalse(await config.BOOL_VALUE)
            await asyncio.sleep(0)
            raise ValueError("test failure")

        with self.assertRaisesMessage(ValueError, "test failure"):
            async_to_sync(decorated)()
        self.assertTrue(config.BOOL_VALUE)

    def test_async_override_with_database_backend(self):
        from constance import settings
        from constance.base import Config

        with patch.object(settings, "BACKEND", "constance.backends.database.DatabaseBackend"):
            database_config = Config()
        with patch("constance.test.unittest.config", database_config):

            @override_config(BOOL_VALUE=False)
            async def decorated():
                self.assertFalse(await database_config.BOOL_VALUE)
                await asyncio.sleep(0)
                self.assertFalse(await database_config.BOOL_VALUE)

            async_to_sync(decorated)()
        self.assertTrue(database_config.BOOL_VALUE)


class OverrideConfigContextManagerTestCase(TestCase):
    async def override_and_exit(self):
        with override_config(BOOL_VALUE=False, STRING_VALUE="overridden"):
            self.assertFalse(await config.BOOL_VALUE)
            self.assertEqual(await config.STRING_VALUE, "overridden")

    def test_restores_stored_value(self):
        self.addCleanup(setattr, config, "STRING_VALUE", config.STRING_VALUE)
        config.STRING_VALUE = "stored"
        with override_config(STRING_VALUE="overridden"):
            self.assertEqual(config.STRING_VALUE, "overridden")
        self.assertEqual(config.STRING_VALUE, "stored")

    def test_restores_values_when_override_fails(self):
        for options in ({"UNKNOWN": 1}, {"STRING_VALUE": object()}):
            with self.subTest(options=options):
                with self.assertRaises((AttributeError, TypeError)), override_config(BOOL_VALUE=False, **options):
                    pass
                self.assertTrue(config.BOOL_VALUE)

    def test_class_decorator_restores_values_when_override_fails(self):
        @override_config(BOOL_VALUE=False, STRING_VALUE=object())
        class DecoratedTestCase(TestCase):
            def test_method(self):
                pass

        result = TestResult()
        DecoratedTestCase("test_method")(result)
        self.assertEqual(len(result.errors), 1)
        self.assertTrue(config.BOOL_VALUE)

    def test_restores_values_in_event_loop_with_redis_backend(self):
        self.addCleanup(setattr, config, "STRING_VALUE", config.STRING_VALUE)
        config.STRING_VALUE = "stored"
        async_to_sync(self.override_and_exit)()
        self.assertTrue(config.BOOL_VALUE)
        self.assertEqual(config.STRING_VALUE, "stored")

    def test_restores_values_in_event_loop_with_memory_backend(self):
        with patch.object(config, "_backend", MemoryBackend()), patch.object(MemoryBackend, "_storage", {}):
            config.STRING_VALUE = "stored"
            async_to_sync(self.override_and_exit)()
            stored = config._backend.mget(["BOOL_VALUE", "STRING_VALUE"])
            self.assertEqual(stored, {"BOOL_VALUE": True, "STRING_VALUE": "stored"})

    def test_async_with_restores_values_with_database_backend(self):
        async def override_and_raise():
            async with override_config(BOOL_VALUE=False, STRING_VALUE="overridden"):
                self.assertFalse(await config.BOOL_VALUE)
                self.assertEqual(await config.STRING_VALUE, "overridden")
                raise ValueError("test failure")

        with patch.object(config, "_backend", DatabaseBackend()):
            config.STRING_VALUE = "stored"
            with self.assertRaisesMessage(ValueError, "test failure"):
                async_to_sync(override_and_raise)()
            self.assertTrue(config.BOOL_VALUE)
            self.assertEqual(config.STRING_VALUE, "stored")

    def test_async_with_restores_values_when_cancelled_during_setup(self):
        override = override_config(BOOL_VALUE=False)
        enable = override.enable

        async def cancel_during_setup():
            loop = asyncio.get_running_loop()
            task = asyncio.current_task()
            cancelled = threading.Event()

            def slow_enable():
                loop.call_soon_threadsafe(task.cancel)
                loop.call_soon_threadsafe(cancelled.set)
                cancelled.wait(timeout=5)
                enable()

            with patch.object(override, "enable", slow_enable):
                async with override:
                    self.fail("entered the block")

        with patch.object(config, "_backend", DatabaseBackend()):
            with self.assertRaises(asyncio.CancelledError):
                async_to_sync(cancel_during_setup)()
            self.assertTrue(config.BOOL_VALUE)
