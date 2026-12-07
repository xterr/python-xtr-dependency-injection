from __future__ import annotations

import importlib.util
import sys
from types import ModuleType

import pytest

from xtr_dependency_injection.diagnostics._boot_recorder import BootRecorder
from xtr_dependency_injection.diagnostics.factory_code_report import FactoryCodeReport


def test_phases_are_recorded_in_the_order_they_ran() -> None:
    recorder = BootRecorder()

    with recorder.phase("first"):
        pass
    with recorder.phase("second"):
        pass

    assert [phase.name for phase in recorder.freeze().phases] == ["first", "second"]


def test_a_phase_counts_the_modules_loaded_while_it_ran(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = BootRecorder()

    with recorder.phase("scan"):
        for name in ("acme_boot", "acme_boot.mail", "acme_other"):
            monkeypatch.setitem(sys.modules, name, ModuleType(name))

    (phase,) = recorder.freeze().phases
    assert phase.loaded == (("acme_boot", 2), ("acme_other", 1))
    assert phase.modules == len(sys.modules)
    assert phase.seconds >= 0


def test_a_phase_names_only_the_five_packages_that_loaded_most(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = BootRecorder()

    with recorder.phase("bundle list"):
        for index in range(7):
            name = f"acme_package_{index:02d}"
            monkeypatch.setitem(sys.modules, name, ModuleType(name))
        monkeypatch.setitem(sys.modules, "acme_package_06.mail", ModuleType("acme_package_06.mail"))

    (phase,) = recorder.freeze().phases
    assert len(phase.loaded) == 5
    assert phase.loaded[0] == ("acme_package_06", 2)


def test_the_report_counts_the_modules_loaded_before_the_first_phase() -> None:
    recorder = BootRecorder()

    assert recorder.freeze().modules_at_start <= len(sys.modules)


@pytest.mark.skipif(importlib.util.find_spec("resource") is None, reason="no resource module")
def test_peak_memory_is_measured_where_the_platform_can() -> None:
    peak = BootRecorder().freeze().peak_memory

    assert peak is not None
    assert peak > 0


def test_peak_memory_is_not_measured_where_the_platform_has_no_resource_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Windows and the WebAssembly builds ship no resource module; None makes importing it fail.
    monkeypatch.setitem(sys.modules, "resource", None)

    assert BootRecorder().freeze().peak_memory is None


def test_the_report_says_what_the_factory_code_cache_did() -> None:
    recorder = BootRecorder()

    recorder.factory_code(loaded=40, compiled=2)

    assert recorder.freeze().factory_code == FactoryCodeReport(loaded=40, compiled=2)


def test_a_build_without_a_factory_code_cache_reports_none() -> None:
    assert BootRecorder().freeze().factory_code is None
