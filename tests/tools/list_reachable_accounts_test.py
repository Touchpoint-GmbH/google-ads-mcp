from types import SimpleNamespace

from fastmcp.exceptions import ToolError
from google.ads.googleads.errors import GoogleAdsException
import pytest

from ads_mcp.client_account import ClientAccount
from ads_mcp.tools import list_reachable_accounts as tool_module

TOUCHPOINT_MCC = ClientAccount("1000000001", "Touchpoint MCC", True, "ENABLED")
OTHER_MCC = ClientAccount("2000000002", "Other MCC", True, "ENABLED")
SUB_MCC = ClientAccount("3000000003", "Sub MCC", True, "ENABLED")
SHARED_CLIENT = ClientAccount("4000000004", "Shop", False, "ENABLED")
DIRECT_CLIENT = ClientAccount("5000000005", "Agency Site", False, "SUSPENDED")


def _google_ads_exception(message):
    failure = SimpleNamespace(errors=[SimpleNamespace(message=message)])
    return GoogleAdsException(None, None, failure, "request-1")


class FakeDirectory:
    def __init__(self, clients_by_root, listing_error=None):
        self.clients_by_root = clients_by_root
        self.listing_error = listing_error

    def list_directly_accessible_ids(self):
        if self.listing_error is not None:
            raise self.listing_error
        return frozenset(self.clients_by_root)

    def list_clients(self, root_id):
        clients = self.clients_by_root[root_id]
        if isinstance(clients, Exception):
            raise clients
        return clients


@pytest.fixture
def use_directory(monkeypatch):
    def install(directory):
        monkeypatch.setattr(tool_module, "AccountDirectory", lambda: directory)

    return install


def test_accounts_from_all_hierarchies_are_merged_and_sorted_by_name(
    use_directory,
):
    use_directory(
        FakeDirectory(
            {
                TOUCHPOINT_MCC.customer_id: (
                    TOUCHPOINT_MCC,
                    SUB_MCC,
                    SHARED_CLIENT,
                ),
                OTHER_MCC.customer_id: (OTHER_MCC, SHARED_CLIENT),
                DIRECT_CLIENT.customer_id: (DIRECT_CLIENT,),
            }
        )
    )

    result = tool_module.list_reachable_accounts()

    assert result["unreadable"] == []
    assert [a["name"] for a in result["accounts"]] == [
        "Agency Site",
        "Other MCC",
        "Shop",
        "Sub MCC",
        "Touchpoint MCC",
    ]
    shop = next(a for a in result["accounts"] if a["name"] == "Shop")
    assert shop == {
        "customer_id": SHARED_CLIENT.customer_id,
        "name": "Shop",
        "is_manager": False,
        "status": "ENABLED",
        "reachable_through": [
            TOUCHPOINT_MCC.customer_id,
            OTHER_MCC.customer_id,
        ],
    }
    direct = next(a for a in result["accounts"] if a["name"] == "Agency Site")
    assert direct["reachable_through"] == [DIRECT_CLIENT.customer_id]


def test_unreadable_hierarchy_is_reported_and_others_are_listed(
    use_directory,
):
    use_directory(
        FakeDirectory(
            {
                TOUCHPOINT_MCC.customer_id: _google_ads_exception("no access"),
                OTHER_MCC.customer_id: (OTHER_MCC,),
            }
        )
    )

    result = tool_module.list_reachable_accounts()

    assert [a["customer_id"] for a in result["accounts"]] == [
        OTHER_MCC.customer_id
    ]
    assert result["unreadable"][0]["customer_id"] == (
        TOUCHPOINT_MCC.customer_id
    )
    assert "no access" in result["unreadable"][0]["error"]


def test_hierarchy_without_own_entry_is_reported(use_directory):
    use_directory(FakeDirectory({TOUCHPOINT_MCC.customer_id: (SHARED_CLIENT,)}))

    result = tool_module.list_reachable_accounts()

    assert result["accounts"] == []
    assert result["unreadable"][0]["customer_id"] == (
        TOUCHPOINT_MCC.customer_id
    )


def _two_hierarchies():
    return FakeDirectory(
        {
            TOUCHPOINT_MCC.customer_id: (
                TOUCHPOINT_MCC,
                SUB_MCC,
                SHARED_CLIENT,
            ),
            OTHER_MCC.customer_id: (OTHER_MCC,),
        }
    )


def test_name_filter_ignores_case(use_directory):
    use_directory(_two_hierarchies())

    result = tool_module.list_reachable_accounts(name_contains="mcc")

    assert [a["name"] for a in result["accounts"]] == [
        "Other MCC",
        "Sub MCC",
        "Touchpoint MCC",
    ]


def test_too_many_accounts_fail_with_a_request_to_filter(
    use_directory, monkeypatch
):
    use_directory(_two_hierarchies())
    monkeypatch.setattr(tool_module, "_MAX_ACCOUNTS", 3)

    with pytest.raises(ToolError, match="4 accounts match.*name_contains"):
        tool_module.list_reachable_accounts()


def test_listing_failure_raises_tool_error(use_directory):
    use_directory(
        FakeDirectory({}, listing_error=_google_ads_exception("not ads user"))
    )

    with pytest.raises(ToolError, match="not ads user"):
        tool_module.list_reachable_accounts()


async def test_tool_is_mounted_read_only_in_the_customers_namespace():
    from ads_mcp.coordinator import mcp

    tool = await mcp.get_tool("customers_list_reachable_accounts")

    assert tool is not None
    assert tool.annotations.read_only_hint is True
