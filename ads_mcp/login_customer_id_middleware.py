"""Fills in login_customer_id for tool calls that leave it out."""

from __future__ import annotations

import asyncio

from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from mcp import types as mcp_types

from ads_mcp.customer_id import parse_customer_id
from ads_mcp.login_customer_id_resolver import LoginCustomerIdResolver

_LOGIN_CUSTOMER_ID = "login_customer_id"
_CUSTOMER_ID = "customer_id"
# Without an OAuth token every call runs with the same Application Default
# Credentials, so they share one cache entry.
_ADC_USER_KEY = "application-default-credentials"


class LoginCustomerIdMiddleware(Middleware):
    """Resolves login_customer_id from customer_id for tools that accept it.

    An explicit login_customer_id is kept, but must be a valid customer ID.
    """

    def __init__(self, resolver: LoginCustomerIdResolver) -> None:
        self._resolver = resolver

    async def on_call_tool(
        self,
        context: MiddlewareContext[mcp_types.CallToolRequestParams],
        call_next: CallNext,
    ):
        if not await _accepts_login_customer_id(context):
            return await call_next(context)

        arguments = context.message.arguments or {}
        explicit = arguments.get(_LOGIN_CUSTOMER_ID)
        if explicit is not None:
            _require_customer_id(explicit, _LOGIN_CUSTOMER_ID)
            return await call_next(context)

        customer_id = arguments.get(_CUSTOMER_ID)
        if customer_id is None:
            return await call_next(context)

        login_customer_id = await asyncio.to_thread(
            self._resolver.resolve,
            _current_user_key(),
            _require_customer_id(customer_id, _CUSTOMER_ID),
        )
        message = context.message.model_copy(
            update={
                "arguments": {
                    **arguments,
                    _LOGIN_CUSTOMER_ID: login_customer_id,
                }
            }
        )
        return await call_next(context.copy(message=message))


async def _accepts_login_customer_id(context: MiddlewareContext) -> bool:
    tool = await context.fastmcp_context.fastmcp.get_tool(context.message.name)
    return tool is not None and _LOGIN_CUSTOMER_ID in tool.parameters.get(
        "properties", {}
    )


def _require_customer_id(value: str | int, argument: str) -> str:
    try:
        return parse_customer_id(value)
    except ValueError as ex:
        raise ToolError(f"Invalid {argument}: {ex}") from ex


def _current_user_key() -> str:
    token = get_access_token()
    if token is None:
        return _ADC_USER_KEY
    subject = token.claims.get("sub")
    if not subject:
        raise ToolError(
            "The access token carries no 'sub' claim, so login_customer_id "
            "cannot be resolved for this user."
        )
    return str(subject)
