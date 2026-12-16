"""Requests sent at a fixed pace while a step changes the deployment."""

import time


class Requests:
    """What a load reports: its duration, its requests and the share that failed. The count of
    requests follows the duration (one request every few seconds): it is not a throughput, and two
    counts compare only through their failure rates."""

    ok = failed = 0
    _started = _stopped = _last_answer = None
    longest_wait = None  # seconds without an answer: measured by loads that call answered()

    def started(self):
        self._started = time.monotonic()

    def answered(self):
        """One request answered: counts it, and measures the wait since the previous answer
        (or the start). A failure shows as a longer wait, whatever its cause."""
        now = time.monotonic()
        since = self._last_answer if self._last_answer is not None else self._started
        if since is not None:
            self.longest_wait = max(self.longest_wait or 0.0, now - since)
        self._last_answer = now
        self.ok += 1

    def stopped(self):
        self._stopped = time.monotonic()
        if self.longest_wait is not None and self._last_answer is not None:
            self.longest_wait = max(self.longest_wait, self._stopped - self._last_answer)

    def summary(self):
        total = self.ok + self.failed
        if self._started is None:
            return f"{total} requests, {self.failed} failed"
        minutes = ((self._stopped or time.monotonic()) - self._started) / 60
        rate = f" ({100 * self.failed / total:.1f} %)" if total else ""
        wait = f", longest wait for an answer {self.longest_wait:.1f} s" if self.longest_wait is not None else ""
        return f"{total} requests in {minutes:.0f} min, {self.failed} failed{rate}{wait}"
