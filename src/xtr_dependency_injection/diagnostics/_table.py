"""The plain-text tables every section of a report is printed as."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = ["table", "titled"]


def titled(title: str, body: str) -> str:
    """Return ``body`` under ``title``, underlined."""
    return f"{title}\n{'=' * len(title)}\n{body}"


def table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """Return ``rows`` under ``headers``, each column as wide as its widest cell."""
    if not rows:
        return f"{'  '.join(headers)}\n(none)"
    widths = [
        max(len(headers[column]), *(len(row[column]) for row in rows))
        for column in range(len(headers))
    ]

    def line(cells: Sequence[str]) -> str:
        return "  ".join(
            cell.ljust(width) for cell, width in zip(cells, widths, strict=True)
        ).rstrip()

    rule = "  ".join("-" * width for width in widths)
    return "\n".join([line(headers), rule, *(line(row) for row in rows)])
