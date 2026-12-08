# Findings: where vision models misread charts, invoices and diagrams

> A harder follow-up set, v2, is in [FINDINGS-v2.md](FINDINGS-v2.md): Sonnet 5.5 97%, Haiku 4.5 37%.

**Set:** `sets/v1`, 300 tasks (100 per family, seed 2026). All 300 passed
the five deterministic checks before any model saw them.

**Models:** `claude-sonnet-5-5` and `claude-haiku-4-5`, each asked every task
once, so 600 replies, all graded by code. No request failed.

All figures come from `results/v1/results.jsonl`. The full tables and charts
are in `results/v1/report/`. Rebuild them with
`vtf report sets/v1 --results results/v1/results.jsonl --out results/v1/report`.

## Headline

| Model | All | Charts | Diagrams | Documents |
|---|---|---|---|---|
| claude-sonnet-5-5 | **99%** (297/300) | 100% | 100% | 97% |
| claude-haiku-4-5 | **75%** (226/300) | 88% | 66% | 72% |

- **Sonnet 5.5** reads all three kinds of image almost perfectly. All three
  of its errors are on invoices: two on tilted pages and one on a faded, noisy
  scan.
- **Haiku 4.5** has clear, repeatable weak spots: counting, tilted and noisy
  scans, log scales and differences between bars.

## Haiku 4.5's weaknesses, in order of size

1. **Counting many objects.** On "how many shapes in total" it is right on
   5 of 24 (21%). It counts 4 of 4 scenes with up to 10 shapes correctly,
   1 of 9 with 11–20 and 0 of 11 with 21–30. Every wrong count is too high
   (by 1 to 15, median 5). It never undercounts, so the error is a bias, not
   noise.
2. **Counting rows on an invoice.** On "how many line items" it is right on
   5 of 15 (33%), against 14 of 15 for Sonnet.
3. **Tilted invoices.** Across all invoice questions it scores 86% on upright
   pages and 50–76% on pages tilted 1.5–5°. On "which line item has the
   highest total" it is right on 10 of 11 upright invoices and on 1 of 9
   tilted ones. On a tilted page a row's amount sits up to two rows higher
   than its name, and Haiku reads the name from the wrong row.
4. **Image quality.** Heavy blur (1.2 px) drops it from 79% to 52%. Dense
   speckle noise drops it from 80% to 52%. Faded ink drops it from 77% to 55%.
   Sonnet stays at 91% or better at every setting of these three dials.
5. **Similar colours.** When teal and pink appear next to green, blue, red
   and purple, its shape-scene accuracy falls from 67% to 38%. Sonnet gets all
   13 such scenes right.
6. **Charts that need arithmetic or an unusual axis.**
   - The difference between two bars: 6 of 10. Two of the four misses
     (charts-0063, charts-0089) have the right size with the sign reversed:
     the bars were read well enough, but "A minus B" was answered as
     "B minus A". The other two (charts-0038, charts-0053) are misread values.
   - Bar charts with a log scale: 60% (6 of 10), against 89% with a linear
     scale. Part of this gap comes from how the set was built, not from the
     model: see "Limits of this set" below.
   - Bar charts with 11–14 bars: 4 of 7, against 19 of 21 with 3–6.
7. **Graphs drawn on a circle.** Node degree and links: 53% with nodes on a
   circle, against 88% with nodes scattered. On a circle many chords cross
   near the middle and are hard to follow.

What Haiku does reliably (90% or better): the highest and lowest bar, a pie
slice's share, a line's value at a month, an invoice's date and subtotal, and
the leftmost shape's colour.

## Sonnet 5.5's three errors

| Task | Question | Expected | Reply | Conditions |
|---|---|---|---|---|
| documents-0014 | How many line items? | 11 | 10 | faded ink, blur 0.6, noise 0.02 |
| documents-0044 | Which line item has the highest total? | Cleaning wipes | Label printer roll | tilted 3°, noise 0.02 |
| documents-0073 | Which line item has the highest total? | Desk lamp | Copy paper (box) | tilted 5°, 11 items |

On documents-0073, Sonnet named the item one row above the right one: the same
row slip Haiku makes on tilted pages, seen less often.

## How to read these numbers

- **Sonnet 5.5 is near the ceiling on this set**, so the set separates the
  two models well but cannot rank Sonnet against stronger models. The next
  set should push the dials further: more tilt, 15+ invoice rows, 40+ shapes,
  denser graphs and closer colours.
