"""Validation of Google Ads customer IDs passed by callers or configuration."""

import ads_mcp.utils as utils

_CUSTOMER_ID_LENGTH = 10


def parse_customer_id(value: str | int) -> str:
    """Returns the 10-digit form of a customer ID such as '123-456-7890'."""
    digits = utils.clean_customer_id(value)
    if len(digits) != _CUSTOMER_ID_LENGTH:
        raise ValueError(f"'{value}' is not a 10-digit Google Ads customer ID.")
    return digits
