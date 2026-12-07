"""The engine bridge: the key a factory is registered under, and the code its factories become.

``key_type`` must name the key the engine registers the factory's clone under; with an alias
left in the return, the two disagreed — or the build crashed walking the alias's ``__mro__``.

The engine's factory code, cached or not, is compiled with the ``__future__`` features of the
engine's own module: what the builtin ``compile`` would give, called from there.
"""

from __future__ import annotations
import __future__

from collections.abc import AsyncIterator, Callable, Iterator
from typing import TYPE_CHECKING, Annotated, cast

import pytest
from wireup.ioc import factory_compiler

from xtr_dependency_injection.compiler._factory_code_cache import FactoryCodeCache
from xtr_dependency_injection.compiler._registration import clone_function
from xtr_dependency_injection.compiler._wireup_bridge import caching_factory_code, key_type
from xtr_dependency_injection.exception import InvalidArgumentTypeError

if TYPE_CHECKING:
    from pathlib import Path
    from types import CodeType, FunctionType

_POSTPONED = __future__.annotations.compiler_flag
_SOURCE = "def factory():\n    return 42\n"


class Mailer:
    pass


type MailerAlias = Mailer
type Chained = MailerAlias
type MaybeMailer = Mailer | None
type Mailing = Iterator[Mailer]
type AsyncMailing = AsyncIterator[Chained]


def _alias() -> MailerAlias:
    return Mailer()


def _chained() -> Chained:
    return Mailer()


def _optional() -> MaybeMailer:
    return Mailer()


def _optional_of_alias() -> MailerAlias | None:
    return Mailer()


def _annotated() -> Annotated[MailerAlias, "kept"]:
    return Mailer()


async def _coroutine() -> MailerAlias:
    return Mailer()


def _iterator_of_alias() -> Iterator[MailerAlias]:
    yield Mailer()


def _aliased_iterator() -> Mailing:
    yield Mailer()


async def _aliased_async_iterator() -> AsyncMailing:
    yield Mailer()


def _plain() -> Mailer:
    return Mailer()


def _plain_iterator() -> Iterator[Mailer]:
    yield Mailer()


KEYS: list[tuple[FunctionType, object]] = [
    (_alias, Mailer),
    (_chained, Mailer),
    (_optional, Mailer | None),
    (_optional_of_alias, Mailer | None),
    (_annotated, Mailer),
    (_coroutine, Mailer),
    (_iterator_of_alias, Mailer),
    (_aliased_iterator, Mailer),
    (_aliased_async_iterator, Mailer),
    (_plain, Mailer),
    (_plain_iterator, Mailer),
]
ALIASED: list[FunctionType] = [factory for factory, _ in KEYS[:9]]
PLAIN: list[FunctionType] = [_plain, _plain_iterator]


@pytest.mark.parametrize(("factory", "key"), KEYS, ids=[factory.__name__ for factory, _ in KEYS])
def test_a_factory_is_keyed_by_what_its_return_stands_for(
    factory: Callable[..., object], key: object
) -> None:
    assert key_type(factory) == key


def test_a_generator_without_a_yielded_type_still_has_no_key() -> None:
    # The case under test: an iterator naming nothing it yields.
    def bare() -> Iterator:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
        yield Mailer()

    with pytest.raises(InvalidArgumentTypeError, match="must annotate its return type"):
        _ = key_type(bare)  # pyright: ignore[reportUnknownArgumentType] — the case under test


@pytest.mark.parametrize("factory", ALIASED, ids=[factory.__name__ for factory in ALIASED])
def test_the_clone_carries_the_return_the_key_was_read_from(
    factory: Callable[..., object],
) -> None:
    clone = clone_function(factory)

    assert key_type(clone) == key_type(factory)
    assert clone.__annotations__["return"] != factory.__annotations__["return"]


@pytest.mark.parametrize("factory", PLAIN, ids=[factory.__name__ for factory in PLAIN])
def test_the_clone_of_an_alias_free_factory_keeps_its_return_as_written(
    factory: Callable[..., object],
) -> None:
    clone = clone_function(factory)

    # Written as a string here, under the future import, and left so.
    assert clone.__annotations__["return"] == factory.__annotations__["return"]


def _engine_compile(source: str) -> CodeType:
    """Compile ``source`` as the engine does: through the name its module reads ``compile`` by."""
    engine = cast("Callable[[str, str, str], CodeType]", vars(factory_compiler)["compile"])
    return engine(source, "<factory>", "exec")


def test_cached_factory_code_has_the_features_of_the_engine_module(tmp_path: Path) -> None:
    with caching_factory_code(FactoryCodeCache(tmp_path / "factories.bin")):
        code = _engine_compile(_SOURCE)

    assert code.co_flags & _POSTPONED


def test_factory_code_has_no_feature_the_engine_module_lacks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # An engine release without the future import: its code must not gain it from this package.
    monkeypatch.delattr(factory_compiler, "annotations")

    with caching_factory_code(FactoryCodeCache(tmp_path / "factories.bin")):
        cached = _engine_compile(_SOURCE)
    uncached = _engine_compile(_SOURCE)

    assert not cached.co_flags & _POSTPONED
    assert not uncached.co_flags & _POSTPONED
