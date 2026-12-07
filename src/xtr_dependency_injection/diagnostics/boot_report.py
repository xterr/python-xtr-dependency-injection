"""What a build cost, phase by phase."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from ._table import table, titled
from .boot_phase import BootPhase

__all__ = ["BootReport"]

_MEBIBYTE: Final = 1024 * 1024


@dataclass(frozen=True, slots=True)
class BootReport:
    """The phases of one build, in the order they ran, and what the process held after them.

    Attributes:
        modules_at_start: How many modules were loaded when the build began —
            the interpreter's, the kernel's and the entry point's own.
        phases: Every phase, in order.
        peak_memory: The most memory the process had held once the build
            ended, in bytes; ``None`` where the platform does not say.
    """

    modules_at_start: int = 0
    phases: tuple[BootPhase, ...] = ()
    peak_memory: int | None = None

    @property
    def seconds(self) -> float:
        """How long the phases took, together."""
        return sum(phase.seconds for phase in self.phases)

    def render(self) -> str:
        """Return the phases as a plain-text table, then the totals."""
        rows = [
            (
                phase.name,
                f"{phase.seconds:.3f}",
                str(phase.modules),
                ", ".join(f"{package} +{count}" for package, count in phase.loaded) or "-",
            )
            for phase in self.phases
        ]
        if not rows:
            return titled("Boot", table(("Phase", "Seconds", "Modules", "Loaded"), rows))
        rows.append(("total", f"{self.seconds:.3f}", str(self.phases[-1].modules), ""))
        memory = "n/a" if self.peak_memory is None else f"{self.peak_memory / _MEBIBYTE:.1f} MiB"
        body = table(("Phase", "Seconds", "Modules", "Loaded"), rows)
        totals = f"Modules loaded before the build: {self.modules_at_start}\nPeak memory: {memory}"
        return titled("Boot", f"{body}\n\n{totals}")
