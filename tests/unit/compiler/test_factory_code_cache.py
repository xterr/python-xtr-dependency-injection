from __future__ import annotations
import __future__

import marshal
from typing import TYPE_CHECKING, cast

import pytest

from xtr_dependency_injection.compiler import _factory_code_cache as cache_module
from xtr_dependency_injection.compiler._factory_code_cache import FactoryCodeCache

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path
    from types import CodeType

_ANSWER = "def factory():\n    return 42\n"
_OTHER = "def factory():\n    return 7\n"
_POSTPONED = __future__.annotations.compiler_flag


def _call(code: CodeType) -> object:
    namespace: dict[str, object] = {}
    exec(code, namespace)  # noqa: S102 — code compiled from a literal of this module
    return cast("Callable[[], object]", namespace["factory"])()


def _saved(path: Path, *sources: str) -> None:
    cache = FactoryCodeCache(path)
    for source in sources:
        _ = cache.compile(source, "<factory>", "exec", flags=0)
    cache.save()


def _framed(payload: bytes) -> bytes:
    """``payload`` as a save writes it: the marker, the digest, then the payload."""
    # The file format under test: its marker and digest are what a save writes before the code.
    return cache_module._MARKER + cache_module._digest(payload) + payload


def test_a_source_seen_for_the_first_time_is_compiled(tmp_path: Path) -> None:
    cache = FactoryCodeCache(tmp_path / "factories.bin")

    code = cache.compile(_ANSWER, "<factory>", "exec", flags=0)

    assert (cache.loaded, cache.compiled) == (0, 1)
    assert _call(code) == 42


def test_kept_code_is_the_code_compiling_the_source_gives(tmp_path: Path) -> None:
    path = tmp_path / "factories.bin"
    _saved(path, _ANSWER)

    kept = FactoryCodeCache(path).compile(_ANSWER, "<factory>", "exec", flags=0)

    assert kept == compile(_ANSWER, "<factory>", "exec", dont_inherit=True)


def test_code_one_build_saved_is_loaded_by_the_next(tmp_path: Path) -> None:
    path = tmp_path / "factories.bin"
    _saved(path, _ANSWER)
    cache = FactoryCodeCache(path)

    code = cache.compile(_ANSWER, "<factory>", "exec", flags=0)

    assert (cache.loaded, cache.compiled) == (1, 0)
    assert _call(code) == 42


def test_a_changed_source_is_compiled_rather_than_loaded(tmp_path: Path) -> None:
    path = tmp_path / "factories.bin"
    _saved(path, _ANSWER)
    cache = FactoryCodeCache(path)

    code = cache.compile(_OTHER, "<factory>", "exec", flags=0)

    assert (cache.loaded, cache.compiled) == (0, 1)
    assert _call(code) == 7


def test_the_same_source_under_another_name_is_another_entry(tmp_path: Path) -> None:
    cache = FactoryCodeCache(tmp_path / "factories.bin")

    _ = cache.compile(_ANSWER, "<first>", "exec", flags=0)
    _ = cache.compile(_ANSWER, "<second>", "exec", flags=0)

    assert cache.compiled == 2


def test_the_same_source_with_other_features_is_another_entry(tmp_path: Path) -> None:
    # Compiled with the features asked for and no others: none come from the calling module.
    cache = FactoryCodeCache(tmp_path / "factories.bin")

    plain = cache.compile(_ANSWER, "<factory>", "exec", flags=0)
    postponed = cache.compile(_ANSWER, "<factory>", "exec", flags=_POSTPONED)

    assert cache.compiled == 2
    assert not plain.co_flags & _POSTPONED
    assert postponed.co_flags & _POSTPONED


def test_saving_keeps_only_what_the_build_used(tmp_path: Path) -> None:
    path = tmp_path / "factories.bin"
    _saved(path, _ANSWER, _OTHER)
    _saved(path, _ANSWER)
    cache = FactoryCodeCache(path)

    _ = cache.compile(_OTHER, "<factory>", "exec", flags=0)

    assert cache.compiled == 1


def test_a_build_that_compiled_nothing_leaves_the_file_untouched(tmp_path: Path) -> None:
    path = tmp_path / "factories.bin"
    _saved(path, _ANSWER)
    before = path.stat().st_mtime_ns

    _saved(path, _ANSWER)

    assert path.stat().st_mtime_ns == before


def test_nothing_is_written_when_nothing_was_compiled_or_known(tmp_path: Path) -> None:
    path = tmp_path / "factories.bin"

    FactoryCodeCache(path).save()

    assert not path.exists()


def test_saving_creates_the_directory(tmp_path: Path) -> None:
    path = tmp_path / "cache" / "dev" / "container" / "factories.bin"

    _saved(path, _ANSWER)

    assert path.is_file()


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not marshal data",
        _framed(marshal.dumps([1, 2])),
        _framed(marshal.dumps({1: "code"})),
    ],
    ids=["empty", "garbage", "not a mapping", "not code"],
)
def test_a_file_that_holds_no_code_is_a_cold_cache(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "factories.bin"
    _ = path.write_bytes(content)
    cache = FactoryCodeCache(path)

    code = cache.compile(_ANSWER, "<factory>", "exec", flags=0)

    assert (cache.loaded, cache.compiled) == (0, 1)
    assert _call(code) == 42


def test_a_cache_that_cannot_be_written_is_skipped(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    _ = blocker.write_text("a file where the directory would go", encoding="utf-8")

    _saved(blocker / "factories.bin", _ANSWER)

    assert sorted(path.name for path in tmp_path.iterdir()) == ["blocker"]


def test_a_file_damaged_anywhere_is_a_cold_cache(tmp_path: Path) -> None:
    # Every bit of every byte, one at a time: none may load other code, nor fail the build.
    path = tmp_path / "factories.bin"
    _saved(path, _ANSWER)
    written = path.read_bytes()
    loaded: list[tuple[int, int]] = []

    for index in range(len(written)):
        for bit in range(8):
            damaged = bytearray(written)
            damaged[index] ^= 1 << bit
            _ = path.write_bytes(bytes(damaged))
            cache = FactoryCodeCache(path)
            code = cache.compile(_ANSWER, "<factory>", "exec", flags=0)
            if cache.loaded or _call(code) != 42:
                loaded.append((index, bit))

    assert loaded == []


def test_a_file_cut_short_anywhere_is_a_cold_cache(tmp_path: Path) -> None:
    path = tmp_path / "factories.bin"
    _saved(path, _ANSWER)
    written = path.read_bytes()
    loaded: list[int] = []

    for length in range(len(written)):
        _ = path.write_bytes(written[:length])
        cache = FactoryCodeCache(path)
        _ = cache.compile(_ANSWER, "<factory>", "exec", flags=0)
        if cache.loaded:
            loaded.append(length)

    assert loaded == []


def test_a_file_without_the_integrity_header_is_a_cold_cache(tmp_path: Path) -> None:
    # What the first release wrote: the code alone, which nothing could check.
    path = tmp_path / "factories.bin"
    _saved(path, _ANSWER)
    unchecked = FactoryCodeCache(path)
    _ = unchecked.compile(_ANSWER, "<factory>", "exec", flags=0)
    # The keys a save writes, with the code they name, as the first release wrote them.
    entries = {key: compile(_ANSWER, "<factory>", "exec") for key in unchecked._used}
    _ = path.write_bytes(marshal.dumps(entries))
    cache = FactoryCodeCache(path)

    _ = cache.compile(_ANSWER, "<factory>", "exec", flags=0)

    assert (cache.loaded, cache.compiled) == (0, 1)
