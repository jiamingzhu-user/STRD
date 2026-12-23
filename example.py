"""Synthetic size-mismatch example. No measurements or model files required."""

from statistics import mean

from replay import Arrival, replay
from strd import POLICIES, Profile


def synthetic_trace() -> list[Arrival]:
    # An existing short job occupies A. The next job is long on both servers.
    short = Profile("A", 2, 2, 0, 0, 1, 0.8)
    fast = Profile("A", 10, 10, 0, 0, 1, 0.8)
    slow = Profile("B", 14, 14, 0, 0, 1, 0.8)
    rejected = Profile("C", 3, 3, 0.03, 0.04, 1, 0.8)
    backup = Profile("D", 30, 30, 0, 0, 1, 0.8)
    return [
        Arrival("first", 0.0, "Light", (short,)),
        Arrival("long", 1.0, "Heavy", (rejected, fast, slow, backup)),
        Arrival("last", 2.0, "Light", (short,)),
    ]


def synthetic_service(event_id: str, deployment: str) -> float:
    if event_id == "long":
        return {"A": 10.0, "B": 14.0, "C": 3.0, "D": 30.0}[deployment]
    return 2.0


if __name__ == "__main__":
    for policy in POLICIES:
        assignments = replay(synthetic_trace(), synthetic_service, policy)
        choices = " ".join(a.deployment for a in assignments)
        wait = mean(a.wait for a in assignments)
        print(f"{policy:12s}  choices: {choices}  mean wait: {wait:.2f} s")
