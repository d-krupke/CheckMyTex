"""Proselint checker: writing-style advice on the detexed text.

Requires proselint >= 0.16, which replaced `proselint.tools.lint` with
`LintFile(...).lint(config)` and renamed most checks. To enable or disable a
check, add its path to `_DISABLED_CHECKS` (the full list of paths is in
`proselint.checks`; a prefix such as "typography" covers all checks below it).
"""

import typing

from proselint.checks import __register__ as _proselint_checks
from proselint.config import DEFAULT, Config
from proselint.registry import CheckRegistry
from proselint.tools import LintFile

from checkmytex.latex_document import LatexDocument

from .abstract_checker import Checker
from .problem import Problem

# Checks that make no sense on text that comes out of LaTeX.
_DISABLED_CHECKS = {
    # LaTeX normalizes whitespace, so spacing after a period never shows.
    "typography.punctuation.spacing": False,
    "typography.symbols.sentence_spacing": False,
}

# proselint expects the most specific keys first; its defaults are top-level.
_CONFIG = Config(
    max_errors=5000,
    checks=_DISABLED_CHECKS | DEFAULT["checks"],
)

# LintFile pads the text with one newline on each side before linting, so
# every reported span is shifted by this much.
_PADDING = 1


def _ensure_checks_registered() -> None:
    """Fill proselint's process-wide registry once (its CLI does this itself)."""
    registry = CheckRegistry()
    if not registry.checks:
        registry.register_many(_proselint_checks)


class Proselint(Checker):
    def check(self, document: LatexDocument) -> typing.Iterable[Problem]:
        self.log("Running proselint...")
        text = document.get_text()
        if not text.strip():
            # proselint treats empty content as "read the file instead".
            return
        _ensure_checks_registered()
        results = LintFile("<checkmytex>", text).lint(_CONFIG)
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
