from __future__ import annotations

import sys
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from wireup import Injected  # noqa: TC002 — main's annotations are read at runtime.

import xtr_dependency_injection.kernel.kernel as kernel_module
from tests.fixtures.app_kernel.processing import Marker
from tests.fixtures.app_kernel.services import DevOnly, Greeter
from tests.fixtures.app_with_bundles import ListedBundle
from tests.support.bundles import (
    EVENTS,
    ChorusBundle,
    DevOnlyBundle,
    Echo,
    EchoBundle,
    EchoConfig,
    FailingBootBundle,
    Plugin,
)
from xtr_dependency_injection.compiler._factory_code_cache import FACTORY_CODE_ROOT
from xtr_dependency_injection.diagnostics import FactoryCodeReport
from xtr_dependency_injection.exception import (
    BundleDefinitionError,
    DuplicateServiceError,
    InvalidArgumentError,
    InvalidEnvironmentError,
    InvalidEnvironmentVariableError,
    KernelAlreadyBootedError,
    ResourceImportError,
)
from xtr_dependency_injection.kernel import Kernel, KernelInterface
from xtr_dependency_injection.kernel.kernel import _DEBUG_DEFAULT_WARNED
from xtr_dependency_injection.runtime.services_resetter import ServicesResetter

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator, Mapping

    from xtr_dependency_injection.bundle.bundle import AnyBundle

pytestmark = pytest.mark.anyio

APP = "tests.fixtures.app_kernel"

_DEFAULT_BUNDLES: dict[type[AnyBundle], Mapping[str, bool]] = {
    EchoBundle: {"all": True},
    ChorusBundle: {"all": True},
}


@pytest.fixture(autouse=True)
def _clear_events() -> None:
    EVENTS.clear()


def _kernel(
    env: str = "dev",
    *,
    bundles: Mapping[type[AnyBundle], Mapping[str, bool]] | None = None,
    debug: bool | None = None,
    name: str | None = None,
    allowed_envs: tuple[str, ...] | None = None,
) -> Kernel:
    return Kernel(
        APP,
        env=env,
        debug=debug,
        name=name,
        bundles=bundles if bundles is not None else _DEFAULT_BUNDLES,
        allowed_envs=allowed_envs,
    )


def test_constructing_a_kernel_does_no_work() -> None:
    kernel = Kernel("an.app.that.does.not.exist", env="dev")

    assert kernel.name == "exist"


def test_the_environment_defaults_to_app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")

    assert Kernel(APP).environment == "staging"


def test_the_environment_defaults_to_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)

    assert Kernel(APP).environment == "dev"


@pytest.fixture(autouse=True)
def fresh_debug_default_warning() -> Iterator[None]:
    """Reset the once-per-process guard the debug default keeps, so a test warns anew."""
    _DEBUG_DEFAULT_WARNED.clear()
    yield
    _DEBUG_DEFAULT_WARNED.clear()


def test_debug_defaults_to_on_for_the_environments_the_kernel_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APP_DEBUG", raising=False)

    assert Kernel(APP, env="dev").debug
    assert Kernel(APP, env="test").debug


