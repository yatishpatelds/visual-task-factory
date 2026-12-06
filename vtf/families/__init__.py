"""The image families. Each module offers `make(seed) -> Task` and
`derive(source, spec)`, which works the answer out from the data alone."""

from vtf.families import charts, diagrams, documents

FAMILIES = {m.FAMILY: m for m in (charts, documents, diagrams)}
