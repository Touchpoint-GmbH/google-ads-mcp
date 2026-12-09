from types import SimpleNamespace

from fastmcp.exceptions import ToolError
from google.ads.googleads.errors import GoogleAdsException
from google.ads.googleads.v25.resources.types.payments_account import (
    PaymentsAccount,
)
from google.ads.googleads.v25.services.types.payments_account_service import (
    ListPaymentsAccountsResponse,
)
import pytest

from ads_mcp.tools import list_payments_accounts as tool_module
import ads_mcp.utils as utils


class FakePaymentsAccountService:
    def __init__(self, outcome):
        self.outcome = outcome
        self.requested_customer_ids = []

    def list_payments_accounts(self, customer_id):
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


def _response(*accounts):
    return ListPaymentsAccountsResponse(payments_accounts=list(accounts))


def test_payments_accounts_are_returned_with_all_fields(use_service):
    use_service(
        FakePaymentsAccountService(
            _response(
                PaymentsAccount(
                    payments_account_id="1234-5678-9012-3456",
                    name="Agency Invoicing",
                    currency_code="EUR",
                    payments_profile_id="1234-5678-9012",
                    secondary_payments_profile_id="9876-5432-1098",
                    paying_manager_customer="customers/1000000001",
                )
            )
        )
    )

    result = tool_module.list_payments_accounts("1234567890")

    assert result == [
        {
            "payments_account_id": "1234-5678-9012-3456",
            "name": "Agency Invoicing",
            "currency_code": "EUR",
            "payments_profile_id": "1234-5678-9012",
            "secondary_payments_profile_id": "9876-5432-1098",
            "paying_manager_customer": "customers/1000000001",
        }
    ]


def test_unset_fields_are_empty_strings(use_service):
    use_service(
        FakePaymentsAccountService(
            _response(
                PaymentsAccount(payments_account_id="1234-5678-9012-3456")
            )
        )
    )

    result = tool_module.list_payments_accounts("1234567890")

    assert result == [
        {
            "payments_account_id": "1234-5678-9012-3456",
            "name": "",
            "currency_code": "",
            "payments_profile_id": "",
            "secondary_payments_profile_id": "",
            "paying_manager_customer": "",
        }
    ]


def test_customer_id_is_normalized_and_login_customer_id_passed_on(
    use_service,
):
    service = FakePaymentsAccountService(_response())
    service_requests = use_service(service)

    tool_module.list_payments_accounts(
        "123-456-7890", login_customer_id="1000000001"
    )

    assert service.requested_customer_ids == ["1234567890"]
    assert service_requests == [("PaymentsAccountService", "1000000001")]


def test_invalid_customer_id_fails_before_any_api_call(use_service):
    service_requests = use_service(FakePaymentsAccountService(_response()))

    with pytest.raises(ValueError, match="not a 10-digit"):
        tool_module.list_payments_accounts("12345")

    assert service_requests == []


def test_api_failure_raises_tool_error(use_service):
    failure = SimpleNamespace(errors=[SimpleNamespace(message="no access")])
    use_service(
        FakePaymentsAccountService(
            GoogleAdsException(None, None, failure, "request-1")
        )
    )

    with pytest.raises(ToolError, match="no access"):
        tool_module.list_payments_accounts("1234567890")


async def test_tool_is_mounted_read_only_in_the_customers_namespace():
    from ads_mcp.coordinator import mcp

    tool = await mcp.get_tool("customers_list_payments_accounts")

    assert tool is not None
    assert tool.annotations.read_only_hint is True
