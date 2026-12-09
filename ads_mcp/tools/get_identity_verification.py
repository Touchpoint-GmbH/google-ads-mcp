"""Tool reading the advertiser identity verification state of an account."""

from typing import Any

from fastmcp.exceptions import ToolError
from google.ads.googleads.errors import GoogleAdsException
from mcp.types import ToolAnnotations
import proto

from ads_mcp.customer_id import parse_customer_id
from ads_mcp.tools.core import customers_mcp
import ads_mcp.utils as utils


@customers_mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def get_identity_verification(
    customer_id: str | int,
    login_customer_id: str | int | None = None,
) -> list[dict[str, Any]]:
    """Returns the advertiser identity verification state of an account.

    This state is not available through the search tool.

    The Google Ads API only answers for accounts whose billing setup is
    monthly invoicing. For any other account the call fails with the API's
    error, for example "only open to customers with billing setup for monthly
    invoicing" or, for an account without billing such as a manager account,
    "Customer does not have an active billing linked". Such an error means the
    state cannot be read through the API, not that the verification is
    missing; it then has to be checked in the Google Ads interface.

    The result has one entry per verification program, named by
    "verification_program". "progress" holds program_status
    (PENDING_USER_ACTION, PENDING_REVIEW, SUCCESS or FAILURE), the action_url
    where the advertiser completes the verification, and
    invitation_link_expiration_time. "requirement" holds
    verification_start_deadline_time and
    verification_completion_deadline_time. Either is null if the API reports
    none for the program. An empty list means the API reports no verification
    program for the account.

    Args:
        customer_id: The id of the customer (digits or hyphenated, e.g. '123-456-7890').
        login_customer_id: Optional manager customer ID to use as the login-customer-id header.
    """
    customer_id = parse_customer_id(customer_id)
    service = utils.get_googleads_service(
        "IdentityVerificationService", login_customer_id=login_customer_id
    )
    try:
        response = service.get_identity_verification(customer_id=customer_id)
    except GoogleAdsException as ex:
        raise ToolError(utils.format_google_ads_error(ex)) from ex
    return [
        _to_row(verification) for verification in response.identity_verification
    ]


def _to_row(verification: proto.Message) -> dict[str, Any]:
    return {
        "verification_program": verification.verification_program.name,
        "requirement": _describe_requirement(verification),
        "progress": _describe_progress(verification),
    }


def _describe_requirement(verification: proto.Message) -> dict[str, str] | None:
    if "identity_verification_requirement" not in verification:
        return None
    requirement = verification.identity_verification_requirement
    return {
        "verification_start_deadline_time": (
            requirement.verification_start_deadline_time
        ),
        "verification_completion_deadline_time": (
            requirement.verification_completion_deadline_time
        ),
    }


def _describe_progress(verification: proto.Message) -> dict[str, str] | None:
    if "verification_progress" not in verification:
        return None
    progress = verification.verification_progress
    return {
        "program_status": progress.program_status.name,
        "action_url": progress.action_url,
        "invitation_link_expiration_time": (
            progress.invitation_link_expiration_time
        ),
    }
