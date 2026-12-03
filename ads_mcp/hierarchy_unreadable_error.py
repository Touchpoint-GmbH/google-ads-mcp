"""Raised when the account hierarchy below a manager cannot be read."""


class HierarchyUnreadableError(Exception):
    """The customer_client hierarchy of one account could not be read."""

    def __init__(self, manager_id: str, reason: str) -> None:
        super().__init__(
            f"The account hierarchy below {manager_id} could not be read: "
            f"{reason}"
        )
        self.manager_id = manager_id
