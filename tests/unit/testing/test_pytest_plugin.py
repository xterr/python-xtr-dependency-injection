from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest

CONFTEST = """
import pytest

from xtr_dependency_injection import Kernel

pytest_plugins = ["xtr_dependency_injection.testing.pytest_plugin"]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
"""

OVERRIDDEN = """
import pytest

from xtr_dependency_injection import Kernel, KernelInterface


@pytest.fixture
def xtr_kernel() -> Kernel:
    return Kernel("json", resources=())


@pytest.mark.anyio
async def test_booted(booted_kernel, container) -> None:
    info = await container.get(KernelInterface)
    assert booted_kernel.kernel is info
    assert info.environment == "test"
"""

NOT_OVERRIDDEN = """
import pytest


@pytest.mark.anyio
async def test_booted(booted_kernel) -> None:
    pass
"""

BUILDS_FOR_DEV = """
from pathlib import Path

from xtr_dependency_injection import Kernel
from xtr_dependency_injection.compiler._factory_code_cache import FACTORY_CODE_ROOT


def test_build(xtr_factory_code_root) -> None:
    report = Kernel("shop", env="dev", bundles={}, resources=()).build().report

    assert report.boot.factory_code.compiled > 0
    assert FACTORY_CODE_ROOT.get() == xtr_factory_code_root
    assert any((xtr_factory_code_root / "dev" / "container").iterdir())
    assert not (Path.cwd() / "var").exists()
"""


def test_the_fixtures_boot_the_overridden_kernel(pytester: pytest.Pytester) -> None:
    _ = pytester.makeconftest(CONFTEST)
    _ = pytester.makepyfile(OVERRIDDEN)

    result = pytester.runpytest_subprocess()

    result.assert_outcomes(passed=1)


def test_the_kernel_fixture_must_be_overridden(pytester: pytest.Pytester) -> None:
    _ = pytester.makeconftest(CONFTEST)
    _ = pytester.makepyfile(NOT_OVERRIDDEN)

    result = pytester.runpytest_subprocess()

    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*override the xtr_kernel fixture*"])


def test_a_session_keeps_factory_code_out_of_the_project(pytester: pytest.Pytester) -> None:
    _ = pytester.makeconftest(CONFTEST)
    _ = pytester.makefile(".toml", pyproject='[project]\nname = "shop"\nversion = "1"\n')
    _ = pytester.mkpydir("shop")
    _ = pytester.makepyfile(test_build=BUILDS_FOR_DEV)
    pytester.syspathinsert()

    result = pytester.runpytest_subprocess()

    result.assert_outcomes(passed=1)
