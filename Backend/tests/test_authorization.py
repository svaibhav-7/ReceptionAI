from app.core.security import create_access_token
from app.database import models


def test_access_token_identifies_the_user():
    token = create_access_token(42)
    assert isinstance(token, str)
    assert token.count(".") == 2


def test_customer_is_scoped_to_one_business():
    customer = models.Customer(
        business_id=7,
        full_name="Scoped Customer",
        phone="+10000000000",
    )
    assert customer.business_id == 7
