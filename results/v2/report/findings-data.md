# Findings

300 tasks, 2 models, 600 graded replies (0 request errors, counted as wrong).

Every answer was graded by code against the value the image was drawn from.

## Accuracy by model and family

| Model | All | charts | diagrams | documents |
|---|---|---|---|---|
| claude-haiku-4-5 | 37% (111/300) | 57% (57/100) | 30% (30/100) | 24% (24/100) |
| claude-sonnet-5-5 | 97% (292/300) | 100% (100/100) | 98% (98/100) | 94% (94/100) |

## Accuracy by question type

| Question type | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| bar-count | 27% (3/11) | 100% (11/11) |
| bar-diff | 21% (3/14) | 100% (14/14) |
| bar-max | 50% (3/6) | 100% (6/6) |
| bar-min | 40% (4/10) | 100% (10/10) |
| bar-value | 64% (9/14) | 100% (14/14) |
| graph-degree | 15% (3/20) | 90% (18/20) |
| graph-linked | 57% (12/21) | 100% (21/21) |
| invoice-date | 50% (5/10) | 90% (9/10) |
| invoice-lines | 10% (2/20) | 95% (19/20) |
| invoice-number | 20% (2/10) | 80% (8/10) |
| invoice-priciest | 13% (2/15) | 100% (15/15) |
| invoice-qty | 17% (2/12) | 92% (11/12) |
| invoice-subtotal | 39% (7/18) | 100% (18/18) |
| invoice-total | 27% (4/15) | 93% (14/15) |
| line-peak | 88% (7/8) | 100% (8/8) |
| line-value | 77% (10/13) | 100% (13/13) |
| pie-max | 50% (5/10) | 100% (10/10) |
| pie-share | 93% (13/14) | 100% (14/14) |
| shapes-count_all | 0% (0/31) | 100% (31/31) |
| shapes-count_kind | 48% (10/21) | 100% (21/21) |
| shapes-leftmost | 71% (5/7) | 100% (7/7) |

## How difficulty changes accuracy

Each row is one setting of one difficulty dial; the counts show how many tasks had it.

### charts: categories

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 7-10 | 55% (11/20) | 100% (20/20) |
| 11-14 | 67% (18/27) | 100% (27/27) |
| 15 | 25% (1/4) | 100% (4/4) |
| 16 | 33% (2/6) | 100% (6/6) |
| 17 | 40% (2/5) | 100% (5/5) |
| 18 | 60% (3/5) | 100% (5/5) |
| 19 | 40% (2/5) | 100% (5/5) |
| 20 | 14% (1/7) | 100% (7/7) |

### charts: gridlines

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 51% (25/49) | 100% (49/49) |
| True | 52% (14/27) | 100% (27/27) |

### charts: horizontal

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 37% (14/38) | 100% (38/38) |
| True | 47% (8/17) | 100% (17/17) |

### charts: label rotation

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0 | 47% (14/30) | 100% (30/30) |
| 45 | 38% (3/8) | 100% (8/8) |
| 90 | 29% (5/17) | 100% (17/17) |

### charts: log scale

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 53% (9/17) | 100% (17/17) |
| True | 34% (13/38) | 100% (38/38) |

### charts: markers

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 76% (13/17) | 100% (17/17) |
| True | 100% (4/4) | 100% (4/4) |

### charts: percent labels

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 67% (10/15) | 100% (15/15) |
| True | 89% (8/9) | 100% (9/9) |

### charts: series

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 3-4 | 92% (12/13) | 100% (13/13) |
| 5 | 67% (4/6) | 100% (6/6) |
| 6 | 50% (1/2) | 100% (2/2) |

### charts: top gap pct

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0-5 | 44% (7/16) | 100% (16/16) |
| 5-15 | 50% (5/10) | 100% (10/10) |

### charts: value labels

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 40% (20/50) | 100% (50/50) |
| True | 40% (2/5) | 100% (5/5) |

### diagrams: edges

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 9-20 | 17% (1/6) | 100% (6/6) |
| 21-66 | 41% (14/34) | 94% (32/34) |
| 67 | 0% (0/1) | 100% (1/1) |

