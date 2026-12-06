# Visual Task Factory

Innodata AI Hackathon, Track 2 (Visual Problem & Model Evaluation).

**Author:** Yatish Patel ([@yatishpatelds](https://github.com/yatishpatelds))

**Hackathon reviewers:** the walkthrough video is [video/visual-task-factory-walkthrough.mp4](video/visual-task-factory-walkthrough.mp4) (3 min 26 s, captions in the `.srt` beside it), and the technical explanation is [Visual Task Factory - Technical Explanation.pdf](Visual%20Task%20Factory%20-%20Technical%20Explanation.pdf). Results and findings are in [FINDINGS.md](FINDINGS.md).

Visual Task Factory generates visual question tasks whose correct answer is
known by construction, then measures where vision models fail. Each image is
drawn by code from data the generator chose, so the answer is never a model's
opinion, and every reply is graded by code against that answer.

**The problem:** businesses ask vision models to read charts in reports,
figures on invoices and structure in diagrams. A model that misreads a bar,
a total or a link gives a confident wrong number. Before trusting a model with
that work, you need to know which conditions break it: more categories, a log
scale, a tilted or noisy scan, overlapping shapes, a dense graph. This project
measures exactly that, with each difficulty set on purpose and recorded.

## Image families

| Family | Images | Questions | Difficulty dials |
|---|---|---|---|
| `charts` | bar, line and pie charts | a bar's value, the highest or lowest category, a difference, a count, a line's peak month or value, a slice's share | categories, label rotation, log scale, value labels, horizontal bars, gridlines, gap between the top two values, series, markers |
| `documents` | invoices | total, subtotal, invoice number, date, number of line items, an item's quantity, the line item with the highest total | line items, font size, rotation, blur, speckle noise, faded ink, date format |
| `diagrams` | shape scenes and node-link graphs | count shapes of one colour and kind, count all shapes, the leftmost shape's colour, a node's degree, whether two nodes are linked | objects, overlap, similar colours, nodes, edges, layout |

## How it works

1. **Generate** (`vtf generate`). Each task's seed comes from the set's seed,
   the family and the task's index. The family draws the image from data it
   chose and writes `image.png` and `task.json`: the question, the answer, how
   to grade it, the data, and the difficulty settings.
2. **Validate** (`vtf validate`). Five deterministic checks on every task,
   before any model sees it: the seed rebuilds the same pixels and the same
   task; the answer, worked out again from the data by code, matches; the
   answer has the declared type; the question does not contain the answer; the
   image has a sensible size and is not blank.
3. **Evaluate** (`vtf evaluate`). Each model gets the image and the question
   with the answer format, through any OpenAI-compatible endpoint. Replies are
   graded by code, reading the reply's final line first (models that reason
   put the answer last): numbers within a stated tolerance, whole numbers exactly,
   dates in any clear form, one option out of the listed ones, text exactly
   apart from spacing and case. A failed request is recorded and counted as
   wrong, never left out.
4. **Report** (`vtf report`). Accuracy by model, family and question type, and
   how accuracy changes with each difficulty setting, with charts and
   examples of wrong answers. No model takes part.

## Run it

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra dev
cp .env.example .env        # then fill in the endpoint, models and keys

uv run vtf generate --out sets/v1 --per-family 100 --seed 2026
uv run vtf validate sets/v1
uv run vtf evaluate sets/v1 --out results/v1
uv run vtf report sets/v1 --results results/v1/results.jsonl --out results/v1/report
```

`generate` refuses to write into a folder that is not empty. `evaluate`
resumes where it stopped if interrupted. After a change to the grading code,
`uv run vtf regrade sets/v1 --results results/v1/results.jsonl` grades the
stored replies again without asking any model. Tests: `uv run pytest`.

## What is in this repository

| Path | What it is |
|---|---|
| `vtf/` | The pipeline: `families/` (the three generators), `validate.py`, `evaluate.py`, `grading.py`, `report.py` |
| `sets/v1/` | The submitted task set: 300 tasks, 100 per family, seed 2026, each with its `checks.json` |
| `results/v1/` | Every graded reply (`results.jsonl`), and the report tables and charts |
| `FINDINGS.md` | What the results show about each model's strengths and weaknesses |
| `tests/` | Tests for the generators, the checks and the grading |

## Models

The evaluated models are set in `.env` (see `.env.example`). The submitted
results use `claude-sonnet-5-5` and `claude-haiku-4-5`, reached through an
OpenAI-compatible endpoint, at temperature 0 where the model accepts it.
Claude Code (Anthropic) was used as the coding assistant to build this
pipeline; it takes no part in generating, validating or grading tasks.
