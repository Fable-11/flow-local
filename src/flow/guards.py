"""Small decisions about when something went wrong, kept pure so they can be tested."""

from __future__ import annotations

from flow.languages import label_language  # noqa: F401 - moved to flow.languages; kept for imports


def describe_failure(exc: BaseException) -> str:
    """A message that tells the user what to do, instead of 'Something went wrong'."""
    text = str(exc).lower()
    if isinstance(exc, MemoryError) or "out of memory" in text:
        return "Out of memory, try again"
    busy = "clipboard" in text or getattr(exc, "winerror", 0) in (5, 1418)
    if isinstance(exc, OSError) and busy:
        return "Clipboard busy, try again"
    if isinstance(exc, TimeoutError):
        return "Took too long, try again"
    if isinstance(exc, OSError):
        return "Could not insert the text, see log"
    return "Something went wrong, see log"
