"""What the factory code cache did for one build."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["FactoryCodeReport"]


@dataclass(frozen=True, slots=True)
class FactoryCodeReport:
    """How much of the container's factory code a build loaded, and how much it compiled.

    The engine writes Python source for every factory and compiles it; a build
    keeps the compiled code in the cache directory, so the next one loads what
    it has seen and compiles only what is new.

    Attributes:
        loaded: Factories whose code was loaded from the cache.
        compiled: Factories compiled because the cache did not hold their code yet.
    """

    loaded: int
    compiled: int
