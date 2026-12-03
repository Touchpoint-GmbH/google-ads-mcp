import pytest

from ads_mcp.customer_id import parse_customer_id


@pytest.mark.parametrize(
    "value", ["1234567890", "123-456-7890", " 123 456 7890 ", 1234567890]
)
def test_accepts_ten_digits_in_any_notation(value):
    assert parse_customer_id(value) == "1234567890"


@pytest.mark.parametrize("value", ["", "MCC", "123456789", "12345678901"])
def test_rejects_anything_but_ten_digits(value):
    with pytest.raises(ValueError):
        parse_customer_id(value)
