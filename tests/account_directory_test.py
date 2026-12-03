from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from google.ads.googleads.v25.enums.types.customer_status import (
    CustomerStatusEnum,
)
from google.ads.googleads.v25.services.types.google_ads_service import (
    GoogleAdsRow,
)

from ads_mcp.account_directory import AccountDirectory
from ads_mcp.client_account import ClientAccount


@patch("ads_mcp.utils.get_googleads_service")
def test_directly_accessible_ids_drop_the_resource_prefix(mock_get_service):
    mock_get_service.return_value.list_accessible_customers.return_value = (
        SimpleNamespace(
            resource_names=["customers/1000000001", "customers/4000000004"]
        )
    )

    ids = AccountDirectory().list_directly_accessible_ids()

    assert ids == {"1000000001", "4000000004"}
    mock_get_service.assert_called_once_with("CustomerService")


def _client_row(customer_id, name, is_manager, status):
    row = GoogleAdsRow()
    row.customer_client.id = customer_id
    row.customer_client.descriptive_name = name
    row.customer_client.manager = is_manager
    row.customer_client.status = status
    return row


@patch("ads_mcp.utils.get_googleads_service")
def test_clients_are_read_with_the_manager_as_login(mock_get_service):
    status = CustomerStatusEnum.CustomerStatus
    service = MagicMock()
    service.search_stream.return_value = [
        SimpleNamespace(
            results=[
                _client_row(1000000001, "Touchpoint", True, status.ENABLED),
                _client_row(4000000004, "Client", False, status.SUSPENDED),
            ]
        )
    ]
    mock_get_service.return_value = service
    directory = AccountDirectory()

    clients = directory.list_clients("1000000001")

    assert clients == (
        ClientAccount("1000000001", "Touchpoint", True, "ENABLED"),
        ClientAccount("4000000004", "Client", False, "SUSPENDED"),
    )
    mock_get_service.assert_called_once_with(
        "GoogleAdsService", login_customer_id="1000000001"
    )
    query = service.search_stream.call_args.kwargs["query"]
    assert query.startswith("SELECT customer_client.id")
    assert "WHERE" not in query
    assert service.search_stream.call_args.kwargs["customer_id"] == (
        "1000000001"
    )
    assert directory.list_client_ids("1000000001") == {
        "1000000001",
        "4000000004",
    }
