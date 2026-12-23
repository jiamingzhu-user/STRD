# STRD: Linking Candidate Selection and Queue-Aware Dispatch for Heterogeneous Multimodal Inference

**Partial code release for manuscript submission and peer review.** This
repository contains the Stage 2 dispatcher of Selective Two-Stage Routing and
Dispatch (STRD). It takes a ranked shortlist as input, screens deployments
using historical profiles, and assigns each arrival to a queue. The example
runs on a CPU with synthetic inputs.

The release covers the scheduling mechanism and two matched controls.
It does **not** reproduce the full paper. The Stage 1 RC-APM router and
training pipeline, checkpoints, measured outcomes, historical profiles,
evaluation traces, and live serving infrastructure are not distributed here.

## Quick start

Use Python 3.9 or later. The example and tests use only the standard library.

```bash
git clone https://github.com/jiamingzhu-user/STRD.git
cd STRD
python example.py
python -m unittest -v
```

Expected output from `example.py`:

```text
STRD          choices: A B A  mean wait: 0.00 s
STRD-noIso    choices: A A A  mean wait: 3.67 s
SEW-fb        choices: A A A  mean wait: 3.67 s
```

The three requests arrive at 0, 1, and 2 seconds. The middle request is
long. Candidate C fails the Heavy-tier OOM gate. A could finish the long
request before B, but it still has a short job in service. STRD sends the
long request to B, leaving A free for the last request. Both controls send
it to A, where the last request waits 10 seconds. These are **synthetic
illustrations**, not benchmark results.

## What to inspect

| File | Purpose |
| --- | --- |
| [strd.py](strd.py) | Profile admission, observed FIFO queues, dispatch costs and selection |
| [replay.py](replay.py) | Event-driven replay with separate service-time lookup |
| [example.py](example.py) | Three-request example with a ranked Top-4 shortlist for the long request |
| [test_strd.py](test_strd.py) | Boundary, fallback, feedback, ordering and cost tests |

### Admission

Each candidate has a request-class profile. The caller supplies compatibility,
profile specificity and historical estimates. If the shortlist contains an
exact-class profile, only exact-class candidates are eligible. The gate
preserves rank order and requires compatibility and all three inclusive bounds:

| Tier | Maximum OOM rate | Maximum infeasibility rate (includes OOM) | Minimum validity rate |
| --- | ---: | ---: | ---: |
| Light | 0.10 | 0.20 | 0.30 |
| Medium | 0.05 | 0.10 | 0.40 |
| Heavy | 0.02 | 0.05 | 0.40 |

If no candidate passes, the caller may supply a preselected class default.
The dispatcher checks it against the same compatibility and rate bounds
and raises `ValueError` if no valid action is available.

### Dispatch

Each deployment has one non-preemptive FIFO queue. Let `n` count unfinished
jobs, including the one in service. Estimated work `W` is the active job's
predicted mean duration minus elapsed time, clipped at zero, plus the sum of
the queued jobs' predicted means. A job that outlasts its estimate stays in
the queue until an observed completion removes it.

STRD minimizes the following cost. Ties preserve the supplied ranking.

```text
isolation = 0                                     if n == 0
            sqrt(n) * max(0, mean - W / n)         otherwise

cost = W + p95 + 30 * oom + 30 * infeasible + 50 * (1 - validity)
       + 5 * level - 175 * utility + 1.8 * isolation
```

Here `mean` and `p95` describe the incoming request's service time in seconds.
Rates and historical `utility` are in [0, 1]. `level` is the profile
coarseness penalty index (0 for exact class, 1 or 2 for coarser profiles).
The controls share the gate, feedback and FIFO implementation:

- **STRD-noIso** sets the isolation term to zero.
- **SEW-fb** minimizes `W + mean`.

## Using your own inputs

Create `Arrival` records as in [example.py](example.py), using unique event
IDs, nondecreasing arrival times in seconds, and a tuple of `Profile` objects
in router order. The manuscript uses Top-4; the dispatcher also accepts
shorter lists. Do not derive profiles or rankings from the realized service
times of the evaluation requests.

```python
from example import synthetic_service, synthetic_trace
from replay import replay

for job in replay(synthetic_trace(), synthetic_service, policy="STRD"):
    print(job.event_id, job.deployment, job.wait, job.response)
```

Supply a callback `service_time(event_id, deployment)` that returns a
positive duration in seconds. Only the replay environment calls it, **after**
the dispatcher commits to a deployment. Completions at an arrival's timestamp
are processed first. Waiting time is measured from arrival to service start;
response time includes service.

## Validation scope

Before release, the authors checked this implementation against the frozen
evaluation records. The admitted sets matched for 2,669 requests, and STRD
matched the selected deployment, waiting time and response time for all
93,415 dispatches across 7 traces and 5 seeds. For all three policies, the
per-cell response P95, response P99 and mean wait matched within 1e-8 seconds.
That comparison used records outside this repository. The public tests
exercise the mechanism on synthetic inputs only.
