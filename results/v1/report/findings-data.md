# Findings

300 tasks, 2 models, 600 graded replies (0 request errors, counted as wrong).

Every answer was graded by code against the value the image was drawn from.

## Accuracy by model and family

| Model | All | charts | diagrams | documents |
|---|---|---|---|---|
| claude-haiku-4-5 | 75% (226/300) | 88% (88/100) | 66% (66/100) | 72% (72/100) |
| claude-sonnet-5-5 | 99% (297/300) | 100% (100/100) | 100% (100/100) | 97% (97/100) |

## Accuracy by question type

| Question type | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| bar-count | 88% (7/8) | 100% (8/8) |
| bar-diff | 60% (6/10) | 100% (10/10) |
| bar-max | 100% (12/12) | 100% (12/12) |
| bar-min | 100% (5/5) | 100% (5/5) |
| bar-value | 75% (9/12) | 100% (12/12) |
| graph-degree | 71% (15/21) | 100% (21/21) |
| graph-linked | 78% (14/18) | 100% (18/18) |
| invoice-date | 93% (14/15) | 100% (15/15) |
| invoice-lines | 33% (5/15) | 93% (14/15) |
| invoice-number | 75% (9/12) | 100% (12/12) |
| invoice-priciest | 55% (11/20) | 90% (18/20) |
| invoice-qty | 86% (12/14) | 100% (14/14) |
| invoice-subtotal | 91% (10/11) | 100% (11/11) |
| invoice-total | 85% (11/13) | 100% (13/13) |
| line-peak | 81% (13/16) | 100% (16/16) |
| line-value | 100% (14/14) | 100% (14/14) |
| pie-max | 89% (8/9) | 100% (9/9) |
| pie-share | 100% (14/14) | 100% (14/14) |
| shapes-count_all | 21% (5/24) | 100% (24/24) |
| shapes-count_kind | 81% (17/21) | 100% (21/21) |
| shapes-leftmost | 94% (15/16) | 100% (16/16) |

## How difficulty changes accuracy

Each row is one setting of one difficulty dial; the counts show how many tasks had it.

### charts: categories

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 3-6 | 92% (36/39) | 100% (39/39) |
| 7-10 | 88% (21/24) | 100% (24/24) |
| 11-14 | 57% (4/7) | 100% (7/7) |

### charts: gridlines

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 87% (33/38) | 100% (38/38) |
| True | 85% (33/39) | 100% (39/39) |

### charts: horizontal

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 81% (26/32) | 100% (32/32) |
| True | 87% (13/15) | 100% (15/15) |

### charts: label rotation

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0 | 79% (19/24) | 100% (24/24) |
| 45 | 89% (8/9) | 100% (9/9) |
| 90 | 86% (12/14) | 100% (14/14) |

### charts: log scale

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 89% (33/37) | 100% (37/37) |
| True | 60% (6/10) | 100% (10/10) |

### charts: markers

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 94% (15/16) | 100% (16/16) |
| True | 86% (12/14) | 100% (14/14) |

### charts: percent labels

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 89% (8/9) | 100% (9/9) |
| True | 100% (14/14) | 100% (14/14) |

### charts: points

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 6-8 | 80% (8/10) | 100% (10/10) |
| 9-12 | 95% (19/20) | 100% (20/20) |

### charts: series

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 1 | 92% (11/12) | 100% (12/12) |
| 2 | 80% (4/5) | 100% (5/5) |
| 3-4 | 92% (12/13) | 100% (13/13) |

### charts: top gap pct

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0-5 | 100% (1/1) | 100% (1/1) |
| 5-15 | 100% (9/9) | 100% (9/9) |
| 15-100 | 94% (15/16) | 100% (16/16) |

### charts: value labels

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 84% (31/37) | 100% (37/37) |
| True | 80% (8/10) | 100% (10/10) |

### diagrams: edges

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 1-8 | 75% (15/20) | 100% (20/20) |
| 9-20 | 75% (12/16) | 100% (16/16) |
| 21-66 | 67% (2/3) | 100% (3/3) |

### diagrams: layout

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| circle | 53% (8/15) | 100% (15/15) |
| random | 88% (21/24) | 100% (24/24) |

### diagrams: nodes

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 4-6 | 73% (11/15) | 100% (15/15) |
| 7-9 | 79% (11/14) | 100% (14/14) |
| 10-12 | 70% (7/10) | 100% (10/10) |

