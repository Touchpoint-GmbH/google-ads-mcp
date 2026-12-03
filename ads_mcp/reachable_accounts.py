"""The Google Ads accounts one user reaches, loaded lazily per manager."""

from __future__ import annotations

from collections.abc import Callable, Mapping
import logging

from google.ads.googleads.errors import GoogleAdsException

from ads_mcp.account_directory import AccountDirectory
from ads_mcp.hierarchy_unreadable_error import HierarchyUnreadableError
import ads_mcp.utils as utils

HIERARCHY_RETRY_SECONDS = 60.0

logger = logging.getLogger(__name__)


class ReachableAccounts:
    """Directly accessible accounts plus, on demand, the accounts below them.

    A hierarchy that could not be read raises HierarchyUnreadableError and is
    read again once HIERARCHY_RETRY_SECONDS have passed.
    """

    def __init__(
        self,
        directory: AccountDirectory,
        clock: Callable[[], float],
        direct_ids: frozenset[str],
        loaded_at: float,
    ) -> None:
        self._directory = directory
        self._clock = clock
        self._direct_ids = direct_ids
        self._loaded_at = loaded_at
        self._client_ids_by_manager: dict[str, frozenset[str]] = {}
        self._failures_by_manager: dict[str, tuple[str, float]] = {}

    @classmethod
    def load(
        cls, directory: AccountDirectory, clock: Callable[[], float]
    ) -> ReachableAccounts:
        loaded_at = clock()
        return cls(
            directory,
            clock,
            directory.list_directly_accessible_ids(),
            loaded_at,
        )

    @property
    def direct_ids(self) -> frozenset[str]:
        return self._direct_ids

    @property
    def loaded_at(self) -> float:
        return self._loaded_at

    @property
    def failures_by_manager(self) -> Mapping[str, str]:
        return {
            manager_id: reason
            for manager_id, (reason, _) in self._failures_by_manager.items()
        }

    def is_reachable_through(self, manager_id: str, customer_id: str) -> bool:
        return customer_id == manager_id or customer_id in self._client_ids(
            manager_id
        )

    def _client_ids(self, manager_id: str) -> frozenset[str]:
        if manager_id in self._client_ids_by_manager:
            return self._client_ids_by_manager[manager_id]
        self._raise_recent_failure(manager_id)

        try:
            client_ids = self._directory.list_client_ids(manager_id)
        except GoogleAdsException as ex:
            reason = utils.format_google_ads_error(ex)
            logger.warning(
                "account hierarchy below %s unreadable: %s", manager_id, reason
            )
            self._failures_by_manager[manager_id] = (reason, self._clock())
            raise HierarchyUnreadableError(manager_id, reason) from ex

        self._failures_by_manager.pop(manager_id, None)
        self._client_ids_by_manager[manager_id] = client_ids
        return client_ids

    def _raise_recent_failure(self, manager_id: str) -> None:
        failure = self._failures_by_manager.get(manager_id)
        if failure is None:
            return
        reason, failed_at = failure
        if self._clock() - failed_at < HIERARCHY_RETRY_SECONDS:
            raise HierarchyUnreadableError(manager_id, reason)
