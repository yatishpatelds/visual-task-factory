"""Grading is by code: forgiving about form, strict about the value."""

import pytest

from vtf.grading import grade, parse_date, parse_label
from vtf.task import Task


def task(answer, answer_type, options=(), tolerance=0.0):
    return Task(task_id="t-0000", family="charts", kind="k", question="q", answer=answer,
                answer_type=answer_type, seed=1, factors={}, source={}, spec={},
                options=list(options), tolerance=tolerance)


@pytest.mark.parametrize("reply,ok", [
    ("42", True), ("42.", True), ("The answer is 42", True), ("about 43", True), ("45", False),
    ("", False), ("forty-two", False),
])
def test_numbers_within_tolerance(reply, ok):
    assert grade(task(42, "number", tolerance=1.0), reply)[0] is ok


@pytest.mark.parametrize("reply,ok", [("1,234.50", True), ("$1,234.50", True), ("1234.5", True), ("1234.51", False)])
def test_money(reply, ok):
    assert grade(task(1234.5, "number", tolerance=0.005), reply)[0] is ok


def test_integers_are_exact():
    assert grade(task(7, "integer"), "7")[0]
    assert not grade(task(7, "integer"), "8")[0]


@pytest.mark.parametrize("reply", ["2025-03-04", "4 March 2025", "Mar 4, 2025", "March 4 2025"])
def test_dates_in_any_clear_form(reply):
    assert parse_date(reply) == "2025-03-04"


def test_labels_one_option_only():
    opts = ["East", "South East", "West"]
    assert parse_label("East", opts) == "East"
    assert parse_label("South East", opts) == "South East"  # also contains "East"
    assert parse_label("**West**.", opts) == "West"
    assert parse_label("East or West", opts) is None  # two answers is no answer
    assert parse_label("North", opts) is None


def test_text_ignores_spacing_and_case():
    assert grade(task("INV-35554", "text"), " inv-35554 ")[0]
    assert not grade(task("INV-35554", "text"), "INV-35545")[0]


def test_yes_no():
    assert grade(task("no", "label", ["yes", "no"]), "No.")[0]
    assert not grade(task("no", "label", ["yes", "no"]), "Yes")[0]


@pytest.mark.parametrize("reply", ["8 × 10²", "8x10^2", "8 * 10^2", "8e2", "8 \\times 10^{2}"])
def test_scientific_notation(reply):
    assert grade(task(853, "number", tolerance=68.0), reply)[0]


def test_reasoned_label_reply_is_judged_by_its_final_line():
    t = task("red", "label", ["blue", "red", "teal"])
    reply = "The red square has the leftmost edge. The teal triangle starts further right.\n\nred"
    assert grade(t, reply) == (True, "red")
    assert grade(t, "Red and teal are close.\nteal")[0] is False


def test_reasoned_number_and_text_replies():
    assert grade(task(2130.24, "number", tolerance=0.005), "Rows: 1,588.20; 2,130.24.\n2,130.24")[0]
    assert grade(task("INV-35554", "text"), "It is printed top right.\nINV-35554")[0]


@pytest.mark.parametrize("reply,value", [("5 x 100", 100), ("3 * 105 = 315", 315), ("2 x 10 = 20", 20)])
def test_a_product_is_not_scientific_notation(reply, value):
    assert grade(task(value, "integer"), reply) == (True, float(value))


@pytest.mark.parametrize("reply,value", [("1.5 × 10⁻²", 0.015), ("8 * 10**2", 800), ("8 x 10^-1", 0.8)])
def test_scientific_notation_values(reply, value):
    assert grade(task(value, "number", tolerance=1e-6), reply)[0]


@pytest.mark.parametrize("answer,reply,ok", [
    ("INV-87344", "INV-87344", True),
    ("INV-87344", "No.INV-87344", True),  # documents-0093: the label printed on the invoice, copied with it
    ("INV-87344", "Invoice number: INV-87344", True),
    ("INV-87344", "The answer is INV-87344", True),
    ("INV-87344", "Looking at the header...\nNo. INV-87344", True),
    ("INV-87344", "No.INV-87345", False),
    ("INV-87344", "INV-87344 or INV-87345", False),
    ("INV-87344", "Number", False),
    ("Notebook", "Notebook", True),  # a word that starts like a label is not cut
    ("Number 9", "Number 9", True),  # an answer that starts with a label word still matches whole
])
def test_text_answers_may_carry_a_label(answer, reply, ok):
    assert grade(task(answer, "text"), reply)[0] is ok