def test_debug_defaults_to_off_for_prod_without_a_warning(
    monkeypatch: pytest.MonkeyPatch,
    recwarn: pytest.WarningsRecorder,
) -> None:
    monkeypatch.delenv("APP_DEBUG", raising=False)

    assert not Kernel(APP, env="prod").debug
    assert len(recwarn) == 0


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_debug_defaults_to_off_for_an_environment_the_kernel_does_not_name(
    environment: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APP_DEBUG", raising=False)

    with pytest.warns(RuntimeWarning, match="is not one the kernel names") as caught:
        assert not Kernel(APP, env=environment).debug

    message = str(caught[0].message)
    assert environment in message
    assert "APP_DEBUG=1" in message
    assert "debug=" in message


def test_the_debug_default_warning_fires_once_per_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("APP_DEBUG", raising=False)

    with pytest.warns(RuntimeWarning):
        assert not Kernel(APP, env="staging").debug

    # The guard is module-level: a second kernel in the same environment stays silent.
    assert not Kernel(APP, env="staging").debug


def test_an_explicit_debug_wins_over_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_DEBUG", raising=False)

    assert Kernel(APP, env="prod", debug=True).debug
    assert not Kernel(APP, env="dev", debug=False).debug


def test_debug_reads_app_debug(
    monkeypatch: pytest.MonkeyPatch,
    recwarn: pytest.WarningsRecorder,
) -> None:
    monkeypatch.setenv("APP_DEBUG", "0")
    assert not Kernel(APP, env="dev").debug

    monkeypatch.setenv("APP_DEBUG", "1")
    assert Kernel(APP, env="prod").debug

    assert len(recwarn) == 0


def test_a_garbage_app_debug_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_DEBUG", "maybe")

    with pytest.raises(InvalidEnvironmentVariableError):
        _ = Kernel(APP, env="dev").debug


def test_an_explicit_name_wins() -> None:
    assert Kernel(APP, name="shop").name == "shop"


def test_the_package_is_the_dotted_name_given() -> None:
    assert Kernel("acme.shop").package == "acme.shop"


def test_a_module_given_as_the_package_is_known_by_its_name() -> None:
    import tests.fixtures.app_kernel as package  # noqa: PLC0415 — the module object is the input.

    assert Kernel(package).package == APP


@pytest.mark.parametrize("package", [None, ""])
def test_no_package_is_refused_saying_where_kernel_py_belongs(package: str | None) -> None:
    with pytest.raises(InvalidArgumentError, match=r"inside the application package.*__package__"):
        _ = Kernel(package)


def test_the_project_dir_is_the_nearest_pyproject() -> None:
    assert Kernel(APP).project_dir == Path(__file__).resolve().parents[3]


def test_with_env_keeps_the_recipe_for_another_environment() -> None:
    kernel = _kernel(name="shop").with_env("prod", debug=True)

    assert (kernel.name, kernel.environment, kernel.debug) == ("shop", "prod", True)


def test_a_disallowed_environment_is_refused() -> None:
    # debug=False keeps the test on the environment refusal, past the
    # once-per-process warning "qa" would otherwise raise first.
    with pytest.raises(InvalidEnvironmentError):
        _ = _kernel(env="qa", allowed_envs=("dev", "prod"), debug=False).build()


async def test_the_built_container_provides_the_app_and_bundle_services() -> None:
    compiled = _kernel().build()

    greeter = await compiled.container.get(Greeter)

    assert greeter.greet() == "please, HELLO!"


async def test_a_bundle_config_is_injectable_and_resolved_in_order() -> None:
    compiled = _kernel(env="prod").build()

    config = await compiled.container.get(EchoConfig)

    assert config == EchoConfig(greeting="HELLO prod", channels=("chorus",))


async def test_the_kernel_is_a_service() -> None:
    compiled = _kernel(name="shop").build()

    info = await compiled.container.get(KernelInterface)

    assert (info.name, info.environment, info.bundles) == (
        "shop",
        "dev",
        ("kernel", "echo", "chorus"),
    )
    assert info.package == APP
    assert info.report is compiled.report
    assert isinstance(info, KernelInterface)


async def test_kernel_parameters_are_injectable() -> None:
    compiled = _kernel(name="shop").build()

    assert compiled.container.get_parameter("kernel.name") == "shop"
    assert compiled.container.get_parameter("kernel.package") == APP
    assert compiled.container.get_parameter("kernel.environment") == "dev"
    assert compiled.container.get_parameter("echo.greeting") == "HELLO"


async def test_an_env_excluded_object_is_not_collected() -> None:
    compiled = _kernel(env="prod").build()

    assert ("tests.fixtures.app_kernel.services:DevOnly", "@when(dev) excludes 'prod'") in (
        compiled.report.scan.skipped
    )
    assert DevOnly.__name__ not in compiled.report.render("definitions")


async def test_autoconfigure_registers_tagged_candidates() -> None:
    compiled = _kernel().build()

    alpha = await compiled.container.get(Plugin, "alpha")

    assert type(alpha).__name__ == "TaggedPlugin"


async def test_a_late_scan_registers_its_marked_services() -> None:
    compiled = _kernel().build()

    assert "tests.fixtures.app_kernel_late" in compiled.report.scan.modules


async def test_compiler_passes_see_every_definition() -> None:
    compiled = _kernel().build()

    marker = await compiled.container.get(Marker)

    assert marker.text == "echo defined: True"
    assert "process:chorus has echo=True" in EVENTS


async def test_a_resettable_service_is_reset_through_the_resetter() -> None:
    compiled = _kernel().build()
    echo = await compiled.container.get(Echo)
    inner = getattr(echo, "inner", echo)

    await (await compiled.container.get(ServicesResetter)).reset()

    assert isinstance(inner, Echo)
    assert inner.resets == 1


async def test_boot_and_shutdown_run_in_order() -> None:
    booted = await _kernel().boot()

    await booted.shutdown()

    assert EVENTS[1:] == [
        "boot:echo",
        "boot:chorus",
        "boot:app first",
        "boot:app please, HELLO!",
        "shutdown:app",
        "shutdown:chorus",
        "shutdown:echo",
    ]


async def test_shutdown_is_idempotent() -> None:
    booted = await _kernel().boot()
    await booted.shutdown()
    EVENTS.clear()

    await booted.shutdown()

    assert EVENTS == []


async def test_a_compiled_kernel_boots_once() -> None:
    compiled = _kernel().build()
    booted = await compiled.boot()

    with pytest.raises(KernelAlreadyBootedError):
        _ = await compiled.boot()
    await booted.shutdown()


async def test_a_failed_boot_shuts_down_what_booted_and_propagates() -> None:
    kernel = _kernel(bundles={EchoBundle: {"all": True}, FailingBootBundle: {"all": True}})

    with pytest.raises(RuntimeError, match="boot failed"):
        _ = await kernel.boot()

    assert EVENTS == ["boot:echo", "shutdown:echo"]


async def test_shutdown_errors_are_raised_together() -> None:
    booted = await _kernel(bundles={EchoBundle: {"all": True}}).boot()

    async def broken() -> None:
        raise ValueError("shutdown hook failed")

    booted._on_shutdown = (broken,)

    with pytest.raises(ExceptionGroup) as caught:
        await booted.shutdown()

    assert [str(error) for error in caught.value.exceptions] == ["shutdown hook failed"]
    assert "shutdown:echo" in EVENTS


async def test_booted_kernel_is_an_async_context_manager() -> None:
    async with await _kernel().boot() as booted:
        assert isinstance(await booted.container.get(Greeter), Greeter)

    assert EVENTS[-1] == "shutdown:echo"


async def test_lifespan_boots_and_shuts_down() -> None:
    compiled = _kernel().build()

    async with compiled.lifespan(object()):
        assert "boot:echo" in EVENTS

    assert EVENTS[-1] == "shutdown:echo"


def test_run_injects_main_and_returns_its_exit_code() -> None:
    async def main(greeter: Injected[Greeter]) -> int:
        return len(greeter.greet())

    assert _kernel().run(main) == len("please, HELLO!")
    assert EVENTS[-1] == "shutdown:echo"


def test_run_accepts_a_sync_main() -> None:
    def main() -> int:
        return 3

    assert _kernel().run(main) == 3


def test_run_refuses_a_non_int_result() -> None:
    def main() -> int:
        # The wrong type is the case under test.
        return "done"  # pyright: ignore[reportReturnType]  # ty: ignore[invalid-return-type]

    with pytest.raises(TypeError, match="not an exit code"):
        _ = _kernel().run(main)


def test_an_env_disabled_bundle_is_reported() -> None:
    compiled = _kernel(
        env="prod",
        bundles={EchoBundle: {"all": True}, DevOnlyBundle: {"dev": True}},
    ).build()

    states = {report.name: report.state for report in compiled.report.bundles}

    assert states["dev_only"] == "env_disabled"


def test_two_kernels_build_independent_containers() -> None:
    first = _kernel().build()
    second = _kernel().build()

    assert first.container is not second.container


def test_a_bundle_list_of_the_earlier_layout_still_activates_the_listed_bundle() -> None:
    compiled = Kernel("tests.fixtures.app_with_bundles", env="dev").build()

    names = {report.name for report in compiled.report.bundles if report.state == "active"}
    assert "listed" in names
    assert "kernel" in names
    assert ListedBundle in {type(bundle) for bundle in compiled._bundles}


def test_the_bundle_list_beside_the_configuration_wins_over_an_earlier_one() -> None:
    compiled = Kernel("tests.fixtures.app_with_config_bundles", env="dev", resources=()).build()

    names = {report.name for report in compiled.report.bundles if report.state == "active"}
    assert "configured" in names
    assert "earlier" not in names


def test_an_app_service_cannot_override_a_kernel_registered_service() -> None:
    kernel = Kernel("tests.fixtures.app_kernel_clash", env="dev", bundles={})

    with pytest.raises(DuplicateServiceError) as caught:
        _ = kernel.build()

    assert caught.value.first.kind == "kernel"
    assert caught.value.second.kind == "app"


def test_a_package_without_bundles_module_yields_only_the_kernel_bundle() -> None:
    compiled = Kernel("tests.fixtures.app_kernel", env="dev", resources=()).build()

    active = {report.name for report in compiled.report.bundles if report.state == "active"}
    assert active == {"kernel"}


def test_a_build_reports_what_each_of_its_phases_cost() -> None:
    compiled = Kernel("tests.fixtures.app_kernel", env="dev", resources=()).build()

    assert [phase.name for phase in compiled.report.boot.phases] == [
        "bundle list",
        "bundle resolution",
        "scan",
        "bundle build",
        "compile",
        "emission",
        "container",
    ]


def _caching_in(directory: Path) -> Callable[[Path, str], Path]:
    """Stand in for ``cache_dir``: every environment's cache under ``directory``."""

    def cache_dir(project_dir: Path, environment: str) -> Path:
        del project_dir
        return directory / environment

    return cache_dir


@contextmanager
def _factory_code_in(directory: Path | None) -> Generator[None]:
    """Keep factory code in ``directory`` — the project's cache directory for ``None``."""
    token = FACTORY_CODE_ROOT.set(directory)
    try:
        yield
    finally:
        FACTORY_CODE_ROOT.reset(token)


def test_a_build_keeps_its_factory_code_for_the_next(tmp_path: Path) -> None:
    kernel = Kernel("tests.fixtures.app_kernel", env="dev", resources=())
    with _factory_code_in(tmp_path):
        first = kernel.build().report.boot.factory_code

        second = kernel.build().report.boot.factory_code

    assert first is not None
    assert first.compiled > 0
    assert second == FactoryCodeReport(loaded=first.compiled, compiled=0)


def test_a_build_keeps_its_factory_code_in_the_environment_cache_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(kernel_module, "cache_dir", _caching_in(tmp_path))
    with _factory_code_in(None):
        _ = Kernel("tests.fixtures.app_kernel", env="prod", resources=()).build()

    assert [path.name for path in (tmp_path / "prod" / "container").iterdir()] == [
        f"factories.{sys.implementation.cache_tag}.bin"
    ]


def test_a_build_for_the_test_environment_keeps_no_factory_code(tmp_path: Path) -> None:
    with _factory_code_in(tmp_path):
        report = Kernel("tests.fixtures.app_kernel", env="test", resources=()).build().report

    assert report.boot.factory_code is None
    assert not (tmp_path / "test").exists()


def test_a_bundles_module_failing_on_a_deeper_import_names_itself() -> None:
    kernel = Kernel("tests.fixtures.bundles_modules.deep_import", resources=())

    with pytest.raises(ResourceImportError) as caught:
        _ = kernel.build()

    assert "tests.fixtures.bundles_modules.deep_import.bundles" in str(caught.value)


@pytest.mark.parametrize(
    ("package", "reason"),
    [
        ("no_bundles", "does not define BUNDLES"),
        ("not_a_mapping", "BUNDLES must be a mapping"),
        ("not_a_bundle", "is not a Bundle subclass"),
        ("flags_not_a_mapping", "must be a mapping"),
    ],
)
def test_a_bundles_module_listing_wrongly_is_refused_saying_why(package: str, reason: str) -> None:
    kernel = Kernel(f"tests.fixtures.bundles_modules.{package}", resources=())

    with pytest.raises(BundleDefinitionError, match=reason):
        _ = kernel.build()
