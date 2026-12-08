# Load test

Measures how the platform holds up when many organisations run large
evaluations at the same time, against a fake model, so it costs nothing.

- `fake_model.py`: an OpenAI-compatible endpoint that answers after about 0.8 s
  (`FAKE_LATENCY`) and fails 2% of requests with 429 or 500
  (`FAKE_ERROR_RATE`), to exercise retries.
- `run.py`: creates N organisations, each with M connections to the fake model
  and a task set of T tasks, starts every run at once, and reports build and
  run times, model requests per second, API latency under load, and whether
  every reply was recorded exactly once.

## Run it

On a scratch copy of the stack (never on production data):

```bash
cp .env.example .env    # and set POSTGRES_PASSWORD, VTF_ADMIN_TOKEN, VTF_SECRET_KEY, HTTP_PORT=18100
docker compose -p vtfload -f docker-compose.yml -f loadtest/docker-compose.loadtest.yml \
  up -d --build --scale worker=4
python loadtest/run.py --base http://127.0.0.1:18100 --setup-token "$VTF_ADMIN_TOKEN" \
  --orgs 10 --tasks 1000 --models 3 --out loadtest/report.md
docker compose -p vtfload -f docker-compose.yml -f loadtest/docker-compose.loadtest.yml down -v
```

The overlay sets `ALLOW_PRIVATE_ENDPOINTS=true`, because the fake model is on
the stack's own network.

## Results

Results of the latest run are in [report.md](report.md).
