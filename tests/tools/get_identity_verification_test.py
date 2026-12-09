from types import SimpleNamespace

from fastmcp.exceptions import ToolError
from google.ads.googleads.errors import GoogleAdsException
from google.ads.googleads.v25.enums.types.identity_verification_program import (
    IdentityVerificationProgramEnum,
)
from google.ads.googleads.v25.enums.types.identity_verification_program_status import (
    IdentityVerificationProgramStatusEnum,
)
from google.ads.googleads.v25.services.types.identity_verification_service import (
    GetIdentityVerificationResponse,
    IdentityVerification,
    IdentityVerificationProgress,
    IdentityVerificationRequirement,
)
import pytest

from ads_mcp.tools import get_identity_verification as tool_module
import ads_mcp.utils as utils

ADVERTISER_PROGRAM = (
    IdentityVerificationProgramEnum.IdentityVerificationProgram.ADVERTISER_IDENTITY_VERIFICATION
)
PENDING_USER_ACTION = (
    IdentityVerificationProgramStatusEnum.IdentityVerificationProgramStatus.PENDING_USER_ACTION
)


class FakeIdentityVerificationService:
    def __init__(self, outcome):
        self.outcome = outcome
        self.requested_customer_ids = []

    def get_identity_verification(self, customer_id):
        self.requested_customer_ids.append(customer_id)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@pytest.fixture
def use_service(monkeypatch):
    def install(service):
        service_requests = []

        def get_service(name, login_customer_id=None):
            service_requests.append((name, login_customer_id))
            return service

        monkeypatch.setattr(utils, "get_googleads_service", get_service)
        return service_requests

    return install


def _response(*verifications):
    return GetIdentityVerificationResponse(
        identity_verification=list(verifications)
    )


def test_progress_and_requirement_are_returned_with_readable_enums(
    use_service,
):
    use_service(
        FakeIdentityVerificationService(
            _response(
                IdentityVerification(
                    verification_program=ADVERTISER_PROGRAM,
                    identity_verification_requirement=IdentityVerificationRequirement(
                        verification_start_deadline_time="2026-12-20 00:00:00",
                        verification_completion_deadline_time="2027-01-20 00:00:00",
                    ),
                    verification_progress=IdentityVerificationProgress(
                        program_status=PENDING_USER_ACTION,
                        invitation_link_expiration_time="2026-12-31 00:00:00",
                        action_url="https://ads.google.com/verify",
                    ),
                )
            )
        )
    )

    result = tool_module.get_identity_verification("1234567890")

    assert result == [
        {
            "verification_program": "ADVERTISER_IDENTITY_VERIFICATION",
            "requirement": {
                "verification_start_deadline_time": "2026-12-20 00:00:00",
                "verification_completion_deadline_time": "2027-01-20 00:00:00",
            },
            "progress": {
                "program_status": "PENDING_USER_ACTION",
                "action_url": "https://ads.google.com/verify",
                "invitation_link_expiration_time": "2026-12-31 00:00:00",
            },
        }
    ]


def test_missing_progress_and_requirement_are_null(use_service):
    use_service(
        FakeIdentityVerificationService(
            _response(
                IdentityVerification(verification_program=ADVERTISER_PROGRAM)
            )
        )
    )

    result = tool_module.get_identity_verification("1234567890")

    assert result == [
        {
            "verification_program": "ADVERTISER_IDENTITY_VERIFICATION",
            "requirement": None,
            "progress": None,
        }
    ]


def test_account_without_verification_program_yields_empty_list(use_service):
    use_service(FakeIdentityVerificationService(_response()))

    assert tool_module.get_identity_verification("1234567890") == []


def test_customer_id_is_normalized_and_login_customer_id_passed_on(
    use_service,
):
    service = FakeIdentityVerificationService(_response())
    service_requests = use_service(service)

    tool_module.get_identity_verification(
        "123-456-7890", login_customer_id="1000000001"
    )

    assert service.requested_customer_ids == ["1234567890"]
    assert service_requests == [("IdentityVerificationService", "1000000001")]


def test_invalid_customer_id_fails_before_any_api_call(use_service):
    service_requests = use_service(FakeIdentityVerificationService(_response()))

    with pytest.raises(ValueError, match="not a 10-digit"):
        tool_module.get_identity_verification("12345")

    assert service_requests == []


def test_api_failure_raises_tool_error(use_service):
    failure = SimpleNamespace(errors=[SimpleNamespace(message="no access")])
    use_service(
        FakeIdentityVerificationService(
            GoogleAdsException(None, None, failure, "request-1")
        )
    )

    with pytest.raises(ToolError, match="no access"):
        tool_module.get_identity_verification("1234567890")


async def test_tool_is_mounted_read_only_in_the_customers_namespace():
    from ads_mcp.coordinator import mcp

    tool = await mcp.get_tool("customers_get_identity_verification")

    assert tool is not None
    assert tool.annotations.read_only_hint is True
