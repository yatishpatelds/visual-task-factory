"""Read a model's reply and grade it against the known answer, by code only.

Parsing is deliberately forgiving about form (a trailing full stop, a currency
sign, thousands separators, "The answer is 42") and strict about substance:
a reply is correct only if the value it states matches. A reply that states
no value of the right type is graded wrong, never skipped.
"""

from __future__ import annotations

import re
from datetime import date

from vtf.task import Task

# Bumped whenever a rule changes a verdict; every graded reply records it.
#   1: the submitted results (results/v1)
#   2: a text answer may carry the label printed before it ("No. INV-87344")
GRADER_VERSION = 2

_NUMBER = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?|[-+]?\.\d+")
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def _numbers(reply: str) -> list[float]:
    out = []
    for m in _NUMBER.findall(reply):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            continue
    return out


_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
# The exponent must be marked as one, by "^", "**" or superscript digits:
# "5 x 100" is a product, not 5 × 10⁰.
_SCIENTIFIC = re.compile(
    r"([-+]?\d+(?:\.\d+)?)\s*(?:[x×*]|\\times)\s*10\s*"
    r"(?:(?:\^|\*\*)\s*\{?\s*([-+]?\d+)\s*\}?|([⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))")


def parse_number(reply: str) -> float | None:
    """The last number in the reply: models that explain put the answer last.
    "8 × 10²", "8x10^2" and "8e2" are read as 800."""
    sci = list(_SCIENTIFIC.finditer(reply))
    if sci:
        m = sci[-1]
        return float(m.group(1)) * 10 ** int(m.group(2) or m.group(3).translate(_SUPERSCRIPT))
    text = reply.translate(_SUPERSCRIPT)
    e = re.findall(r"[-+]?\d+(?:\.\d+)?[eE][-+]?\d+", text)
    if e:
        return float(e[-1])
    nums = _numbers(text)
    return nums[-1] if nums else None


def parse_date(reply: str) -> str | None:
    text = reply.strip().lower()
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.search(r"(\d{1,2})\s+([a-z]{3})[a-z]*\.?,?\s+(\d{4})", text) or None
        if m:
            d, mo, y = int(m.group(1)), _MONTHS.get(m.group(2)), int(m.group(3))
        else:
            m = re.search(r"([a-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", text)
            if not m:
                return None
            mo, d, y = _MONTHS.get(m.group(1)), int(m.group(2)), int(m.group(3))
        if mo is None:
            return None
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def _norm(text: str) -> str:
    return re.sub(r"[\s\"'`*.:;]+", "", text).lower()


# A label a model may copy from the page or add itself before a text answer.
_TEXT_LABEL = re.compile(
    r"^\s*(?:the\s+)?(?:(?:answer|invoice\s+(?:number|no)|number|no)\b|#)\s*(?:is\b)?\s*[.:#-]*\s*", re.IGNORECASE)


def parse_text(reply: str) -> str:
    """The final line, without a leading label such as "No." or "Invoice number:"."""
    line = final_line(reply)
    while (stripped := _TEXT_LABEL.sub("", line, count=1)) != line and stripped:
        line = stripped
    return line


def parse_label(reply: str, options: list[str]) -> str | None:
    """The one option the reply names. Naming two or more options is no answer."""
    clean = _norm(reply)
    exact = [o for o in options if _norm(o) == clean]
    if exact:
        return exact[0]
    def words(text: str) -> set[str]:
        return set(re.findall(r"[a-z0-9]+", text.lower()))

    said = words(reply)
    named = [o for o in options if words(o) <= said]
    # "South East" also names "East": keep only options not inside another named one.
    named = [o for o in named if not any(o != p and words(o) < words(p) for p in named)]
    return named[0] if len(named) == 1 else None


def final_line(reply: str) -> str:
    """The reply's last non-empty line. Models that reason first put the answer
    last, so it is read first: a reply that names several options while
    reasoning is judged by the answer it ends with, the same for every model."""
    lines = [ln.strip() for ln in reply.strip().splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def grade(task: Task, reply: str) -> tuple[bool, str | float | None]:
    """(correct, the value read from the reply). The final line is read first;
    the whole reply only if the final line holds no answer of the right kind."""
    t, last = task.answer_type, final_line(reply)
    if t in ("integer", "number"):
        value = parse_number(last)
        if value is None:
            value = parse_number(reply)
        if value is None:
            return False, None
        tol = 0.0 if t == "integer" else task.tolerance
        return abs(value - float(task.answer)) <= tol + 1e-9, value
    if t == "date":
        value = parse_date(last) or parse_date(reply)
        return value == task.answer, value
    if t == "label":
        value = parse_label(last, task.options) or parse_label(reply, task.options)
        return value == task.answer, value
    if t == "text":
        # The whole final line counts as given, or without a leading label.
        want = _norm(str(task.answer))
        for value in (last, parse_text(reply)):
            if _norm(value) == want:
                return True, value
        return False, parse_text(reply)
    raise ValueError(f"unknown answer type {t}")
