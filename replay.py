"""Small, deterministic FIFO environment for the public dispatch example."""

from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush
from math import isfinite
from typing import Callable, Iterable

from strd import Dispatcher, Policy, Profile


@dataclass(frozen=True)
class Arrival:
    event_id: str
    time: float
    tier: str
    shortlist: tuple[Profile, ...]
    default: Profile | None = None


@dataclass(frozen=True)
class Assignment:
    event_id: str
    deployment: str
    wait: float
    response: float


def replay(
    arrivals: Iterable[Arrival],
    service_time: Callable[[str, str], float],
    policy: Policy = "STRD",
) -> list[Assignment]:
    """Replay one ordered trace, processing completions before equal-time arrivals."""
    dispatcher = Dispatcher(policy)
    completions: list[tuple[float, int, str, str]] = []
    available: dict[str, float] = {}
    previous = 0.0
    seen = set()
    results = []
    for i, event in enumerate(arrivals):
        now, key = event.time, event.event_id
        if not isfinite(now) or now < previous or not key or key in seen:
            raise ValueError("Use distinct event IDs and nondecreasing, nonnegative times")
        seen.add(key)
        previous = now
        while completions and completions[0][0] <= now:
            end, _, dep, done = heappop(completions)
            dispatcher.complete(dep, done, end)

        chosen = dispatcher.dispatch(
            key, now, event.tier, event.shortlist, default=event.default,
        )
        dep = chosen.deployment
        # The environment looks up only the action that was just committed.
        duration = service_time(key, dep)
        if not isfinite(duration) or duration <= 0:
            raise ValueError("Expected a positive, finite realized duration")
        start = max(now, available.get(dep, 0.0))
        end = start + duration
        available[dep] = end
        heappush(completions, (end, i, dep, key))
        results.append(Assignment(key, dep, start - now, start - now + duration))
    return results
