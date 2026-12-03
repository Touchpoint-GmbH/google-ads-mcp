from types import SimpleNamespace

from fastmcp.exceptions import ToolError
from google.ads.googleads.errors import GoogleAdsException
import pytest

import ads_mcp.login_customer_id_resolver as resolver_module
from ads_mcp.login_customer_id_resolver import (
    CACHE_TTL_SECONDS,
    REFRESH_COOLDOWN_SECONDS,
    LoginCustomerIdResolver,
)
from ads_mcp.reachable_accounts import HIERARCHY_RETRY_SECONDS

TOUCHPOINT_MCC = "1000000001"
OTHER_MCC = "2000000002"
SUB_MCC = "3000000003"
CLIENT = "4000000004"
OTHER_CLIENT = "5000000005"
USER = "user-sub-1"


class FakeDirectory:
    def __init__(
        self,
        direct_ids,
        client_ids_by_manager,
        failing=(),
        listing_error=None,
    ):
        self.direct_ids = frozenset(direct_ids)
        self.client_ids_by_manager = client_ids_by_manager
        self.failing = set(failing)
        self.listing_error = listing_error
        self.calls: list[str] = []

    def list_directly_accessible_ids(self):
        self.calls.append("list")
        if self.listing_error is not None:
            raise self.listing_error
        return self.direct_ids

    def list_client_ids(self, manager_id):
        self.calls.append(manager_id)
        if manager_id in self.failing:
            raise _google_ads_exception("hierarchy unavailable")
        return frozenset(self.client_ids_by_manager.get(manager_id, ()))


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def _google_ads_exception(message):
    failure = SimpleNamespace(errors=[SimpleNamespace(message=message)])
    return GoogleAdsException(None, None, failure, "request-1")


def _resolver(directory, priority=(), clock=None):
    return LoginCustomerIdResolver(directory, priority, clock or FakeClock())


def test_priority_manager_wins_over_direct_access():
    directory = FakeDirectory(
        {TOUCHPOINT_MCC, CLIENT}, {TOUCHPOINT_MCC: {CLIENT}}
    )

    resolved = _resolver(directory, (TOUCHPOINT_MCC,)).resolve(USER, CLIENT)

    assert resolved == TOUCHPOINT_MCC


def test_direct_access_is_used_when_no_priority_manager_holds_the_customer():
    directory = FakeDirectory({TOUCHPOINT_MCC, CLIENT}, {})

    resolved = _resolver(directory, (TOUCHPOINT_MCC,)).resolve(USER, CLIENT)

    assert resolved == CLIENT


def test_single_other_manager_is_used():
    directory = FakeDirectory({OTHER_MCC}, {OTHER_MCC: {CLIENT}})

    assert _resolver(directory).resolve(USER, CLIENT) == OTHER_MCC


def test_manager_itself_resolves_to_itself():
    directory = FakeDirectory({OTHER_MCC}, {})

    assert _resolver(directory).resolve(USER, OTHER_MCC) == OTHER_MCC


def test_nested_managers_resolve_to_the_outermost():
    directory = FakeDirectory(
        {TOUCHPOINT_MCC, SUB_MCC},
        {TOUCHPOINT_MCC: {SUB_MCC, CLIENT}, SUB_MCC: {CLIENT}},
    )

    assert _resolver(directory).resolve(USER, CLIENT) == TOUCHPOINT_MCC


def test_separate_managers_without_priority_are_ambiguous():
    directory = FakeDirectory(
        {TOUCHPOINT_MCC, OTHER_MCC},
        {TOUCHPOINT_MCC: {CLIENT}, OTHER_MCC: {CLIENT}},
    )

    with pytest.raises(ToolError) as raised:
        _resolver(directory).resolve(USER, CLIENT)

    assert TOUCHPOINT_MCC in str(raised.value)
    assert OTHER_MCC in str(raised.value)


def test_priority_decides_between_separate_managers():
    directory = FakeDirectory(
        {TOUCHPOINT_MCC, OTHER_MCC},
        {TOUCHPOINT_MCC: {CLIENT}, OTHER_MCC: {CLIENT}},
    )

    resolved = _resolver(directory, (OTHER_MCC,)).resolve(USER, CLIENT)

    assert resolved == OTHER_MCC


