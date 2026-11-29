from __future__ import annotations

from contextlib import AbstractContextManager
from typing import Any, Protocol, runtime_checkable

from cairn.database.base import Base, make_engine, make_session_factory, session_scope

__all__ = ["Base", "SessionFactory", "make_engine", "make_session_factory", "session_scope"]


@runtime_checkable
class SessionFactory(Protocol):
    """
    Narrow composition-boundary contract for session creation.

    Services accept this Protocol instead of SQLAlchemy's concrete
    sessionmaker[Session] class. The runtime provides the concrete
    sessionmaker; it satisfies this Protocol structurally.

    Session objects are still used directly for ORM queries inside
    service methods — full repository isolation is deferred to P3.
    """

    def __call__(self) -> AbstractContextManager[Any]:
        """Open a session context manager."""
        ...

    def begin(self) -> AbstractContextManager[Any]:
        """Open a session with an active write transaction."""
        ...
