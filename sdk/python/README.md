# vtf-client

A Python client and CI gate for the Visual Task Factory API. Standard library
only, Python 3.10+.

```bash
pip install "git+https://github.com/yatishpatelds/visual-task-factory#subdirectory=sdk/python"
```

## In GitHub Actions

Create an API token in the console (**API tokens**, role *member*) and store it
as a repository secret `VTF_TOKEN`. Build a task set once in the console and
reuse it, so runs stay comparable.

```yaml
name: Vision model check
on:
  pull_request:
  schedule: [{ cron: "0 3 * * *" }]

jobs:
  evaluate:
    runs-on: ubuntu-latest
    steps:
      - uses: yatishpatelds/visual-task-factory/action@main   # or a release tag
        with:
          url: https://vtf.example.com
          token: ${{ secrets.VTF_TOKEN }}
          task-set: Nightly regression
          connections: |
            Production model
          min-accuracy: "0.90"
          baseline: previous        # the last completed run on this set and model
          max-drop: "0.03"          # fail on a drop of more than 3 points
```

The job fails when a check fails, and the report goes to the job's summary
page. The action's inputs are described in
[action/action.yml](../../action/action.yml); its outputs are `run-id`,
`accuracy`, `passed` and `report`.

## On the command line

```bash
export VTF_URL=https://vtf.example.com VTF_TOKEN=vtf_...
vtf-client connections                     # find IDs and names
vtf-client task-sets
vtf-client run --task-set "Nightly regression" --connection "Production model" \
    --min-accuracy 0.9 --baseline previous --max-drop 0.03
vtf-client check 41 --min-accuracy 0.9     # judge a run that already exists
```

Exit status: `0` every check passed, `1` a check failed, `2` the request could
not be made (wrong token, unknown set, server unreachable).

| Option | Meaning |
|---|---|
| `--min-accuracy 0.9` | each model needs at least 90% |
| `--baseline ID` or `previous` | compare with that run, or with the latest earlier completed run on the same task set and connections |
| `--max-drop 0.03` | largest drop from the baseline allowed (default 0) |
| `--require-significance` | fail on a drop only if it is unlikely to be chance |
| `--max-errors N` | fail if more than N model requests failed |
| `--repeats`, `--temperature`, `--max-input-tokens` | as in the console |
| `--retry-errors N` | ask failed requests again up to N times before judging |
| `--timeout-minutes` | cancel the run after this long (default 120) |
| `--summary-file`, `--json` | write the report as Markdown or JSON |

### How the comparison works

Accuracy is measured on a sample of tasks, so a few points either way can be
chance. The report shows each figure's 95% range. When the run and its
baseline used the same task set, they are also compared task by task: how many
tasks got worse and how many got better, with an exact McNemar test. By default
a drop larger than `--max-drop` fails even if it could be chance (strict for
regressions). With `--require-significance` it fails only when the test says
the drop is unlikely to be chance (p < 0.05). Use a larger task set to tell
small differences apart.

## In Python

```python
from vtf_client import Client

vtf = Client("https://vtf.example.com", token="vtf_...")
ts = vtf.create_task_set("Blur sweep", ["documents"], 50, sweep="invoice-blur")  # waits until built
run = vtf.start_run(ts["id"], [vtf.connection_id("Production model")], repeats=3, temperature=None)
run = vtf.wait(run["id"])
summary = vtf.summary(run["id"])
for level in summary["sweep"]["levels"]:
    print(level["value"], level["results"])
for reply in vtf.results(run["id"], outcome="wrong"):
    print(reply["task_id"], reply["answer"], reply["reply"])
```

Errors raise `VTFError` with `status` and `detail`. Requests answered 429 or
503 are retried with a pause.
