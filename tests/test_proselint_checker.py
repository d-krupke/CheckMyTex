"""Tests for the Proselint checker.

Added in Dec 2026 when proselint 0.16 removed `proselint.tools.lint` and the
checker crashed in every analysis without any test noticing. These tests run
the real proselint, so an API change upstream fails here instead of in
production.
"""

import contextlib
import sys
import threading

import pytest
from checkmytex.finding import Proselint
from checkmytex.latex_document.parser import LatexParser
from flachtex import FileFinder
from proselint.checks import __register__ as proselint_checks
from proselint.registry import CheckRegistry
from proselint.registry.checks import Check


def _document(body: str):
    """Parse a one-file LaTeX document whose body is `body`."""
    source = (
        "\\documentclass{article}\n\\begin{document}\n" + body + "\n\\end{document}\n"
    )
    return LatexParser(FileFinder(".", {"main.tex": source})).parse("main.tex")


def _check(body: str, checker: Proselint | None = None):
    document = _document(body)
    return document, list((checker or Proselint()).check(document))


@contextlib.contextmanager
def _isolated_registry(*preloaded: Check):
    """Run with proselint's process-wide registry holding only `preloaded`,
    and restore its previous contents afterwards."""
    checks = CheckRegistry().checks
    saved = list(checks)
    checks[:] = preloaded
    try:
        yield checks
    finally:
        checks[:] = saved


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
    """Plain technical prose must not produce false positives."""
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


def test_checks_can_be_disabled_by_prefix():
    """A prefix override turns off every check below it, even though
    proselint's defaults name the same prefix (they must not win)."""
    _, problems = _check(
        "This is a very unique idea.", Proselint(checks={"uncomparables": False})
    )
    assert not [p for p in problems if p.rule.startswith("uncomparables")]


SPACED_TEXT = "The algorithm runs in linear time.   It is fast."


def test_checks_can_be_enabled_by_override():
    """Checks proselint disables by default (here: `restricted`) can be
    switched on, and doing so keeps the LaTeX overrides (no spacing checks)."""
    checker = Proselint(checks={"restricted.elementary": True})
    _, problems = _check(SPACED_TEXT, checker)
    assert [p for p in problems if p.rule == "restricted.elementary"]
    assert not [p for p in problems if "spacing" in p.rule]


def test_user_override_beats_latex_override():
    """Control for the test above: the spaced text does trigger a spacing
    check once the user explicitly re-enables it."""
    checker = Proselint(checks={"typography.symbols.sentence_spacing": True})
    _, problems = _check(SPACED_TEXT, checker)
    assert [p for p in problems if p.rule == "typography.symbols.sentence_spacing"]


@pytest.mark.parametrize("key", ["uncomparables.misc", "uncomparable", "typo"])
def test_unknown_check_names_are_rejected(key):
    """Check names from before proselint 0.16, typos, and partial path
    segments would otherwise be ignored silently."""
    with pytest.raises(ValueError, match=key):
        Proselint(checks={key: False})


def test_log_can_still_be_passed_positionally():
    """`Proselint(log)` worked before `checks` existed and must keep working."""
    messages: list[str] = []
    _check("This is a very unique idea.", Proselint(messages.append))
    assert "Running proselint..." in messages


def test_registers_checks_into_a_registry_that_holds_other_checks():
    """Another library may have put its own check into proselint's shared
    registry; ours must still be added, exactly once."""
    foreign = Check(check_type=lambda _text, _check: iter(()), path="foreign.check")
    with _isolated_registry(foreign) as checks:
        _, problems = _check("This is a very unique idea.")
        assert [p for p in problems if p.rule.startswith("uncomparables")]
        assert len(checks) == len(proselint_checks) + 1


def _run_in_threads(target, n_threads: int) -> None:
    """Start `target(i)` in `n_threads` threads at once; re-raise the first
    exception (exceptions in threads do not reach pytest on their own)."""
    barrier = threading.Barrier(n_threads)
    errors: list[BaseException] = []

    def run(i: int):
        try:
            barrier.wait()
            target(i)
        except BaseException as error:
            errors.append(error)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n_threads)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors:
        raise errors[0]


def test_concurrent_first_runs_register_checks_once():
    """The web app runs analyses in worker threads. Several first runs at once
    must not register proselint's checks more than once (which would report
    every problem repeatedly for the rest of the process)."""
    document = _document("This is a very unique idea.")
    n_threads = 8
    counts: list[int] = []

    with _isolated_registry() as checks:
        _run_in_threads(
            lambda _: counts.append(len(list(Proselint().check(document)))), n_threads
        )
        assert len(checks) == len(proselint_checks)
    assert len(counts) == n_threads
    assert counts[0] > 0
    assert len(set(counts)) == 1


def test_parallel_runs_with_different_settings_do_not_mix():
    """proselint keeps the active check settings on its shared registry while
    linting. Parallel runs with different settings must each get their own."""
    document = _document("This is a very unique idea.")
    default, without = Proselint(), Proselint(checks={"uncomparables": False})

    def run(i: int):
        checker = default if i % 2 else without
        for _ in range(20):
            rules = {p.rule for p in checker.check(document)}
            assert ("uncomparables" in rules) == (checker is default)

    # Switch threads very often so the window between proselint setting and
    # reading its shared settings is actually hit.
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        _run_in_threads(run, 8)
    finally:
        sys.setswitchinterval(interval)
