"""Raises login_customer_id rejections after audit and usage logging saw them."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from mcp import types as mcp_types

_pending_rejection: ContextVar[ToolError | None] = ContextVar(
    "pending_login_customer_id_rejection", default=None
)


@contextmanager
def pending_rejection(rejection: ToolError) -> Iterator[None]:
    """Marks the current tool call as rejected for the duration of the block."""
    token = _pending_rejection.set(rejection)
    try:
        yield
    finally:
        _pending_rejection.reset(token)


class LoginCustomerIdRejectionMiddleware(Middleware):
    """Raises the rejection LoginCustomerIdMiddleware deferred.

    LoginCustomerIdMiddleware runs before the audit, so the audit records the
    resolved login_customer_id. A call it rejects must still be audited and
    usage-logged, so the rejection is raised here, as the innermost middleware.
    """

    async def on_call_tool(
        self,
        context: MiddlewareContext[mcp_types.CallToolRequestParams],
        call_next: CallNext,
    ):
        rejection = _pending_rejection.get()
        if rejection is not None:
            raise rejection
        return await call_next(context)
