from copy import deepcopy
from threading import Lock

from constance import config
from constance import signals

from . import Backend


class MemoryBackend(Backend):
    """Simple in-memory backend that should be mostly used for testing purposes."""

    _storage = {}
    _lock = Lock()

    def __init__(self):
        super().__init__()

    def get(self, key):
        with self._lock:
            return deepcopy(self._storage.get(key))

    async def aget(self, key):
        # Memory operations are fast enough that we don't need true async here
        return self.get(key)

    def mget(self, keys):
        if not keys:
            return {}
        with self._lock:
            return {key: deepcopy(self._storage[key]) for key in keys if key in self._storage}

    async def amget(self, keys):
        if not keys:
            return {}
        with self._lock:
            return {key: deepcopy(self._storage[key]) for key in keys if key in self._storage}

    def set(self, key, value):
        with self._lock:
            old_value = deepcopy(self._storage.get(key))
            # Copy mutable values so later mutation by the caller (or of a
            # value returned by get/mget) cannot change the stored setting
            # without going through set(), matching the serializing backends.
            value = deepcopy(value)
            self._storage[key] = value
        # Send outside the lock so receivers can read config without deadlocking.
        signals.config_updated.send(sender=config, key=key, old_value=old_value, new_value=deepcopy(value))

    async def aset(self, key, value):
        # Memory operations are fast enough that we don't need true async here
        self.set(key, value)