### diagrams: least visible pct

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 52.7 | 0% (0/1) | 100% (1/1) |
| 53.7 | 100% (1/1) | 100% (1/1) |
| 53.8 | 100% (1/1) | 100% (1/1) |
| 54.9 | 0% (0/1) | 100% (1/1) |
| 57.1 | 100% (1/1) | 100% (1/1) |
| 60.4 | 100% (1/1) | 100% (1/1) |
| 68.3 | 0% (0/1) | 100% (1/1) |
| 69.1 | 100% (1/1) | 100% (1/1) |
| 71.8 | 0% (0/2) | 100% (2/2) |
| 76.0 | 0% (0/2) | 100% (2/2) |
| 78.4 | 0% (0/1) | 100% (1/1) |
| 80.4 | 0% (0/1) | 100% (1/1) |
| 81.1 | 0% (0/1) | 100% (1/1) |
| 83.7 | 0% (0/1) | 100% (1/1) |
| 85.0 | 50% (1/2) | 100% (2/2) |
| 87.5 | 0% (0/1) | 100% (1/1) |
| 90.4 | 100% (1/1) | 100% (1/1) |
| 93.9 | 0% (0/1) | 100% (1/1) |
| 94.6 | 0% (0/1) | 100% (1/1) |
| 97.6 | 100% (1/1) | 100% (1/1) |
| 99.8 | 0% (0/1) | 100% (1/1) |
| 100.0 | 0% (0/1) | 100% (1/1) |

### diagrams: nodes

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 7-9 | 0% (0/2) | 100% (2/2) |
| 10-12 | 31% (5/16) | 100% (16/16) |
| 13 | 50% (2/4) | 100% (4/4) |
| 14 | 33% (2/6) | 100% (6/6) |
| 15 | 43% (3/7) | 86% (6/7) |
| 16 | 50% (3/6) | 83% (5/6) |

### diagrams: objects

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 21-30 | 27% (4/15) | 100% (15/15) |
| 31 | 20% (1/5) | 100% (5/5) |
| 32 | 50% (2/4) | 100% (4/4) |
| 33 | 40% (2/5) | 100% (5/5) |
| 34 | 0% (0/3) | 100% (3/3) |
| 36 | 33% (1/3) | 100% (3/3) |
| 37 | 0% (0/2) | 100% (2/2) |
| 38 | 100% (1/1) | 100% (1/1) |
| 39 | 0% (0/3) | 100% (3/3) |
| 40 | 33% (1/3) | 100% (3/3) |
| 41 | 100% (1/1) | 100% (1/1) |
| 43 | 0% (0/1) | 100% (1/1) |
| 44 | 0% (0/2) | 100% (2/2) |
| 45 | 50% (1/2) | 100% (2/2) |
| 46 | 33% (1/3) | 100% (3/3) |
| 47 | 0% (0/2) | 100% (2/2) |
| 49 | 0% (0/2) | 100% (2/2) |
| 50 | 0% (0/2) | 100% (2/2) |

### diagrams: overlap

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 21% (7/34) | 100% (34/34) |
| True | 32% (8/25) | 100% (25/25) |

### diagrams: similar colours

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 17% (4/23) | 100% (23/23) |
| True | 31% (11/36) | 100% (36/36) |

### documents: blur

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0 | 24% (10/41) | 98% (40/41) |
| 0.8 | 29% (9/31) | 87% (27/31) |
| 1.2 | 16% (3/19) | 95% (18/19) |
| 1.5 | 22% (2/9) | 100% (9/9) |

### documents: date format

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| iso | 15% (6/41) | 90% (37/41) |
| long | 30% (10/33) | 94% (31/33) |
| us_text | 31% (8/26) | 100% (26/26) |

### documents: faded

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| False | 26% (15/58) | 95% (55/58) |
| True | 21% (9/42) | 93% (39/42) |

### documents: font size

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 12 | 22% (7/32) | 91% (29/32) |
| 14 | 18% (6/34) | 94% (32/34) |
| 16-18 | 32% (11/34) | 97% (33/34) |

### documents: line items

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 9-12 | 40% (4/10) | 100% (10/10) |
| 13 | 29% (4/14) | 86% (12/14) |
| 14 | 33% (3/9) | 100% (9/9) |
| 15 | 25% (2/8) | 100% (8/8) |
| 16 | 17% (2/12) | 100% (12/12) |
| 17 | 0% (0/8) | 100% (8/8) |
| 18 | 19% (3/16) | 100% (16/16) |
| 19 | 21% (3/14) | 79% (11/14) |
| 20 | 33% (3/9) | 89% (8/9) |

