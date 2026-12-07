"""Measuring each phase of a build as it runs: its duration and the modules it loads."""

from __future__ import annotations

import sys
from collections import Counter
from contextlib import contextmanager
from time import perf_counter
from typing import TYPE_CHECKING, Final, final

from .boot_phase import BootPhase
from .boot_report import BootReport
from .factory_code_report import FactoryCodeReport

if TYPE_CHECKING:
    from collections.abc import Generator

__all__ = ["BootRecorder"]

_SHOWN: Final = 5
"""How many packages a phase names: enough to show what dominates, few enough to read."""

_KIBIBYTE: Final = 1024


@final
class BootRecorder:
    """Records the phases of one build, in order; frozen into a :class:`BootReport`.

    Recording costs a copy of ``sys.modules``' keys per phase — well under a
    millisecond — so every build records, and no setting turns it on.
    """

    __slots__ = ("_factory_code", "_modules_at_start", "_phases")

    def __init__(self) -> None:
        """Start recording: what is loaded now was loaded before the build."""
        self._modules_at_start = len(sys.modules)
        self._phases: list[BootPhase] = []
        self._factory_code: FactoryCodeReport | None = None

    @contextmanager
    def phase(self, name: str) -> Generator[None]:
        """Record the phase ``name`` as the block it wraps runs; one that raises is not recorded."""
        # A copy, taken in one step: another thread may import while this reads.
        before = sys.modules.copy().keys()
        started = perf_counter()
        yield
        seconds = perf_counter() - started
        after = sys.modules.copy()
        added = Counter(module.partition(".")[0] for module in after.keys() - before)
        loaded = tuple(sorted(added.items(), key=lambda item: (-item[1], item[0]))[:_SHOWN])
        self._phases.append(BootPhase(name, seconds, len(after), loaded))

    def factory_code(self, *, loaded: int, compiled: int) -> None:
        """Record how many factories the build loaded from the cache, and how many it compiled."""
        self._factory_code = FactoryCodeReport(loaded=loaded, compiled=compiled)

    def freeze(self) -> BootReport:
        """Return the phases recorded so far, and the process's peak memory now."""
        return BootReport(
            self._modules_at_start, tuple(self._phases), _peak_memory(), self._factory_code
        )


def _peak_memory() -> int | None:
    """Return the most memory the process has held, in bytes; ``None`` where unknown.

    The ``resource`` module is missing on Windows and on the WebAssembly builds,
    so it is imported here, and its absence answers ``None``.
    """
    try:
        import resource  # noqa: PLC0415 — absent on some platforms, so read where it is used
    except ImportError:
        return None

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS counts bytes; every other platform with the module counts kibibytes.
    return peak if sys.platform == "darwin" else peak * _KIBIBYTE
