"""An account in a manager's hierarchy, as Google Ads reports it."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ClientAccount:
    """One customer_client row; a hierarchy includes its own root."""

    customer_id: str
    name: str
    is_manager: bool
    status: str
