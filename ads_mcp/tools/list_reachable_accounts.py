"""Tool listing every Google Ads account the user can reach, with names."""

from typing import Any

from fastmcp.exceptions import ToolError
from google.ads.googleads.errors import GoogleAdsException
from mcp.types import ToolAnnotations

from ads_mcp.account_directory import AccountDirectory
from ads_mcp.client_account import ClientAccount
from ads_mcp.tools.core import customers_mcp
import ads_mcp.utils as utils


@customers_mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def list_reachable_accounts() -> dict[str, Any]:
    """Lists every Google Ads account you can reach, with names.

    Covers the accounts you can access directly and every account below them
    in manager hierarchies. Use it to find an account's customer_id by name.
    Other tools take these customer IDs without login_customer_id; the server
    picks the manager account to go through.

    Returns:
        accounts: customer_id, name, is_manager, status and reachable_through,
            the directly accessible accounts this account is reachable through
            (its own ID when you can access it directly).
        unreadable: directly accessible accounts whose hierarchy could not be
            read, with the error.
    """
    directory = AccountDirectory()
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
            unreadable.append(_unreadable(root_id, ex))
            continue
        if root_id not in {client.customer_id for client in clients}:
            unreadable.append(_without_own_entry(root_id))
            continue
        for client in clients:
            accounts[client.customer_id] = client
            routes.setdefault(client.customer_id, set()).add(root_id)

    ordered = sorted(
        accounts.values(), key=lambda a: (a.name.lower(), a.customer_id)
    )
    return {
        "accounts": [_row(a, routes[a.customer_id]) for a in ordered],
        "unreadable": unreadable,
    }


def _unreadable(root_id: str, ex: GoogleAdsException) -> dict[str, str]:
    return {"customer_id": root_id, "error": utils.format_google_ads_error(ex)}


def _without_own_entry(root_id: str) -> dict[str, str]:
    return {
        "customer_id": root_id,
        "error": (
            "The account hierarchy has no entry for this account itself; "
            "Google names test accounts and accounts with setup issues as "
            "likely causes."
        ),
    }


def _row(account: ClientAccount, routes: set[str]) -> dict[str, Any]:
    return {
        "customer_id": account.customer_id,
        "name": account.name,
        "is_manager": account.is_manager,
        "status": account.status,
        "reachable_through": sorted(routes),
    }
