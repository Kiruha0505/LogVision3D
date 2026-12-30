"""Bounded cache for serialized map responses in one API process."""

from collections import OrderedDict
from threading import Lock


class CurrentViews:
    def __init__(self, capacity=16, budget=4 * 1024**2):
        self.capacity = capacity
        self.budget = budget
        self.used = 0
        self.bodies = OrderedDict()
        self.lock = Lock()
        self.stripes = [Lock() for _ in range(16)]

    def read(self, filters, state, build):
        with self.stripes[hash(filters) % len(self.stripes)]:
            stamp, error = state()
            key = (stamp, error, filters)
            if stamp:
                with self.lock:
                    if key in self.bodies:
                        self.bodies.move_to_end(key)
                        return self.bodies[key]

            actual, body = build(error)
            # An analysis may have finished while Redis was being read.
            if stamp == actual and stamp and len(body) <= self.budget:
                with self.lock:
                    while self.bodies and (
                        len(self.bodies) >= self.capacity
                        or self.used + len(body) > self.budget
                    ):
                        _, old = self.bodies.popitem(last=False)
                        self.used -= len(old)
                    self.bodies[key] = body
                    self.used += len(body)
            return body
