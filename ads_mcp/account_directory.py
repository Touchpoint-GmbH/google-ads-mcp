"""Reads which Google Ads accounts the calling user can reach."""

from ads_mcp.client_account import ClientAccount
import ads_mcp.utils as utils

_CLIENTS_QUERY = (
    "SELECT customer_client.id, customer_client.descriptive_name, "
    "customer_client.manager, customer_client.status FROM customer_client"
)


class AccountDirectory:
    """Lists accounts with the credentials of the current request."""

    def list_directly_accessible_ids(self) -> frozenset[str]:
        service = utils.get_googleads_service("CustomerService")
        response = service.list_accessible_customers()
        return frozenset(
            resource_name.removeprefix("customers/")
            for resource_name in response.resource_names
        )

    def list_client_ids(self, manager_id: str) -> frozenset[str]:
        return frozenset(
            client.customer_id for client in self.list_clients(manager_id)
        )

    def list_clients(self, manager_id: str) -> tuple[ClientAccount, ...]:
        """Returns ``manager_id`` itself and every account below it."""
        service = utils.get_googleads_service(
            "GoogleAdsService", login_customer_id=manager_id
        )
        stream = service.search_stream(
            customer_id=manager_id, query=_CLIENTS_QUERY
        )
        return tuple(
            ClientAccount(
                customer_id=str(row.customer_client.id),
                name=row.customer_client.descriptive_name,
                is_manager=row.customer_client.manager,
                status=row.customer_client.status.name,
            )
            for batch in stream
            for row in batch.results
        )
