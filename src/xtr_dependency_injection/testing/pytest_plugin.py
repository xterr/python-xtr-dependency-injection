"""Opt-in pytest fixtures for applications and libraries built on a kernel.

Enable it in ``conftest.py`` and override ``xtr_kernel``::

    pytest_plugins = ["xtr_dependency_injection.testing.pytest_plugin"]


    @pytest.fixture
    def xtr_kernel() -> Kernel:
        return kernel

Tests then take ``booted_kernel`` or ``container``. Async tests run through
anyio. Every test of the session keeps the factory code of the kernels it
builds in the session's temporary directory rather than the project's cache
directory, so a suite building kernels for ``dev`` or ``prod`` leaves nothing
in the project.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from xtr_dependency_injection.compiler._factory_code_cache import FACTORY_CODE_ROOT

from . import boot_for_test

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator
    from pathlib import Path

    from xtr_service_contracts import ContainerInterface

    from xtr_dependency_injection.kernel.booted_kernel import BootedKernel
    from xtr_dependency_injection.kernel.kernel import Kernel

__all__ = ["booted_kernel", "container", "xtr_factory_code_root", "xtr_kernel"]


@pytest.fixture(autouse=True, scope="session")
def xtr_factory_code_root(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Keep the factory code of every kernel the session builds in its temporary directory."""
    root = tmp_path_factory.mktemp("factory-code")
    token = FACTORY_CODE_ROOT.set(root)
    try:
        yield root
    finally:
        FACTORY_CODE_ROOT.reset(token)


@pytest.fixture
def xtr_kernel() -> Kernel:
    """Return the application's kernel; override this fixture in the project."""
    pytest.fail("override the xtr_kernel fixture to return your application's Kernel")


@pytest.fixture
async def booted_kernel(xtr_kernel: Kernel) -> AsyncIterator[BootedKernel]:
    """Boot the kernel for the ``test`` environment, and shut it down after the test."""
    booted = await boot_for_test(xtr_kernel)
    try:
        yield booted
    finally:
        await booted.shutdown()


@pytest.fixture
def container(booted_kernel: BootedKernel) -> ContainerInterface:
    """Return the booted kernel's container."""
    return booted_kernel.container
