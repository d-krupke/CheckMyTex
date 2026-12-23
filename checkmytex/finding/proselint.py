"""Proselint checker: writing-style advice on the detexed text.

Requires proselint >= 0.16, which replaced `proselint.tools.lint` with
`LintFile(...).lint(config)` and renamed most checks (so whitelist entries
written for older versions no longer match).

Which checks run: proselint's defaults, adjusted by `LATEX_CHECK_OVERRIDES`,
adjusted by the `checks` argument of `Proselint`. Keys are check paths or
prefixes (see `proselint.checks`); a prefix such as "typography" covers every
check below it, and a more specific key beats a less specific one.
"""

import threading
import typing

from proselint.checks import __register__ as _proselint_checks
from proselint.config import DEFAULT, Config
from proselint.registry import CheckRegistry
from proselint.tools import LintFile

from checkmytex.latex_document import LatexDocument

from .abstract_checker import Checker
from .problem import Problem

# Checks that make no sense on text that comes out of LaTeX.
LATEX_CHECK_OVERRIDES: dict[str, bool] = {
    # LaTeX normalizes whitespace, so spacing after a period never shows.
    "typography.punctuation.spacing": False,
    "typography.symbols.sentence_spacing": False,
}

# proselint caps results before sorting them, so a cap that is ever reached
# drops findings by check order, not by position. Keep it out of reach.
_MAX_ERRORS = 1_000_000

# LintFile pads the text with one newline on each side before linting, so
# every reported span is shifted by this much.
_PADDING = 1

_registration_lock = threading.Lock()


def build_config(overrides: dict[str, bool] | None = None) -> Config:
    """Merge proselint's defaults, the LaTeX overrides and `overrides`.

    Later sources win for equal keys; proselint then needs the keys ordered
    from most to least specific, as it takes the first matching prefix.
    """
    checks = DEFAULT["checks"] | LATEX_CHECK_OVERRIDES | (overrides or {})
    by_specificity = sorted(checks.items(), key=lambda kv: -kv[0].count("."))
    return Config(max_errors=_MAX_ERRORS, checks=dict(by_specificity))


def _ensure_checks_registered() -> None:
    """Add proselint's checks to its process-wide registry exactly once.

    proselint's own CLI does this itself; as a library we must. The registry
    may already hold checks from elsewhere, so add only what is missing, and
    lock, because the web app runs analyses in parallel threads.
    """
    with _registration_lock:
        registry = CheckRegistry()
        present = {id(check) for check in registry.checks}
        missing = tuple(c for c in _proselint_checks if id(c) not in present)
        if missing:
            registry.register_many(missing)


class Proselint(Checker):
    def __init__(
        self, checks: dict[str, bool] | None = None, log: typing.Callable = print
    ):
        """`checks` enables (True) or disables (False) checks by path or prefix,
        on top of proselint's defaults and `LATEX_CHECK_OVERRIDES`."""
        super().__init__(log)
        self._config = build_config(checks)

    def check(self, document: LatexDocument) -> typing.Iterable[Problem]:
        self.log("Running proselint...")
        text = document.get_text()
        if not text.strip():
            # proselint treats empty content as "read the file instead".
            return
        _ensure_checks_registered()
        results = LintFile("<checkmytex>", text).lint(self._config)
        self.log(f"Proselint found {len(results)} problems.")
        for result in results:
            check = result.check_result
            begin, end = (max(0, min(len(text), pos - _PADDING)) for pos in check.span)
            origin = document.get_simplified_origin_of_text(begin, end)
            context = document.get_source_context(origin)
            message = check.message
            if check.replacements:
                message += f" Suggestion: {check.replacements}"
            yield Problem(
                origin,
                message,
                context=context,
                long_id=f"{check.check_path}: {context}",
                rule=check.check_path,
                tool="Proselint",
            )

    def is_available(self) -> bool:
        return True
