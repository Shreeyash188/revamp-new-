"""Short-lived process-local cache. Authorization and source retrieval precede every lookup."""
import threading
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
import asyncio
from copy import deepcopy


class Bounded:
    def __init__(self, count, ttl):
        self.count, self.ttl = count, ttl
        self.data = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key):
        with self.lock:
            self.prune()
            return deepcopy(self.data[key][1]) if key in self.data else None

    def prune(self):
        while self.data and next(iter(self.data.values()))[0] <= time.monotonic():
            self.data.popitem(last=False)

    def put(self, key, value):
        with self.lock:
            self.prune()
            self.data.pop(key, None)
            self.data[key] = time.monotonic() + self.ttl, deepcopy(value)
            while len(self.data) > self.count:
                self.data.popitem(last=False)


verified = Bounded(64, 300)
receipts = Bounded(512, 1800)
_locks = {}
_pending = {}


async def share_generation(key, generate):
    """Share only overlapping authorized requests, never persist a partial result."""
    loop = asyncio.get_running_loop()
    slot = (loop, key)
    while (pending := _pending.get(slot)) is not None:
        try:
            return deepcopy(await asyncio.shield(pending))
        except asyncio.CancelledError:
            # A disconnected owner releases the slot. A live waiter can
            # take over with its own deadline, but must honor its own cancel.
            if not pending.cancelled() or asyncio.current_task().cancelling():
                raise
    pending = _pending[slot] = loop.create_future()
    try:
        result = await generate()
        pending.set_result(result)
        return result
    except asyncio.CancelledError:
        pending.cancel()
        raise
    except Exception as error:
        pending.set_exception(error)
        pending.exception()  # No unobserved exception when there are no waiters.
        raise
    finally:
        _pending.pop(slot, None)


@asynccontextmanager
async def serialize(key):
    # Per-event-loop locks avoid waiting on futures owned by another server loop.
    slot = (asyncio.get_running_loop(), key)
    entry = _locks.setdefault(slot, [asyncio.Lock(), 0])
    entry[1] += 1
    try:
        async with entry[0]:
            yield
    finally:
        entry[1] -= 1
        if not entry[1]:
            _locks.pop(slot, None)
