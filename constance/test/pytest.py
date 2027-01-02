"""
Pytest constance override config plugin.

Inspired by https://github.com/pytest-dev/pytest-django/.
"""

from contextlib import ContextDecorator
from functools import wraps

import pytest
from asgiref.sync import iscoroutinefunction

from constance import config as constance_config

from .unittest import AsyncContextManagerMixin
from .unittest import resolve_value


@pytest.hookimpl(trylast=True)
def pytest_configure(config):  # pragma: no cover
    """Register override_config marker."""
    config.addinivalue_line("markers", ("override_config(**kwargs): mark test to override django-constance config"))


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):  # pragma: no cover
    """Validate constance override marker params. Run test with overridden config."""
    marker = item.get_closest_marker("override_config")
    if marker is not None:
        if marker.args:
            pytest.fail("Constance override can not not accept positional args")
        with override_config(**marker.kwargs):
            yield
    else:
        yield


class override_config(AsyncContextManagerMixin, ContextDecorator):
    """
    Override config while running test function.

    Act as context manager and decorator.
    """

    def enable(self):
        """Store original config values and set overridden values."""
        for key in self._to_override:
            self._original_values[key] = resolve_value(getattr(constance_config, key))
        try:
            for key, value in self._to_override.items():
                setattr(constance_config, key, value)
        except BaseException:  # the override is not active, so nothing else calls disable()
            self.disable()
            raise

    def disable(self):
        """Set original values to the config."""
        for key, value in self._original_values.items():
            setattr(constance_config, key, value)

    def __init__(self, **kwargs):
        self._to_override = kwargs.copy()
        self._original_values = {}

    def __call__(self, func):
        if not iscoroutinefunction(func):
            return super().__call__(func)

        @wraps(func)
        async def inner(*args, **kwargs):
            async with type(self)(**self._to_override):
                return await func(*args, **kwargs)

        return inner

    def __enter__(self):
        self.enable()

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disable()


@pytest.fixture(name="override_config")
def _override_config():
    """Make override_config available as a function fixture."""
    return override_config