def test_priority_manager_without_direct_access_is_skipped():
    directory = FakeDirectory({OTHER_MCC}, {OTHER_MCC: {CLIENT}})

    resolved = _resolver(directory, (TOUCHPOINT_MCC,)).resolve(USER, CLIENT)

    assert resolved == OTHER_MCC
    assert TOUCHPOINT_MCC not in directory.calls


def test_unreadable_priority_manager_fails_instead_of_another_route():
    directory = FakeDirectory(
        {TOUCHPOINT_MCC, OTHER_MCC, CLIENT},
        {OTHER_MCC: {CLIENT}},
        failing={TOUCHPOINT_MCC},
    )

    with pytest.raises(ToolError) as raised:
        _resolver(directory, (TOUCHPOINT_MCC,)).resolve(USER, CLIENT)

    message = str(raised.value)
    assert f"below {TOUCHPOINT_MCC} could not be read" in message
    assert "hierarchy unavailable" in message


def test_unreadable_other_manager_does_not_block_other_routes():
    directory = FakeDirectory(
        {TOUCHPOINT_MCC, OTHER_MCC},
        {OTHER_MCC: {CLIENT}},
        failing={TOUCHPOINT_MCC},
    )

    assert _resolver(directory).resolve(USER, CLIENT) == OTHER_MCC


def test_unreadable_hierarchy_is_read_again_after_a_minute():
    directory = FakeDirectory(
        {TOUCHPOINT_MCC}, {TOUCHPOINT_MCC: {CLIENT}}, failing={TOUCHPOINT_MCC}
    )
    clock = FakeClock()
    resolver = _resolver(directory, (TOUCHPOINT_MCC,), clock)
    with pytest.raises(ToolError):
        resolver.resolve(USER, CLIENT)
    directory.failing.clear()

    clock.now += HIERARCHY_RETRY_SECONDS - 1
    with pytest.raises(ToolError):
        resolver.resolve(USER, CLIENT)
    clock.now += 1

    assert resolver.resolve(USER, CLIENT) == TOUCHPOINT_MCC
    assert directory.calls.count(TOUCHPOINT_MCC) == 2


def test_ambiguity_names_unreadable_hierarchies():
    directory = FakeDirectory(
        {TOUCHPOINT_MCC, OTHER_MCC, SUB_MCC},
        {TOUCHPOINT_MCC: {CLIENT}, OTHER_MCC: {CLIENT}},
        failing={SUB_MCC},
    )

    with pytest.raises(ToolError) as raised:
        _resolver(directory).resolve(USER, CLIENT)

    assert f"below {SUB_MCC} could not be read" in str(raised.value)


def test_unreachable_customer_names_unreadable_hierarchies():
    directory = FakeDirectory({TOUCHPOINT_MCC}, {}, failing={TOUCHPOINT_MCC})

    with pytest.raises(ToolError) as raised:
        _resolver(directory).resolve(USER, CLIENT)

    message = str(raised.value)
    assert f"Customer {CLIENT} is not reachable" in message
    assert "hierarchy unavailable" in message


def test_listing_failure_raises_tool_error():
    directory = FakeDirectory(
        {}, {}, listing_error=_google_ads_exception("not an ads user")
    )

    with pytest.raises(ToolError) as raised:
        _resolver(directory).resolve(USER, CLIENT)

    assert "not an ads user" in str(raised.value)


def test_accounts_are_cached_per_user_within_ttl():
    directory = FakeDirectory({OTHER_MCC}, {OTHER_MCC: {CLIENT, OTHER_CLIENT}})
    resolver = _resolver(directory)

    resolver.resolve(USER, CLIENT)
    resolver.resolve(USER, OTHER_CLIENT)

    assert directory.calls == ["list", OTHER_MCC]


def test_users_do_not_share_cached_accounts():
    directory = FakeDirectory({OTHER_MCC}, {OTHER_MCC: {CLIENT}})
    resolver = _resolver(directory)

    resolver.resolve("user-a", CLIENT)
    resolver.resolve("user-b", CLIENT)

    assert directory.calls.count("list") == 2


