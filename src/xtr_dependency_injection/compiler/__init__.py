"""Compiling the container: the compiler passes, their configuration, and wireup emission.

``CompilerPassInterface``, ``PassStage`` and ``alias_by_priority`` are public
through the package root; ``alias_by_priority`` is exported here too, beside
the passes ordering tagged services with it. Everything else here is private.
The box types decoration creates report this package as their module.
"""

from __future__ import annotations

from .priority_tagged_service import alias_by_priority

__all__ = ["alias_by_priority"]
