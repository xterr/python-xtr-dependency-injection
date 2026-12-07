from __future__ import annotations

from pathlib import Path

import pytest

from tests.support.modules import scratch_modules

__all__ = ["scratch_modules"]

# The kernel's own plugin keeps the factory code of every kernel a test builds out of this
# package's directory.
pytest_plugins = ["pytester", "xtr_dependency_injection.testing.pytest_plugin"]

# Fixture packages are scanned by the tests, not collected: some of their
# modules raise on import, to prove a scan never imports them.
collect_ignore = ["fixtures"]


def pytest_configure(config: pytest.Config) -> None:
    # tmp_path directories stay in the package's own .tmp/, never in the system temp
    # directory, wherever pytest is started from. An explicit --basetemp still wins.
    chosen: object = config.getoption("basetemp")
    if chosen is None:
        scratch = Path(__file__).resolve().parents[1] / ".tmp"
        scratch.mkdir(exist_ok=True)
        config.option.basetemp = str(scratch / "pytest")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