- **Some groups are small.** For example, only 7 charts have 11–14
  categories, and only 10 have a log scale. A single reply moves such a group
  by 10% or more. The direction of each effect above is consistent across
  related questions, but treat exact percentages in small groups as estimates.
- **Grading reads a reply's final line first**, then the whole reply. Sonnet
  sometimes explains before answering (42 of its 300 replies); Haiku never
  did. A first version of the grader read the whole reply. It failed four of
  Sonnet's reasoned replies that ended with the correct option, because
  options were named along the way. The replies were graded again with
  `vtf regrade`, without asking the models again: those four changed to
  correct and no other verdict changed. Tests cover both cases.
- **Temperature:** 0 for Haiku. Sonnet 5.5 refuses a temperature setting, so
  it ran at its default. Each task was asked once.

## Limits of this set

The set and its results are frozen as v1, so these are stated, not patched:
changing a generator or a grading rule after seeing the results would change
what was measured.

- **The log-scale result is confounded.** A value read from a log chart is
  accepted within 8% of the value; on a linear chart, within 3% of the axis
  maximum. The two rules are not equally strict. Under the linear rule, two
  of Haiku's four log misses would pass (charts-0082, charts-0094) and one
  of its passes would fail (charts-0004), giving 7 of 10. There are only 10
  log charts, and some show a single labelled tick on the value axis
  (charts-0038 shows only 10³). Read "60% against 89%" as a direction.
- **The dials are not controlled.** Each task draws all its settings at
  random, so a row in a factor table mixes question types and other dials.
  Each task was asked once per model. The tables show where errors gather;
  they do not isolate the effect of one dial.
- **The checks do not look at the picture.** They prove the answer follows
  from the data and that the seed rebuilds the image. They do not prove the
  image shows the data legibly. With the overlap dial on, four scenes have a
  shape more than half covered (the least visible is 37% visible). Sonnet's
  100% on charts and diagrams is the evidence that the tasks can be answered.
- **One known grading false negative.** On documents-0093 Haiku replied
  "No.INV-87344": the right number, with the printed "No." in front. Text
  answers must match the whole final line, so it is graded wrong. Counting
  it as right would make Haiku 227 of 300.
- **`label_rotation` is wrong for horizontal bar charts.** The setting is
  recorded for every bar chart but drawn only on vertical ones: 8 of the 15
  horizontal charts record 45° or 90° labels that were not drawn. Nothing in
  this document uses that dial; ignore the "label rotation" table in
  `results/v1/report/findings-data.md`.
- **"No overlap" is not exact.** With the overlap dial off, two squares on a
  diagonal can still overlap at a corner. This happens in 4 of the 37 such
  scenes, covering under 1% of a shape.
- **The role names are labels.** The two models are listed as `reasoning`
  and `non_reasoning`, but neither was asked to reason: no thinking setting
  was sent, and both got the same prompt.
- **The rebuild was checked on macOS only.** All 300 tasks rebuild pixel for
  pixel there. The same check on another system has not been run.
- **Tests cover the generators, the checks, the grading and resuming a run.**
  The request code in `evaluate.py` and the tables in `report.py` have none.

## Cost and speed

| Model | Median seconds per reply | Input tokens | Output tokens |
|---|---|---|---|
| claude-sonnet-5-5 | 1.5 | 229,217 | 15,376 |
| claude-haiku-4-5 | 1.1 | 225,309 | 1,678 |

## Since the submission (December 2026)

The set and results above stay frozen as v1. Four of the limits listed are
now handled in the code, without changing what v1 measured:

- **Rebuilds on Linux.** The submitted set has now been rebuilt on Linux too.
  298 of 300 tasks match pixel for pixel. charts-0071 and charts-0072 match in
  question, answer and data, and their images differ in 73 and 71 edge pixels
  (about 0.02%) from anti-aliasing. The rebuild check now allows up to 0.1% of
  pixels to differ, reports the count, and CI runs it on Linux on every change.
- **`label_rotation` on horizontal bar charts.** Generator version 2 records
  `label_rotation` 0 on horizontal charts, where labels are drawn level. A
  set's manifest records its generator version; v1 has none and keeps
  rebuilding by version 1 rules.
- **The documents-0093 false negative.** Grader version 2 accepts a text
  answer with a leading label such as "No." or "Invoice number:". Regrading the
  v1 replies with it changes exactly one verdict, documents-0093 for Haiku 4.5
  (226 to 227 of 300). The results above keep the grader version 1 verdicts;
  new results record the grader version on every row.
- **Tests.** The request code in `evaluate.py` (retries, the temperature
  fallback, errors that never contain the key) and `report.py` now have tests.
