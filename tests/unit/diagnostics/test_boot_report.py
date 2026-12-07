from __future__ import annotations

from xtr_dependency_injection.diagnostics import BootPhase, BootReport

_MIB = 1024 * 1024


def _report(peak_memory: int | None = 3 * _MIB) -> BootReport:
    return BootReport(
        modules_at_start=12,
        phases=(
            BootPhase("bundle list", 0.25, 40, (("acme_mail", 20), ("acme_shop", 8))),
            BootPhase("scan", 0.125, 52, ()),
        ),
        peak_memory=peak_memory,
    )


BOOT = """\
Boot
====
Phase        Seconds  Modules  Loaded
-----------  -------  -------  ---------------------------
bundle list  0.250    40       acme_mail +20, acme_shop +8
scan         0.125    52       -
total        0.375    52

Modules loaded before the build: 12
Peak memory: 3.0 MiB"""


def test_the_seconds_are_the_sum_of_the_phases() -> None:
    assert _report().seconds == 0.375


def test_rendering_lists_every_phase_then_the_totals() -> None:
    assert _report().render() == BOOT


def test_a_peak_memory_not_measured_renders_as_not_available() -> None:
    assert _report(peak_memory=None).render().endswith("Peak memory: n/a")


def test_a_report_without_phases_says_none() -> None:
    assert BootReport().render() == "Boot\n====\nPhase  Seconds  Modules  Loaded\n(none)"
