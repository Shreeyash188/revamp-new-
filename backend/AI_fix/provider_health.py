"""Per-process availability state. Only transport and HTTP outcomes enter here."""
from dataclasses import dataclass
from threading import Lock
import time

import requests

from . import deadline, telemetry


class Paused(Exception):
    def __init__(self, limited):
        super().__init__("Provider temporarily paused")
        self.limited = limited


@dataclass
class State:
    rate_limits: int = 0
    failures: int = 0
    until: float = 0
    probing: bool = False
    limited: bool = False
    epoch: int = 0


class ProviderHealth:
    def __init__(self, threshold=2, pause=30):
        self.threshold = threshold
        self.pause = pause
        self._lock = Lock()
        self._states = {}

    def retry_delay(self, base):
        """Return the transport circuit's current minimum wait without claiming a probe."""
        with self._lock:
            state = self._states.get(base)
            return max(0.0, state.until - time.monotonic()) if state else 0.0

    def available(self, base, model=None):
        """A non-reserving hint. The call itself still has to claim the probe."""
        with self._lock:
            keys = (base, (base, model)) if model else (base,)
            return all(not state.probing and state.until <= time.monotonic()
                       for key in keys if (state := self._states.get(key)))

    def _enter(self, base):
        with self._lock:
            state = self._states.setdefault(base, State())
            if state.probing or state.until > time.monotonic():
                raise Paused(state.limited)
            state.probing = bool(state.until)
            return state.epoch

    def _finish(self, base, epoch, failed, cooldown):
        with self._lock:
            state = self._states[base]
            if state.epoch != epoch and state.probing:
                # A late reply can extend a wait but cannot release another call's probe.
                if cooldown is not None:
                    state.until = max(state.until, time.monotonic() + cooldown)
                    state.limited = not failed
                return
            if cooldown is not None:
                if not failed and state.epoch == epoch:
                    state.rate_limits = min(3, state.rate_limits + 1)
                    # A short Retry-After is a minimum, not a recovery signal.
                    cooldown = max(cooldown, (self.pause, 120, 240)[state.rate_limits - 1])
                state.until = max(state.until, time.monotonic() + cooldown)
                state.limited = not failed
            elif state.epoch != epoch:
                return  # A concurrent call already opened the circuit.
            elif failed is None:
                # A single slow model does not establish an outage for other models.
                state.probing = False
                return
            elif failed:
                state.failures += 1
                if state.probing or state.failures >= self.threshold:
                    state.until = time.monotonic() + self.pause
                    state.limited = False
                else:
                    return
            else:
                state.rate_limits = 0
                state.failures = 0
                if state.until <= time.monotonic():
                    state.until = 0
                    state.limited = False
                if not state.probing:
                    return
            state.probing = False
            state.epoch += 1

    def call(self, base, send, retry_after, *, model=None):
        if not model:
            return self._request(base, send, retry_after)
        # A slow model must not disable its siblings. A local budget expiry
        # gives us no timing evidence about the remote model.
        key = (base, model)
        epoch = self._enter(key)
        slow = None
        try:
            response = self._request(base, send, retry_after)
            # Access and availability can differ by model on the same endpoint.
            if response.status_code in (401, 402, 403, 404, 408, 410):
                slow = True
            elif response.status_code == 200:
                slow = False
            return response
        except requests.Timeout:
            slow = True
            raise
        except deadline.RunningTimeout:
            if not deadline.request_expired():
                slow = True
            raise
        finally:
            self._finish(key, epoch, slow, None)

    def _request(self, base, send, retry_after):
        epoch = self._enter(base)
        failed = False
        cooldown = None
        try:
            response = deadline.bounded(send)
            failed = None if response.status_code in (401, 402, 403, 404, 408, 410) else response.status_code >= 500
            if response.status_code == 429 or response.status_code == 503:
                cooldown = retry_after(response)
                if failed and cooldown is not None:
                    telemetry.cooldown()
                if response.status_code == 429 and cooldown is None:
                    cooldown = 2.5
            return response
        except (requests.Timeout, TimeoutError):
            failed = None
            raise
        except requests.ConnectionError:
            failed = True
            raise
        finally:
            self._finish(base, epoch, failed, cooldown)


health = ProviderHealth()
