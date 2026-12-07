"""The engine's compiled factory code, kept from one build to the next.

The engine writes Python source for every factory of a container and compiles
it, which is most of what creating a container costs. The same definitions give
the same source, so the code compiled once is kept in a file the next build
loads instead of compiling again.

The source itself is the key. Every build still runs every bundle, pass and
scan, and the engine still writes every factory's source from the definitions
as they are now; only turning that text into code is skipped, and only for text
compiled before. A service added or changed since — a new dependency, another
argument — writes different source, which is compiled and kept like any other;
a changed method body is not in the source at all, since the generated code
calls the factory it is handed at run time. Nothing here can go stale, so
nothing ever needs clearing by hand.
"""

from __future__ import annotations

import hashlib
import logging
import marshal
import secrets
from contextlib import suppress
from contextvars import ContextVar
from importlib.util import MAGIC_NUMBER
from types import CodeType
from typing import TYPE_CHECKING, Final, cast, final

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["FACTORY_CODE_ROOT", "FactoryCodeCache"]

_LOGGER: Final = logging.getLogger("xtr_dependency_injection")
_UNREADABLE: Final = (OSError, EOFError, ValueError, TypeError)
"""What reading a missing, truncated or foreign file raises: each is a cold cache."""

FACTORY_CODE_ROOT: Final[ContextVar[Path | None]] = ContextVar(
    "xtr_factory_code_root", default=None
)
"""Where builds keep their factory code instead of the project's cache directory.

Set by the testing plugin for a whole test session, so the kernels a suite
builds for other environments than ``test`` leave nothing in the project.
"""


@final
class FactoryCodeCache:
    """The factory code of one container's builds, by source, in one file.

    Attributes:
        loaded: Factories whose code this build loaded from the file.
        compiled: Factories this build compiled, the file not holding them yet.
    """

    __slots__ = ("_known", "_path", "_used", "compiled", "loaded")

    def __init__(self, path: Path) -> None:
        """Read what earlier builds kept in ``path``; a file missing or unreadable holds nothing."""
        self._path = path
        self._known = _read(path)
        self._used: dict[str, CodeType] = {}
        self.loaded = 0
        self.compiled = 0

    def compile(self, source: str, filename: str, mode: str) -> CodeType:
        """Return the code of ``source``: kept from an earlier build, or compiled now.

        Compiled here, in a module with the same ``__future__`` imports as the
        engine's own, so the code is the code the engine would have compiled.
        """
        key = _key(source, filename, mode)
        code = self._known.get(key)
        if code is None:
            code = compile(source, filename, mode)
            self.compiled += 1
        else:
            self.loaded += 1
        self._used[key] = code
        return code

    def save(self) -> None:
        """Keep the code this build used, and only it, when that is not what the file holds.

        Written to a fresh file then moved over the old one, so a build reading
        meanwhile sees one or the other. A directory that cannot be written —
        a read-only installation — leaves the build uncached, never failed.
        """
        if self.compiled == 0 and len(self._used) == len(self._known):
            return
        temporary = self._path.with_name(f"{self._path.name}.{secrets.token_hex(8)}")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            _ = temporary.write_bytes(marshal.dumps(self._used))
            _ = temporary.replace(self._path)
        except OSError as error:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
            _LOGGER.debug("factory code not kept in %s: %s", self._path, error)


def _key(source: str, filename: str, mode: str) -> str:
    """Name the code of ``source``: the bytecode format, how it is compiled, and the text."""
    text = f"{MAGIC_NUMBER.hex()}\0{mode}\0{filename}\0{source}"
    return hashlib.blake2b(text.encode(), digest_size=16).hexdigest()


def _read(path: Path) -> dict[str, CodeType]:
    try:
        # The file is this kernel's own, in its own cache directory: whoever can write
        # there can write the bytecode the interpreter imports beside it just as well.
        loaded = cast("object", marshal.loads(path.read_bytes()))  # noqa: S302 — see above
    except _UNREADABLE:
        return {}
    if not isinstance(loaded, dict):
        return {}
    entries = cast("dict[object, object]", loaded)
    return {
        key: code
        for key, code in entries.items()
        if isinstance(key, str) and isinstance(code, CodeType)
    }
