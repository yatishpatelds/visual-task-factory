# Findings, v2: a harder set

**Set:** `sets/v2`, 300 tasks (100 per family, seed 2027), made with the
**hard** difficulty profile ([vtf/profiles.py](vtf/profiles.py)), generator
version 3. All 300 passed the five deterministic checks before any model saw
them, on macOS and on Linux.

**Models:** `claude-sonnet-5-5` and `claude-haiku-4-5`, the same models and
prompt as v1, each asked every task once: 600 replies, all graded by code
(grader 2). No request failed.

All figures come from `results/v2/results.jsonl`. The tables and charts are
in `results/v2/report/`. The web app shows both sets (Results and Explorer,
"v2 · hard").

## Why a v2

On v1, Sonnet 5.5 scored 99%: the set separated the two models but could not
rank Sonnet against anything stronger. v2 pushes every dial on which v1 showed
models starting to fail:

| Dial | v1 (standard) | v2 (hard) |
|---|---|---|
| Bars per chart | 3–14 | 10–20, top two values within 1–6% of the range for highest/lowest questions |
| Log-scale bar charts | 20% | 40% |
| Value labels printed on bars | 35% | 10% |
| Line chart series | 1–4 | 3–6 |
| Pie slices | 3–9 | 7–12, top two within 3–10% |
| Invoice rows | 2–12 | 12–20 |
| Invoice font | 14–22 px | 12–16 px |
| Invoice tilt | 0–5°, half upright | 0–8°, three in four tilted |
| Blur / speckle noise / faded ink | up to 1.2 px / 5% / 25% | up to 1.5 px / 7% / 40% |
| Shapes per scene | 4–30 | 25–50, smaller |
| Overlap / look-alike colours | 35% / 30% (teal, pink) | 50% / 70% (also navy, lime) |
| Graph nodes / edge density | 4–12 / 0.2–0.5 | 9–16 / 0.35–0.6, nodes on a circle |

Two rules keep "harder" from becoming "unfair". In a crowded shape scene,
every shape stays at least half visible (the least visible shape in the set is
recorded per scene). In a graph, a line that would pass under another node's
disc is left out, so no line can read as two links.

## Headline

| Model | All | Charts | Diagrams | Invoices | v1 |
|---|---|---|---|---|---|
| claude-sonnet-5-5 | **97%** (292/300) | 100% | 98% | 94% | 99% |
| claude-haiku-4-5 | **37%** (111/300) | 57% | 30% | 24% | 75% |

- **The gap widened from 24 points to 60.** Sonnet lost 2 points; Haiku lost
  38.
- **Sonnet still reads charts perfectly** (100 of 100, including 20-bar log
  charts and six-series line charts). All 8 of its errors are on invoices and
  dense graphs.
- **Haiku collapses wherever a task needs counting or careful reading of
  small, degraded text.** It holds up only on questions it also did well on in
  v1: a pie slice's share (13 of 14), a line's peak month (7 of 8) and value
  (10 of 13).

## Haiku 4.5's weaknesses at this difficulty

1. **Counting many shapes: 0 of 31.** Every count is too high, by 3 to 37
   (median 13). v1 showed the same bias at 11–30 shapes; at 25–50 it never
   gets a count right. Counting one colour and kind is better (10 of 21) and
   falls with crowding: 7 of 12 with 25–34 shapes, 1 of 4 with 45–50.
2. **Counting invoice rows: 2 of 20.** Misses go both ways (from 11 too few
   to 5 too many), so this is losing track of rows, not a bias.
3. **Everything on a dense invoice.** 24% overall; the highest line total
   2 of 15, a quantity 2 of 12, the total 4 of 15. Tilt makes it worse (9 of
   27 upright, 3 of 24 at 8°), but even upright pages with 12–20 rows defeat
   it.
4. **Node degree on dense graphs: 3 of 20,** off by up to 6. On "are A and B
   linked" it answers "no" well (9 of 11) and "yes" badly (3 of 10): it
   misses lines more often than it invents them.
5. **Long bar charts.** 40% on bar questions overall; 11 of 23 with 10–14
   bars, 11 of 32 with 15–20. The difference between two bars: 3 of 14, and
   unlike v1 none of the misses is a reversed sign: the bars are misread.
   Log scales: 13 of 38, against 9 of 17 on linear axes.

