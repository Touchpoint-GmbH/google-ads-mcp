from types import SimpleNamespace

from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
import pytest

import ads_mcp.login_customer_id_middleware as middleware_module
from ads_mcp.login_customer_id_middleware import LoginCustomerIdMiddleware

RESOLVED = "9999999999"
UNREACHABLE = "8888888888"


class FakeResolver:
    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def resolve(self, user_key, customer_id):
        self.calls.append((user_key, customer_id))
        if customer_id == UNREACHABLE:
            raise ToolError(f"Customer {customer_id} is not reachable")
        return RESOLVED


@pytest.fixture
def resolver():
    return FakeResolver()


@pytest.fixture
def server(resolver):
    server = FastMCP("test")

    @server.tool
    def search(
        customer_id: str | int, login_customer_id: str | int | None = None
    ) -> dict:
        return {"login_customer_id": login_customer_id}

    @server.tool
    def get_resource_metadata(
        resource_name: str, login_customer_id: str | int | None = None
    ) -> dict:
        return {"login_customer_id": login_customer_id}

    @server.tool
    def list_plannable_locations(customer_id: str = "") -> str:
        return "ok"

    server.add_middleware(LoginCustomerIdMiddleware(resolver))
    return server


async def _call(server, tool, arguments):
    async with Client(server) as client:
        return (await client.call_tool(tool, arguments)).structured_content


async def test_missing_login_customer_id_is_resolved(server, resolver):
    result = await _call(server, "search", {"customer_id": "123-456-7890"})

    assert result == {"login_customer_id": RESOLVED}
    assert resolver.calls == [("application-default-credentials", "1234567890")]


async def test_explicit_login_customer_id_is_kept(server, resolver):
    result = await _call(
        server,
        "search",
        {"customer_id": "1234567890", "login_customer_id": "111-222-3333"},
    )

    assert result == {"login_customer_id": "111-222-3333"}
    assert resolver.calls == []


@pytest.mark.parametrize("login_customer_id", ["", "MCC", "12345"])
async def test_invalid_explicit_login_customer_id_is_rejected(
    server, login_customer_id
):
    with pytest.raises(ToolError, match="Invalid login_customer_id"):
        await _call(
            server,
            "search",
            {
                "customer_id": "1234567890",
                "login_customer_id": login_customer_id,
            },
        )


async def test_invalid_customer_id_is_rejected(server):
    with pytest.raises(ToolError, match="Invalid customer_id"):
        await _call(server, "search", {"customer_id": "abc"})


async def test_resolver_error_reaches_the_caller(server):
    with pytest.raises(ToolError, match="not reachable"):
        await _call(server, "search", {"customer_id": UNREACHABLE})


async def test_tool_without_customer_id_is_left_alone(server, resolver):
    result = await _call(
        server, "get_resource_metadata", {"resource_name": "campaign"}
    )

    assert result == {"login_customer_id": None}
    assert resolver.calls == []


async def test_tool_without_login_customer_id_is_left_alone(server, resolver):
    async with Client(server) as client:
        result = await client.call_tool(
            "list_plannable_locations", {"customer_id": "1234567890"}
        )

    assert result.data == "ok"
    assert resolver.calls == []


async def test_oauth_subject_is_the_cache_key(server, resolver, monkeypatch):
    token = SimpleNamespace(claims={"sub": "google-sub-1"})
    monkeypatch.setattr(middleware_module, "get_access_token", lambda: token)

    await _call(server, "search", {"customer_id": "1234567890"})

    assert resolver.calls == [("google-sub-1", "1234567890")]


async def test_token_without_subject_is_rejected(server, monkeypatch):
    token = SimpleNamespace(claims={})
    monkeypatch.setattr(middleware_module, "get_access_token", lambda: token)

    with pytest.raises(ToolError, match="'sub' claim"):
        await _call(server, "search", {"customer_id": "1234567890"})
