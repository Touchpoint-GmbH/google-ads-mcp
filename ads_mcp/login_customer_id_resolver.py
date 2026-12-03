"""Chooses the login-customer-id under which a user reaches a customer."""

from __future__ import annotations

from collections.abc import Callable
import os
import threading
import time

from fastmcp.exceptions import ToolError
from google.ads.googleads.errors import GoogleAdsException

from ads_mcp.account_directory import AccountDirectory
from ads_mcp.customer_id import parse_customer_id
from ads_mcp.hierarchy_unreadable_error import HierarchyUnreadableError
from ads_mcp.reachable_accounts import ReachableAccounts
import ads_mcp.utils as utils

PRIORITY_ENV_VAR = "GOOGLE_ADS_LOGIN_CUSTOMER_ID_PRIORITY"
DEFAULT_ENV_VAR = "GOOGLE_ADS_LOGIN_CUSTOMER_ID"
CACHE_TTL_SECONDS = 3600.0
REFRESH_COOLDOWN_SECONDS = 60.0


class LoginCustomerIdResolver:
    """Picks a login-customer-id per user and customer, caching per user.

    Order of preference: the first manager from the priority list the customer
    is below, then direct access to the customer, then the single (outermost)
    other manager the customer is below. An unreadable hierarchy of a priority
    manager fails the call instead of falling back to another route.
    """

    def __init__(
        self,
        directory: AccountDirectory,
        priority: tuple[str, ...],
        clock: Callable[[], float],
    ) -> None:
        self._directory = directory
        self._priority = priority
        self._clock = clock
        self._accounts_by_user: dict[str, ReachableAccounts] = {}
        self._locks_by_user: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    @classmethod
    def from_env(cls) -> LoginCustomerIdResolver:
        return cls(AccountDirectory(), _read_priority(), time.monotonic)

    def resolve(self, user_key: str, customer_id: str) -> str:
        with self._lock_for(user_key):
            accounts = self._accounts_for(user_key)
            login_customer_id = self._find(accounts, customer_id)
            if login_customer_id is None and self._may_refresh(accounts):
                accounts = self._load(user_key)
                login_customer_id = self._find(accounts, customer_id)
            if login_customer_id is None:
                raise ToolError(_not_reachable_message(customer_id, accounts))
            return login_customer_id

    def _lock_for(self, user_key: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks_by_user.setdefault(user_key, threading.Lock())

    def _accounts_for(self, user_key: str) -> ReachableAccounts:
        accounts = self._accounts_by_user.get(user_key)
        if accounts is None or self._age(accounts) >= CACHE_TTL_SECONDS:
            return self._load(user_key)
        return accounts

    def _load(self, user_key: str) -> ReachableAccounts:
        try:
            accounts = ReachableAccounts.load(self._directory, self._clock)
        except GoogleAdsException as ex:
            raise ToolError(
                "Could not list the Google Ads accounts your Google account "
                "can access.\n" + utils.format_google_ads_error(ex)
            ) from ex
        self._accounts_by_user[user_key] = accounts
        return accounts

    def _find(
        self, accounts: ReachableAccounts, customer_id: str
    ) -> str | None:
        for manager_id in self._priority:
            if manager_id not in accounts.direct_ids:
                continue
            try:
                if accounts.is_reachable_through(manager_id, customer_id):
                    return manager_id
            except HierarchyUnreadableError as ex:
                raise ToolError(
                    _unreadable_priority_message(customer_id, ex)
                ) from ex

        if customer_id in accounts.direct_ids:
            return customer_id

        candidates = [
            manager_id
            for manager_id in sorted(accounts.direct_ids - set(self._priority))
            if _is_readable_route(accounts, manager_id, customer_id)
        ]
        if not candidates:
            return None

        outermost = [
            manager_id
            for manager_id in candidates
            if not any(
                other != manager_id
                and _is_readable_route(accounts, other, manager_id)
                for other in candidates
            )
        ]
        if len(outermost) == 1:
            return outermost[0]
        raise ToolError(_ambiguous_message(customer_id, outermost, accounts))

    def _may_refresh(self, accounts: ReachableAccounts) -> bool:
        return self._age(accounts) >= REFRESH_COOLDOWN_SECONDS

    def _age(self, accounts: ReachableAccounts) -> float:
        return self._clock() - accounts.loaded_at


def _is_readable_route(
    accounts: ReachableAccounts, manager_id: str, customer_id: str
) -> bool:
    # Outside the priority list an unreadable hierarchy (test account, setup
    # issues) must not block routes through other managers. It is named in
    # the error when the customer is not found or ambiguous.
    try:
        return accounts.is_reachable_through(manager_id, customer_id)
    except HierarchyUnreadableError:
        return False


def _read_priority() -> tuple[str, ...]:
    default = os.environ.get(DEFAULT_ENV_VAR, "")
    if "," in default or ";" in default:
        raise ValueError(
            f"{DEFAULT_ENV_VAR} takes a single customer ID; list several "
            f"managers in {PRIORITY_ENV_VAR}."
        )
    default_priority = (
        (_parse_env_value(default, DEFAULT_ENV_VAR),) if default else ()
    )

    configured = os.environ.get(PRIORITY_ENV_VAR)
    if configured is None:
        return default_priority
    return tuple(
        _parse_env_value(entry, PRIORITY_ENV_VAR)
        for entry in configured.split(",")
    )


def _parse_env_value(value: str, env_var: str) -> str:
    try:
        return parse_customer_id(value)
    except ValueError as ex:
        raise ValueError(f"{env_var}: {ex}") from ex


def _not_reachable_message(
    customer_id: str, accounts: ReachableAccounts
) -> str:
    summary = (
        f"Customer {customer_id} is not reachable with your Google account: "
        "it is neither directly accessible nor below one of the accounts you "
        f"can access directly ({', '.join(sorted(accounts.direct_ids))})."
    )
    return "\n".join([summary, *_unreadable_lines(accounts)])


def _ambiguous_message(
    customer_id: str, manager_ids: list[str], accounts: ReachableAccounts
) -> str:
    summary = (
        f"Customer {customer_id} is reachable through several manager "
        f"accounts ({', '.join(manager_ids)}). Pass login_customer_id "
        f"explicitly to choose one, or list the preferred manager in "
        f"{PRIORITY_ENV_VAR}."
    )
    return "\n".join([summary, *_unreadable_lines(accounts)])


def _unreadable_priority_message(
    customer_id: str, error: HierarchyUnreadableError
) -> str:
    return (
        f"{error}\n{error.manager_id} is listed in {PRIORITY_ENV_VAR}, so "
        f"customer {customer_id} is not routed through another account. "
        "Retry in a minute or pass login_customer_id explicitly."
    )


def _unreadable_lines(accounts: ReachableAccounts) -> list[str]:
    return [
        f"The account hierarchy below {manager_id} could not be read: "
        f"{reason}"
        for manager_id, reason in sorted(accounts.failures_by_manager.items())
    ]
