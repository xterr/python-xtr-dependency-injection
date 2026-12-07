"""Compiling the container: singletons in a debug kernel, and factory code kept between builds.

Building a singleton in a debug kernel refuses what belongs to one unit of work.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import wireup

from tests.fixtures.app_singleton_reads_unit import KeepsUnit
from xtr_dependency_injection import Kernel, current_unit_of_work, unit_of_work
from xtr_dependency_injection.compiler._factory_code_cache import FactoryCodeCache
from xtr_dependency_injection.compiler.wireup_compiler import compile_container
from xtr_dependency_injection.exception import (
    ServiceResolutionError,
    UnitReadDuringSingletonBuildError,
)

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.anyio

_APP = "tests.fixtures.app_singleton_reads_unit"


class Clock:
    pass


def make_clock() -> Clock:
    return Clock()


_CLOCK = wireup.injectable(make_clock)


class Calendar:
    def __init__(self, clock: Clock) -> None:
        self.clock: Clock = clock


def make_calendar(clock: Clock) -> Calendar:
    return Calendar(clock)


_CALENDAR = wireup.injectable(make_calendar)


def _compiled(cache: FactoryCodeCache | None, *more: object) -> wireup.AsyncContainer:
    return compile_container(
        [_CLOCK, *more], [], parameters={}, concurrent_scoped_access=True, code_cache=cache
    )


async def test_reading_the_unit_while_a_singleton_is_built_raises_in_debug() -> None:
    async with (
        await Kernel(_APP, env="test", debug=True, bundles={}).boot() as booted,
        unit_of_work(booted.container) as unit,
    ):
        with pytest.raises(ServiceResolutionError) as raised:
            _ = await unit.get(KeepsUnit)

    assert isinstance(raised.value.__cause__, UnitReadDuringSingletonBuildError)


async def test_reading_the_unit_while_a_singleton_is_built_works_outside_debug() -> None:
    async with (
        await Kernel(_APP, env="test", debug=False, bundles={}).boot() as booted,
        unit_of_work(booted.container) as unit,
    ):
        kept = await unit.get(KeepsUnit)

    assert kept.unit is not None


async def test_the_unit_is_readable_again_once_a_singleton_build_failed() -> None:
    async with (
        await Kernel(_APP, env="test", debug=True, bundles={}).boot() as booted,
        unit_of_work(booted.container) as unit,
    ):
        with pytest.raises(ServiceResolutionError):
            _ = await unit.get(KeepsUnit)

        assert current_unit_of_work() is not None


async def test_a_container_built_from_kept_factory_code_resolves_its_services(
    tmp_path: Path,
) -> None:
    path = tmp_path / "factories.bin"
    first = FactoryCodeCache(path)
    _ = _compiled(first)
    second = FactoryCodeCache(path)

    container = _compiled(second)

    assert first.compiled > 0
    assert (second.loaded, second.compiled) == (first.compiled, 0)
    assert isinstance(await container.get(Clock), Clock)


async def test_a_container_built_without_a_cache_leaves_another_cache_alone(
    tmp_path: Path,
) -> None:
    cache = FactoryCodeCache(tmp_path / "factories.bin")
    _ = _compiled(cache)
    compiled = cache.compiled

    container = _compiled(None)

    assert cache.compiled == compiled
    assert isinstance(await container.get(Clock), Clock)


async def test_a_service_added_since_the_last_build_is_compiled_without_clearing_the_cache(
    tmp_path: Path,
) -> None:
    # What a developer does between two runs: add a service needing another.
    path = tmp_path / "factories.bin"
    first = FactoryCodeCache(path)
    _ = _compiled(first)
    second = FactoryCodeCache(path)

    container = _compiled(second, _CALENDAR)

    assert second.loaded > 0
    assert second.compiled > 0
    calendar = await container.get(Calendar)
    assert calendar.clock is await container.get(Clock)
