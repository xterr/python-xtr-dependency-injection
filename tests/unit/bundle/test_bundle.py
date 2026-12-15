from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, cast

import pytest

from xtr_dependency_injection.bundle import Bundle, BundleMetadata, NoConfig, as_bundle
from xtr_dependency_injection.exception import BundleDefinitionError

if TYPE_CHECKING:
    from tests.support.modules import ScratchModules
    from xtr_dependency_injection.bundle.bundle import AnyBundle

pytestmark = pytest.mark.anyio

_SPREAD = """
from xtr_dependency_injection import Bundle, as_bundle


@as_bundle("spread")
class SpreadBundle(Bundle):
    pass
"""


@as_bundle("sample")
class SampleBundle(Bundle):
    pass


class Undecorated(SampleBundle):
    pass


def test_metadata_is_what_as_bundle_recorded() -> None:
    assert SampleBundle.metadata() == BundleMetadata(name="sample", config=NoConfig)


def test_an_undecorated_subclass_has_no_metadata_of_its_own() -> None:
    with pytest.raises(BundleDefinitionError, match="not decorated with @as_bundle"):
        _ = Undecorated.metadata()


async def test_boot_and_shutdown_do_nothing_by_default() -> None:
    bundle = SampleBundle()

    await bundle.boot()
    await bundle.shutdown()


def test_no_config_is_built_with_no_arguments() -> None:
    assert NoConfig() == NoConfig()


def test_get_path_is_the_directory_of_the_top_level_package_of_the_bundle() -> None:
    # This module is tests/unit/bundle/test_bundle.py: its top-level package is tests/.
    assert SampleBundle().get_path() == str(Path(__file__).parents[2])


def test_get_path_of_a_namespace_package_is_its_first_directory(
    scratch_modules: ScratchModules,
) -> None:
    package = scratch_modules.root / "acme_spread"
    package.mkdir()
    _ = (package / "bundle.py").write_text(_SPREAD)
    importlib.invalidate_caches()
    try:
        module = importlib.import_module("acme_spread.bundle")
        spread = cast("type[AnyBundle]", vars(module)["SpreadBundle"])

        path = spread().get_path()
    finally:
        # A namespace package has no file, so the fixture does not forget it on its own.
        _ = sys.modules.pop("acme_spread", None)

    assert path == str(package)


def test_get_path_refuses_a_bundle_whose_package_is_in_no_directory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # What a bundle defined in an interactive session lives in: a module read from no file.
    monkeypatch.setitem(sys.modules, "acme_session", ModuleType("acme_session"))

    @as_bundle("session")
    class SessionBundle(Bundle):
        __module__ = "acme_session"

    with pytest.raises(BundleDefinitionError, match="override get_path"):
        _ = SessionBundle().get_path()


def test_get_path_refuses_a_bundle_whose_package_is_not_imported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delitem(sys.modules, "acme_gone", raising=False)

    @as_bundle("gone")
    class GoneBundle(Bundle):
        __module__ = "acme_gone.bundle"

    with pytest.raises(BundleDefinitionError, match="override get_path"):
        _ = GoneBundle().get_path()