### diagrams: objects

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 4-10 | 100% (10/10) | 100% (10/10) |
| 11-20 | 65% (17/26) | 100% (26/26) |
| 21-30 | 40% (10/25) | 100% (25/25) |

### diagrams: overlap

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 68% (25/37) | 100% (37/37) |
| True | 50% (12/24) | 100% (24/24) |

### diagrams: similar colours

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 67% (32/48) | 100% (48/48) |
| True | 38% (5/13) | 100% (13/13) |

### documents: blur

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0 | 79% (44/56) | 96% (54/56) |
| 0.6 | 82% (14/17) | 94% (16/17) |
| 1.2 | 52% (14/27) | 100% (27/27) |

### documents: date format

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| iso | 74% (23/31) | 100% (31/31) |
| long | 73% (22/30) | 93% (28/30) |
| us_text | 69% (27/39) | 97% (38/39) |

### documents: faded

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 77% (60/78) | 97% (76/78) |
| True | 55% (12/22) | 95% (21/22) |

### documents: font size

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 14 | 70% (19/27) | 100% (27/27) |
| 16-18 | 67% (32/48) | 98% (47/48) |
| 22 | 84% (21/25) | 92% (23/25) |

### documents: line items

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 2-4 | 67% (18/27) | 100% (27/27) |
| 5-8 | 89% (31/35) | 100% (35/35) |
| 9-12 | 61% (23/38) | 92% (35/38) |

### documents: noise

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0 | 80% (44/55) | 98% (54/55) |
| 0.02 | 73% (16/22) | 91% (20/22) |
| 0.05 | 52% (12/23) | 100% (23/23) |

### documents: rotation deg

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0 | 86% (37/43) | 98% (42/43) |
| 1.5 | 59% (13/22) | 100% (22/22) |
| 3 | 76% (13/17) | 94% (16/17) |
| 5 | 50% (9/18) | 94% (17/18) |

## Examples of wrong answers

| Task | Model | Question | Expected | Reply |
|---|---|---|---|---|
| documents-0014 | claude-sonnet-5-5 | How many line items does this invoice list? | 11 | 10 |
| documents-0044 | claude-sonnet-5-5 | Which line item has the highest line total? | Cleaning wipes | Label printer roll |
| charts-0010 | claude-haiku-4-5 | In which month is the line at its highest? | Apr | May |
| charts-0038 | claude-haiku-4-5 | In the chart "Sales by region", what is the value for West minus the value for Canyon? | 1184 | 200 |
| charts-0069 | claude-haiku-4-5 | In the chart "Output by plant", what is the value for Coastal? | 77 | 80 |
| charts-0074 | claude-haiku-4-5 | How many bars are in the chart "Visitors by site"? | 11 | 12 |
| charts-0099 | claude-haiku-4-5 | Which category has the largest share of the pie? | Canyon | Harbor |
| diagrams-0001 | claude-haiku-4-5 | How many lines connect directly to node G? | 3 | 4 |
| diagrams-0003 | claude-haiku-4-5 | How many shapes are in the picture in total? | 13 | 14 |
| diagrams-0013 | claude-haiku-4-5 | How many red triangles are in the picture? | 2 | 3 |
| diagrams-0005 | claude-haiku-4-5 | Is node G directly connected to node F by a line? | yes | no |
| diagrams-0026 | claude-haiku-4-5 | What colour is the shape furthest to the left? | blue | red |
| documents-0004 | claude-haiku-4-5 | What is the invoice number? | INV-69568 | INV-66568 |
| documents-0003 | claude-haiku-4-5 | What quantity of "Label printer roll" is invoiced? | 6 | 17 |
| documents-0006 | claude-haiku-4-5 | How many line items does this invoice list? | 2 | 3 |
| documents-0015 | claude-haiku-4-5 | What is the subtotal on this invoice, before tax? | 13693.98 | 13,053.68 |
| documents-0022 | claude-haiku-4-5 | Which line item has the highest line total? | Ballpoint pens (box) | Toner cartridge |
| documents-0074 | claude-haiku-4-5 | What is the total amount due on this invoice? | 3345.84 | 540.84 |
| documents-0098 | claude-haiku-4-5 | What is the invoice date? | 2025-01-03 | 2022-01-04 |
