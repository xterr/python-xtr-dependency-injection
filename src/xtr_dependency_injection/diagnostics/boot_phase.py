"""What one phase of a build cost."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["BootPhase"]


@dataclass(frozen=True, slots=True)
class BootPhase:
    """One phase of a build: how long it took, and the modules it loaded.

    Most of what a build costs is importing modules — a bundle's module pulls in
    its library, the scan the application — so each phase says which packages
    it loaded, and how many of their modules, beside its duration.

    Attributes:
        name: The phase: ``"bundle list"``, ``"scan"``, ``"container"``…
        seconds: How long it ran.
        modules: How many modules were loaded once it ended.
        loaded: ``(top-level package, modules it added)`` for the five packages
            that loaded the most modules during the phase, most first.
    """

    name: str
    seconds: float
    modules: int
    loaded: tuple[tuple[str, int], ...] = ()
