"""Tool listing the Google Ads accounts the user can reach, with names."""

from typing import Any

from fastmcp.exceptions import ToolError
from google.ads.googleads.errors import GoogleAdsException
from mcp.types import ToolAnnotations

from ads_mcp.account_directory import AccountDirectory
from ads_mcp.client_account import ClientAccount
from ads_mcp.tools.core import customers_mcp
import ads_mcp.utils as utils

# claude.ai accepts tool results up to about 150,000 characters; a row takes
# about 130, and the result may be sent both as text and as structured content.
_MAX_ACCOUNTS = 500


@customers_mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def list_reachable_accounts(name_contains: str | None = None) -> dict[str, Any]:
    """Lists the Google Ads accounts you can reach, with names.

    Covers the accounts you can access directly and every account below them
    in manager hierarchies. Use it to find an account's customer_id by name.

    The result has two lists. "accounts" holds customer_id, name, is_manager,
    status and reachable_through: the directly accessible accounts this
    account is reachable through, including its own ID if you can access it
    directly. "unreadable" holds directly accessible accounts whose hierarchy
    could not be read, with the error; accounts below them may be missing.

    Other tools take these customer IDs without login_customer_id; the server
    picks the route. Only if it reports several possible manager accounts,
    pass one of the account's reachable_through IDs as login_customer_id.

    A result with too many accounts fails with a request to narrow it with
    name_contains.

    Args:
        name_contains: Case-insensitive part of the account name to filter by.
    """
    accounts, routes, unreadable = _collect_accounts(AccountDirectory())
    matching = [
        account
        for account in accounts.values()
        if name_contains is None
        or name_contains.lower() in account.name.lower()
    ]
    if len(matching) > _MAX_ACCOUNTS:
        raise ToolError(
            f"{len(matching)} accounts match, more than the {_MAX_ACCOUNTS} "
            "one result can hold. Narrow the list with name_contains."
        )

    ordered = sorted(matching, key=lambda a: (a.name.lower(), a.customer_id))
    return {
        "accounts": [_to_row(a, routes[a.customer_id]) for a in ordered],
        "unreadable": unreadable,
    }


def _collect_accounts(
    directory: AccountDirectory,
) -> tuple[dict[str, ClientAccount], dict[str, set[str]], list[dict[str, str]]]:
    try:
        direct_ids = directory.list_directly_accessible_ids()
    except GoogleAdsException as ex:
        raise ToolError(utils.format_google_ads_error(ex)) from ex

    accounts: dict[str, ClientAccount] = {}
    routes: dict[str, set[str]] = {}
    unreadable: list[dict[str, str]] = []
    for root_id in sorted(direct_ids):
        try:
            clients = directory.list_clients(root_id)
        except GoogleAdsException as ex:
            unreadable.append(_describe_unreadable(root_id, ex))
            continue
        if root_id not in {client.customer_id for client in clients}:
            unreadable.append(_describe_missing_own_entry(root_id))
            continue
        for client in clients:
            accounts[client.customer_id] = client
            routes.setdefault(client.customer_id, set()).add(root_id)
    return accounts, routes, unreadable


def _describe_unreadable(
    root_id: str, ex: GoogleAdsException
) -> dict[str, str]:
    return {"customer_id": root_id, "error": utils.format_google_ads_error(ex)}


def _describe_missing_own_entry(root_id: str) -> dict[str, str]:
    return {
        "customer_id": root_id,
        "error": (
            "The account hierarchy has no entry for this account itself; "
            "Google names test accounts and accounts with setup issues as "
            "likely causes."
        ),
    }


def _to_row(account: ClientAccount, routes: set[str]) -> dict[str, Any]:
    return {
        "customer_id": account.customer_id,
        "name": account.name,
        "is_manager": account.is_manager,
        "status": account.status,
        "reachable_through": sorted(routes),
    }
