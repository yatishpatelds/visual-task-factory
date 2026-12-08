"""The image families. Each module offers `make(seed) -> Task` and
`derive(source, spec)`, which works the answer out from the data alone."""

from vtf.families import charts, diagrams, documents, tables

FAMILIES = {m.FAMILY: m for m in (charts, documents, diagrams, tables)}
# The first generator version that draws each family.
FAMILY_SINCE = {"charts": 1, "documents": 1, "diagrams": 1, "tables": 4}
