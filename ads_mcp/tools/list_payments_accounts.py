"""Tool listing the payments accounts of the managers above an account."""

from fastmcp.exceptions import ToolError
from google.ads.googleads.errors import GoogleAdsException
from mcp.types import ToolAnnotations
import proto

from ads_mcp.customer_id import parse_customer_id
from ads_mcp.tools.core import customers_mcp
import ads_mcp.utils as utils


@customers_mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def list_payments_accounts(
    customer_id: str | int,
    login_customer_id: str | int | None = None,
) -> list[dict[str, str]]:
    """Lists the payments accounts of the managers above an account.

    Covers every manager between the login customer and the account,
    inclusive. These are the payments accounts billing can be set up with,
    not the payment methods (cards, bank accounts, backup methods) behind
    them; the Google Ads API does not expose payment methods.

    The list does not say which payments account the account is billed
    through, and a payments account the account holds itself is not part of
    it. For that and for the status of the billing setup, query the
    billing_setup resource with the search tool instead.

    customer_id must be a serving account; the API rejects manager accounts
    with "PaymentsAccountService is not supported for manager customers".

    Each entry holds payments_account_id, name, currency_code,
    payments_profile_id, secondary_payments_profile_id (a second payments
    profile in uncommon cases such as sequential liability, not a backup
    payment method) and paying_manager_customer. A field the API leaves unset
    is an empty string.

    Args:
        customer_id: The id of the customer (digits or hyphenated, e.g. '123-456-7890').
        login_customer_id: Optional manager customer ID to use as the login-customer-id header.
    """
    customer_id = parse_customer_id(customer_id)
    service = utils.get_googleads_service(
        "PaymentsAccountService", login_customer_id=login_customer_id
    )
    try:
        response = service.list_payments_accounts(customer_id=customer_id)
    except GoogleAdsException as ex:
        raise ToolError(utils.format_google_ads_error(ex)) from ex
    return [_to_row(account) for account in response.payments_accounts]


def _to_row(account: proto.Message) -> dict[str, str]:
    return {
        "payments_account_id": account.payments_account_id,
        "name": account.name,
        "currency_code": account.currency_code,
        "payments_profile_id": account.payments_profile_id,
        "secondary_payments_profile_id": account.secondary_payments_profile_id,
        "paying_manager_customer": account.paying_manager_customer,
    }
