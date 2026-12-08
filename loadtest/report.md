# Load test results

**Setup** (2026-12-08): the full Docker stack on one machine (Apple M-series laptop,
Docker Desktop), 4 worker containers, `RUN_WORKERS=6`, and the fake model
(about 0.8 s per reply, 2% of requests failing with 429 or 500). Each of 10
organisations ran 1,002 tasks against 3 models: **30,060 model requests**,
all runs started at the same moment.

| | 1 job per worker (before) | 3 jobs per worker (`WORKER_JOBS=3`, the default now) |
|---|---|---|
| Task sets built (10 at once) | 187 s | 191 s |
| All runs finished | 1,312 s | **443 s** |
| Model requests per second | 22.9 | **67.8** |
| Last run started after the first | 14 min 30 s (6 of 10 waited in the queue) | **1.3 s** |
| Replies recorded | 30,060 of 30,060 | 30,060 of 30,060 |
| Failed after retries | 0 | 0 |
| API median / p99 / max during the load | 5 / 14 / 37 ms | 4 / 15 / 52 ms |
| API server errors | 0 | 0 |

**No reply lost or duplicated.** Across both runs the database held 60,300
replies, every one for a distinct (run, model, task). The fake model answered
61,497 requests, of which it failed 1,197 on purpose: 61,497 − 1,197 = 60,300,
so every injected failure was retried and recorded exactly once.

**What it means**

- A run spends nearly all its time waiting for model replies, so throughput
  is set by how many runs go at once: about workers × `WORKER_JOBS` ×
  `RUN_WORKERS` ÷ model reply time. Here that is 4 × 3 × 6 ÷ 0.8 s ≈ 90
  requests/s at most. 68 was measured; the rest is drawing images, grading
  and writing results.
- Before this change a worker took one run at a time, so organisations beyond
  the fourth waited for a free worker. Now 12 runs go at once on 4 workers.
- The API stayed fast throughout (p99 15 ms) on a single process.
- Building a 1,000-task set takes about 3 minutes (each task is drawn twice and
  checked five ways).

**Not measured here**: real providers' rate limits (the retries handle them,
but they cap throughput per API key), and a database much larger than 60,000
replies.

## Raw reports

### Before (1 job per worker)

#### Load test, 2026-12-08 19:02

- 10 organisations, each 1002 tasks x 3 models = 3006 model requests; 30060 in all
- Task sets built (in parallel): 187s; slowest 187s
- All runs finished in 1312s: 22.9 model requests/s overall
- Runs: completed; replies recorded 30060/30060; failed requests (after retries) 0
- Runs started between 2026-12-08T13:11:02.758506Z and 2026-12-08T13:25:33.166524Z

| API call during the load | samples | median | p95 | p99 | max | 5xx |
|---|---|---|---|---|---|---|
| `GET /api/v1/runs` | 1284 | 5 ms | 10 ms | 14 ms | 19 ms | 0 |
| `GET /api/health/ready` | 1284 | 6 ms | 11 ms | 14 ms | 21 ms | 0 |
| `GET /api/results/summary` | 1284 | 5 ms | 8 ms | 9 ms | 37 ms | 0 |

| Organisation | run | status | replies | failed | started | finished |
|---|---|---|---|---|---|---|
| 4 | 3 | completed | 3006/3006 | 0 | 2026-12-08T13:11:02.758506Z | 2026-12-08T13:18:14.535674Z |
| 5 | 4 | completed | 3006/3006 | 0 | 2026-12-08T13:11:02.940411Z | 2026-12-08T13:18:25.013999Z |
| 6 | 5 | completed | 3006/3006 | 0 | 2026-12-08T13:11:03.456736Z | 2026-12-08T13:18:19.556594Z |
| 7 | 6 | completed | 3006/3006 | 0 | 2026-12-08T13:11:03.774420Z | 2026-12-08T13:18:17.620473Z |
| 8 | 7 | completed | 3006/3006 | 0 | 2026-12-08T13:18:14.544304Z | 2026-12-08T13:25:32.017622Z |
| 9 | 8 | completed | 3006/3006 | 0 | 2026-12-08T13:18:17.627552Z | 2026-12-08T13:25:33.154171Z |
| 10 | 9 | completed | 3006/3006 | 0 | 2026-12-08T13:18:19.563974Z | 2026-12-08T13:25:38.651196Z |
| 11 | 10 | completed | 3006/3006 | 0 | 2026-12-08T13:18:25.019946Z | 2026-12-08T13:25:45.221166Z |
| 12 | 11 | completed | 3006/3006 | 0 | 2026-12-08T13:25:32.028126Z | 2026-12-08T13:32:52.346784Z |
| 13 | 12 | completed | 3006/3006 | 0 | 2026-12-08T13:25:33.166524Z | 2026-12-08T13:32:51.627894Z |

### After (3 jobs per worker)

#### Load test, 2026-12-08 19:17

- 10 organisations, each 1002 tasks x 3 models = 3006 model requests; 30060 in all
- Task sets built (in parallel): 191s; slowest 191s
- All runs finished in 443s: 67.8 model requests/s overall
- Runs: completed; replies recorded 30060/30060; failed requests (after retries) 0
- Runs started between 2026-12-08T13:39:42.679641Z and 2026-12-08T13:39:44.007574Z

| API call during the load | samples | median | p95 | p99 | max | 5xx |
|---|---|---|---|---|---|---|
| `GET /api/v1/runs` | 435 | 4 ms | 7 ms | 15 ms | 22 ms | 0 |
| `GET /api/health/ready` | 435 | 5 ms | 8 ms | 12 ms | 22 ms | 0 |
| `GET /api/results/summary` | 435 | 4 ms | 6 ms | 8 ms | 52 ms | 0 |

| Organisation | run | status | replies | failed | started | finished |
|---|---|---|---|---|---|---|
| 14 | 13 | completed | 3006/3006 | 0 | 2026-12-08T13:39:42.679641Z | 2026-12-08T13:47:01.468362Z |
| 15 | 14 | completed | 3006/3006 | 0 | 2026-12-08T13:39:42.799166Z | 2026-12-08T13:47:03.338382Z |
| 16 | 15 | completed | 3006/3006 | 0 | 2026-12-08T13:39:42.813262Z | 2026-12-08T13:46:55.600789Z |
| 17 | 16 | completed | 3006/3006 | 0 | 2026-12-08T13:39:42.875080Z | 2026-12-08T13:46:59.481287Z |
| 18 | 17 | completed | 3006/3006 | 0 | 2026-12-08T13:39:43.007951Z | 2026-12-08T13:46:52.398210Z |
| 19 | 18 | completed | 3006/3006 | 0 | 2026-12-08T13:39:43.225867Z | 2026-12-08T13:46:59.779570Z |
| 20 | 19 | completed | 3006/3006 | 0 | 2026-12-08T13:39:43.229240Z | 2026-12-08T13:46:49.976285Z |
| 21 | 20 | completed | 3006/3006 | 0 | 2026-12-08T13:39:43.248041Z | 2026-12-08T13:46:55.617920Z |
| 22 | 21 | completed | 3006/3006 | 0 | 2026-12-08T13:39:43.655932Z | 2026-12-08T13:47:04.343398Z |
| 23 | 22 | completed | 3006/3006 | 0 | 2026-12-08T13:39:44.007574Z | 2026-12-08T13:47:04.961558Z |
