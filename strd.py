"""Stage 2 of STRD: profile admission and completion-driven dispatch."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import isfinite, sqrt
from typing import Literal, Sequence

Policy = Literal["STRD", "STRD-noIso", "SEW-fb"]
POLICIES = ("STRD", "STRD-noIso", "SEW-fb")

# Maximum OOM, maximum infeasibility (including OOM), minimum output validity.
LIMITS = {
    "Light": (0.10, 0.20, 0.30),
    "Medium": (0.05, 0.10, 0.40),
    "Heavy": (0.02, 0.05, 0.40),
}


@dataclass(frozen=True)
class Profile:
    """Historical class/deployment statistics. Service times are in seconds."""

    deployment: str
    mean: float
    p95: float
    oom: float
    infeasible: float
    validity: float
    utility: float
    level: int = 0
    compatible: bool = True

    def __post_init__(self):
        if not self.deployment or self.level not in (0, 1, 2):
            raise ValueError("Expected a deployment ID and profile level 0, 1 or 2")
        if not all(isfinite(x) and x > 0 for x in (self.mean, self.p95)):
            raise ValueError("Expected finite, positive service estimates")
        if not (0 <= self.oom <= self.infeasible <= 1):
            raise ValueError("Infeasibility must include OOM")
        if not (0 <= self.validity <= 1 and 0 <= self.utility <= 1):
            raise ValueError("Validity and utility must be in [0, 1]")


def admit(shortlist: Sequence[Profile], tier: str) -> list[Profile]:
    """Filter without reordering. Specificity is checked on the raw shortlist."""
    if tier not in LIMITS:
        raise ValueError(f"Unknown tier: {tier}")
    if len({p.deployment for p in shortlist}) != len(shortlist):
        raise ValueError("Duplicate deployment in shortlist")
    oom_max, inf_max, quality_min = LIMITS[tier]
    has_exact = any(p.level == 0 for p in shortlist)
    return [
        p for p in shortlist
        if p.compatible and (not has_exact or p.level == 0)
        and p.oom <= oom_max and p.infeasible <= inf_max
        and p.validity >= quality_min
    ]


@dataclass(frozen=True)
class Backlog:
    count: int
    wait: float

    @property
    def average(self) -> float:
        return self.wait / self.count if self.count else 0.0


class ObservedQueue:
    """One non-preemptive FIFO. Only a completion event removes a job."""

    def __init__(self):
        self._jobs: deque[tuple[str, float]] = deque()
        self._started = 0.0

    def commit(self, event_id: str, now: float, estimate: float) -> None:
        if not self._jobs:
            self._started = now
        self._jobs.append((event_id, estimate))

    def complete(self, event_id: str, now: float) -> None:
        if not self._jobs or self._jobs[0][0] != event_id or now < self._started:
            raise ValueError("Invalid FIFO completion")
        self._jobs.popleft()
        if self._jobs:
            self._started = now

    def state(self, now: float) -> Backlog:
        if not self._jobs:
            return Backlog(0, 0.0)
        if now < self._started:
            raise ValueError("Cannot query state before the active job started")
        jobs = iter(self._jobs)
        _, estimate = next(jobs)
        residual = max(estimate - (now - self._started), 0.0)
        return Backlog(len(self._jobs), residual + sum(t for _, t in jobs))


def mismatch(mean: float, state: Backlog) -> float:
    """Unweighted one-sided size mismatch, zero on an idle deployment."""
    return sqrt(state.count) * max(0.0, mean - state.average)


def cost(p: Profile, state: Backlog, policy: Policy = "STRD") -> float:
    if policy == "SEW-fb":
        return state.wait + p.mean
    if policy not in ("STRD", "STRD-noIso"):
        raise ValueError(f"Unknown policy: {policy}")
    isolation = 1.8 * mismatch(p.mean, state) if policy == "STRD" else 0.0
    return (
        state.wait + p.p95
        + 30.0 * p.oom + 30.0 * p.infeasible
        + 50.0 * (1.0 - p.validity) + 5.0 * p.level
        - 175.0 * p.utility + isolation
    )


class Dispatcher:
    """A queue per deployment. The policy has no access to realized durations."""

    def __init__(self, policy: Policy = "STRD"):
        if policy not in POLICIES:
            raise ValueError(f"Unknown policy: {policy}")
        self.policy = policy
        self.queues: dict[str, ObservedQueue] = {}

    def complete(self, deployment: str, event_id: str, now: float) -> None:
        self.queues[deployment].complete(event_id, now)

    def dispatch(
        self, event_id: str, now: float, tier: str, shortlist: Sequence[Profile],
        *, default: Profile | None = None,
    ) -> Profile:
        candidates = admit(shortlist, tier)
        if not candidates:
            if default is None or not admit([default], tier):
                raise ValueError("No admitted candidate or valid class default")
            candidates = [default]
        for p in candidates:
            if p.deployment not in self.queues:
                self.queues[p.deployment] = ObservedQueue()

        # min preserves the input ranking on exact ties.
        selected = min(
            candidates,
            key=lambda p: cost(p, self.queues[p.deployment].state(now), self.policy),
        )
        self.queues[selected.deployment].commit(event_id, now, selected.mean)
        return selected