## Sonnet 5.5's eight errors

| Task | Question | Expected | Reply | Conditions |
|---|---|---|---|---|
| diagrams-0071 | Degree of a node | 8 | 9 | 16 nodes, 59 lines |
| diagrams-0072 | Degree of a node | 7 | 6 | 15 nodes, 47 lines |
| documents-0002 | Invoice number | INV-72978 | INV-72028 | faded, 12 px, blur 0.8, noise 5% |
| documents-0004 | Total due | 30326.57 | 30328.57 | tilted 8°, noise 7%, 20 rows |
| documents-0019 | Invoice number | INV-42630 | INV-42830 | blur 1.2, noise 7% |
| documents-0069 | Invoice date | 2025-06-07 | 2025-06-03 | faded, 12 px, tilted 8° |
| documents-0096 | Number of rows | 13 | 14 | tilted 8°, 13 rows |
| documents-0070 | Quantity of an item | 11 | (none) | faded, 12 px, tilted 8°, 19 rows |

- Five are single-digit misreads (6↔8, 7↔0, 3↔7) under noise and blur.
- **documents-0070 is not a misread:** Sonnet reasoned at length and reached
  the 1,024-token reply limit before giving an answer, so the reply is empty
  and graded wrong, as the rules say. It is the only reply in either set cut
  off this way. Sonnet explained before answering in 64 of its 300 replies
  (v1: 42); Haiku in 8.
- On tilted invoices Sonnet is unaffected up to 5° (all 22 right at 5°) and
  slips at 8° (20 of 24).

## One change after the first run, and why

The first draw of v2 had 23 invoices with faded ink **and** blur of 1.2 px or
more. Looking at the errors, the invoice number and several digits on those
pages were unreadable to a person too: Sonnet scored 13 of 23 on them, against
95–96% with either setting alone. A benchmark item nobody can read measures
noise, not the model, so the hard profile gained one rule: a faded invoice
draws its blur from the lighter values only (0 or 0.8 px). Every approved
range stayed the same.

- Only those 23 invoices changed. The other 277 tasks are byte-for-byte the
  same as in the first draw, and their 554 replies were kept unchanged. The
  23 redrawn tasks were asked of both models once (46 requests).
- First draw: Sonnet 284/300, Haiku 108/300. Final: 292 and 111. On the 23
  redrawn invoices Sonnet now scores 21 of 23.
- The decision was made from the images' legibility and is the same for both
  models; it is stated here because it was made after seeing results. A test
  keeps the rule in place.

## Limits of this set

- **Sonnet is near the ceiling again outside invoices** (100% on charts, 98%
  on diagrams). v2 ranks Haiku far below Sonnet, but to rank Sonnet against a
  stronger model, invoices and dense graphs are where the room is.
- **The checks still do not read the picture.** They prove the answer follows
  from the data and that the seed rebuilds the image, not that every printed
  digit is legible. The faded-and-blurred invoices were found by looking at
  errors. Other combinations (12 px type, 7% noise, 8° tilt) remained readable
  in the images inspected, but not every image was inspected.
- **Small groups.** Many question types have 10–20 tasks; one reply moves
  them by 5–10%. The dials are drawn at random, not controlled, so a row of a
  factor table mixes other dials too.
- **Graphs are on a circle only.** Scattered layouts cannot place 9–16 nodes
  with every line clear of other nodes, so the hard profile does not use them.
  v1 found circle layouts harder for Haiku; v2 cannot compare the two.
- **Each task was asked once per model**, temperature 0 for Haiku and the
  default for Sonnet 5.5 (which refuses the setting), as in v1.

## Cost and speed

| Model | Median seconds per reply | Input tokens | Output tokens |
|---|---|---|---|
| claude-sonnet-5-5 | 1.7 | 253,154 | 53,161 |
| claude-haiku-4-5 | 0.7 | 248,761 | 3,145 |

The tokens are for the final 600 replies. The first draw's 46 replaced
replies used another 54,258 input and 6,887 output tokens.

Reproduce the set and check it:

```bash
vtf generate --out sets/v2 --per-family 100 --seed 2027 --profile hard
vtf validate sets/v2
vtf report sets/v2 --results results/v2/results.jsonl --out results/v2/report
```
