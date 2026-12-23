"""Tests for the Proselint checker.

Added in Dec 2026 when proselint 0.16 removed `proselint.tools.lint` and the
checker crashed in every analysis without any test noticing. These tests run
the real proselint, so an API change upstream fails here instead of in
production.
"""

from checkmytex.finding import Proselint
from checkmytex.latex_document.parser import LatexParser
from flachtex import FileFinder


def _document(body: str):
    """Parse a one-file LaTeX document whose body is `body`."""
    source = (
        "\\documentclass{article}\n\\begin{document}\n" + body + "\n\\end{document}\n"
    )
    return LatexParser(FileFinder(".", {"main.tex": source})).parse("main.tex")


def _check(body: str):
    document = _document(body)
    return document, list(Proselint().check(document))


def test_reports_uncomparable_with_exact_span():
    """'very unique' is a classic proselint finding; its origin must cover
    exactly that phrase in the detexed text (proselint pads the text it lints,
    so an off-by-one here would shift every problem)."""
    document, problems = _check("This is a very unique idea.")

    uncomparables = [p for p in problems if p.rule.startswith("uncomparables")]
    assert len(uncomparables) == 1
    problem = uncomparables[0]
    assert problem.tool == "Proselint"
    begin, end = problem.origin.get_text_span()
    assert document.get_text()[begin:end] == "very unique"
    assert problem.origin.get_file_line() == 2  # 0-based: the body line


def test_message_includes_replacement_when_available():
    """Proselint suggests a replacement for some rules; the user should see it."""
    _, problems = _check("The analyzation of the data took a week.")

    nonwords = [p for p in problems if p.rule.startswith("nonwords")]
    assert len(nonwords) == 1
    assert "Suggestion: analysis" in nonwords[0].message


def test_clean_text_has_no_problems():
    _, problems = _check("The algorithm runs in linear time.")
    assert problems == []


def test_empty_document_does_not_crash():
    """proselint tries to read a file when given empty content; we must not."""
    _, problems = _check("")
    assert problems == []


def test_repeated_runs_do_not_duplicate_problems():
    """proselint's check registry is a process-wide singleton. Registering the
    checks on every run would report each problem once per previous run."""
    document = _document("This is a very unique idea.")
    first = list(Proselint().check(document))
    second = list(Proselint().check(document))
    assert len(first) == len(second) > 0


def test_spacing_after_period_is_ignored():
    """LaTeX normalizes whitespace, so spacing after a period is irrelevant."""
    _, problems = _check("First sentence.   Second sentence. Third one.  Fourth.")
    assert not [p for p in problems if "spacing" in p.rule]