def test_accounts_reload_after_ttl():
    directory = FakeDirectory({OTHER_MCC}, {OTHER_MCC: {CLIENT}})
    clock = FakeClock()
    resolver = _resolver(directory, clock=clock)

    resolver.resolve(USER, CLIENT)
    clock.now += CACHE_TTL_SECONDS
    resolver.resolve(USER, CLIENT)

    assert directory.calls.count("list") == 2


def test_unknown_customer_reloads_once_after_cooldown():
    directory = FakeDirectory({OTHER_MCC}, {OTHER_MCC: {CLIENT}})
    clock = FakeClock()
    resolver = _resolver(directory, clock=clock)
    resolver.resolve(USER, CLIENT)

    directory.client_ids_by_manager[OTHER_MCC] = {CLIENT, OTHER_CLIENT}
    clock.now += REFRESH_COOLDOWN_SECONDS

    assert resolver.resolve(USER, OTHER_CLIENT) == OTHER_MCC
    assert directory.calls.count("list") == 2


def test_unknown_customer_within_cooldown_raises_without_reload():
    directory = FakeDirectory({OTHER_MCC}, {OTHER_MCC: {CLIENT}})
    clock = FakeClock()
    resolver = _resolver(directory, clock=clock)
    resolver.resolve(USER, CLIENT)
    clock.now += REFRESH_COOLDOWN_SECONDS - 1

    with pytest.raises(ToolError):
        resolver.resolve(USER, OTHER_CLIENT)

    assert directory.calls.count("list") == 1


@pytest.fixture
def directory_from_env(monkeypatch):
    directory = FakeDirectory(
        {TOUCHPOINT_MCC, OTHER_MCC},
        {TOUCHPOINT_MCC: {CLIENT}, OTHER_MCC: {CLIENT}},
    )
    monkeypatch.setattr(resolver_module, "AccountDirectory", lambda: directory)
    monkeypatch.delenv(resolver_module.PRIORITY_ENV_VAR, raising=False)
    monkeypatch.delenv(resolver_module.DEFAULT_ENV_VAR, raising=False)
    return directory


def test_from_env_reads_priority_in_order(directory_from_env, monkeypatch):
    monkeypatch.setenv(
        resolver_module.PRIORITY_ENV_VAR, "200-000-0002, 1000000001"
    )

    resolver = LoginCustomerIdResolver.from_env()

    assert resolver.resolve(USER, CLIENT) == OTHER_MCC


def test_from_env_uses_single_default_as_priority(
    directory_from_env, monkeypatch
):
    monkeypatch.setenv(resolver_module.DEFAULT_ENV_VAR, TOUCHPOINT_MCC)

    resolver = LoginCustomerIdResolver.from_env()

    assert resolver.resolve(USER, CLIENT) == TOUCHPOINT_MCC


@pytest.mark.parametrize(
    "env_var, value",
    [
        ("GOOGLE_ADS_LOGIN_CUSTOMER_ID", "1000000001,2000000002"),
        ("GOOGLE_ADS_LOGIN_CUSTOMER_ID", "MCC"),
        ("GOOGLE_ADS_LOGIN_CUSTOMER_ID_PRIORITY", ""),
        ("GOOGLE_ADS_LOGIN_CUSTOMER_ID_PRIORITY", "1000000001,"),
    ],
)
def test_from_env_rejects_invalid_configuration(
    directory_from_env, monkeypatch, env_var, value
):
    monkeypatch.setenv(env_var, value)

    with pytest.raises(ValueError):
        LoginCustomerIdResolver.from_env()


def test_from_env_rejects_invalid_default_next_to_priority(
    directory_from_env, monkeypatch
):
    monkeypatch.setenv(resolver_module.PRIORITY_ENV_VAR, TOUCHPOINT_MCC)
    monkeypatch.setenv(resolver_module.DEFAULT_ENV_VAR, "123456789")

    with pytest.raises(ValueError, match="GOOGLE_ADS_LOGIN_CUSTOMER_ID:"):
        LoginCustomerIdResolver.from_env()