### documents: noise

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0 | 56% (14/25) | 100% (25/25) |
| 0.03 | 22% (4/18) | 94% (17/18) |
| 0.05 | 6% (2/32) | 91% (29/32) |
| 0.07 | 16% (4/25) | 92% (23/25) |

### documents: rotation deg

| Setting | claude-haiku-4-5 | claude-sonnet-5-5 |
|---|---|---|
| 0 | 33% (9/27) | 96% (26/27) |
| 3 | 15% (4/27) | 96% (26/27) |
| 5 | 36% (8/22) | 100% (22/22) |
| 8 | 12% (3/24) | 83% (20/24) |

## Examples of wrong answers

| Task | Model | Question | Expected | Reply |
|---|---|---|---|---|
| diagrams-0072 | claude-sonnet-5-5 | How many lines connect directly to node D? | 7 | 6 |
| documents-0004 | claude-sonnet-5-5 | What is the total amount due on this invoice? | 30326.57 | 30328.57 |
| documents-0019 | claude-sonnet-5-5 | What is the invoice number? | INV-42630 | INV-42830 |
| documents-0069 | claude-sonnet-5-5 | What is the invoice date? | 2025-06-07 | 2025-06-03 |
| documents-0096 | claude-sonnet-5-5 | How many line items does this invoice list? | 13 | Counting the descriptions: Bin liners (roll), Cable ties (bag), Printer paper (r |
| charts-0000 | claude-haiku-4-5 | In the chart "Sales by region", which category has the lowest value? | Coastal | North |
| charts-0001 | claude-haiku-4-5 | In the chart "Sales by region", what is the value for Highland? | 18 | 30 |
| charts-0002 | claude-haiku-4-5 | In the chart "Sales by region", what is the value for Highland minus the value for Island? | 29 | 1 |
| charts-0003 | claude-haiku-4-5 | How many bars are in the chart "Visitors by site"? | 14 | 15 |
| charts-0008 | claude-haiku-4-5 | Which category has the largest share of the pie? | North | Harbor |
| charts-0012 | claude-haiku-4-5 | In the chart "Sales by region", which category has the highest value? | Lakes | Meadow |
| charts-0017 | claude-haiku-4-5 | What is the value of the line for series Bravo in Jun? | 78 | 65 |
| charts-0047 | claude-haiku-4-5 | In which month is the line for series Alpha at its highest? | Apr | Jul |
| charts-0057 | claude-haiku-4-5 | What percentage of the total is Plains? | 16.6 | 20 |
| diagrams-0000 | claude-haiku-4-5 | How many teal squares are in the picture? | 1 | 2 |
| diagrams-0001 | claude-haiku-4-5 | How many lines connect directly to node A? | 8 | 6 |
| diagrams-0004 | claude-haiku-4-5 | Is node C directly connected to node H by a line? | yes | no |
| diagrams-0003 | claude-haiku-4-5 | How many shapes are in the picture in total? | 33 | 40 |
| diagrams-0029 | claude-haiku-4-5 | What colour is the shape furthest to the left? | purple | green |
| documents-0000 | claude-haiku-4-5 | What is the invoice date? | 2025-10-24 | 2024-10-29 |
| documents-0001 | claude-haiku-4-5 | What quantity of "Wireless keyboard" is invoiced? | 15 | 4 |
| documents-0003 | claude-haiku-4-5 | What is the subtotal on this invoice, before tax? | 23352.2 | 4450.80 |
| documents-0004 | claude-haiku-4-5 | What is the total amount due on this invoice? | 30326.57 | 28,282.57 |
| documents-0006 | claude-haiku-4-5 | How many line items does this invoice list? | 17 | 16 |
| documents-0016 | claude-haiku-4-5 | Which line item has the highest line total? | Packing tape | Desk lamp |
| documents-0019 | claude-haiku-4-5 | What is the invoice number? | INV-42630 | INV-523847-14 |
| documents-0070 | claude-sonnet-5-5 | What quantity of "Mouse pad" is invoiced? | 11 |  |
