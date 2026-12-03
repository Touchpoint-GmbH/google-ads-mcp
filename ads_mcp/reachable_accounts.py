"""The Google Ads accounts one user reaches, loaded lazily per manager."""

from __future__ import annotations

from collections.abc import Mapping
import logging

from google.ads.googleads.errors import GoogleAdsException

from ads_mcp.account_directory import AccountDirectory
import ads_mcp.utils as utils

logger = logging.getLogger(__name__)


class ReachableAccounts:
    """Directly accessible accounts plus, on demand, the accounts below them."""

    def __init__(
        self,
        directory: AccountDirectory,
        direct_ids: frozenset[str],
        loaded_at: float,
    ) -> None:
        self._directory = directory
        self._direct_ids = direct_ids
        self._loaded_at = loaded_at
        self._client_ids_by_manager: dict[str, frozenset[str]] = {}
        self._failures_by_manager: dict[str, str] = {}

    @classmethod
    def load(
        cls, directory: AccountDirectory, loaded_at: float
    ) -> ReachableAccounts:
        return cls(
            directory, directory.list_directly_accessible_ids(), loaded_at
        )

    @property
    def direct_ids(self) -> frozenset[str]:
        return self._direct_ids

    @property
    def loaded_at(self) -> float:
        return self._loaded_at

    @property
    def failures_by_manager(self) -> Mapping[str, str]:
        return self._failures_by_manager

    def is_reachable_through(self, manager_id: str, customer_id: str) -> bool:
        return customer_id == manager_id or customer_id in self._client_ids(
            manager_id
        )

    def _client_ids(self, manager_id: str) -> frozenset[str]:
        if manager_id not in self._client_ids_by_manager:
            self._client_ids_by_manager[manager_id] = self._load_client_ids(
                manager_id
            )
        return self._client_ids_by_manager[manager_id]

    def _load_client_ids(self, manager_id: str) -> frozenset[str]:
        # One unreadable hierarchy (test account, incomplete signup, ...) must
        # not block the accounts reachable through all other managers. The
        # failure is reported when a customer cannot be found at all.
        try:
            return self._directory.list_client_ids(manager_id)
        except GoogleAdsException as ex:
            error = utils.format_google_ads_error(ex)
            logger.warning(
                "account hierarchy below %s unreadable: %s", manager_id, error
            )
            self._failures_by_manager[manager_id] = error
            return frozenset()
