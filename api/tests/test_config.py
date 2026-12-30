import pytest

from parcelmend.config import Settings

DIRECT = "postgresql://u:p-pooler@ep-calm-sun-1.c-2.us-east-1.aws.neon.tech/neondb?sslmode=require"
POOLED = DIRECT.replace("ep-calm-sun-1", "ep-calm-sun-1-pooler")


@pytest.mark.parametrize(
    "pasted", [DIRECT, POOLED, f"psql '{POOLED}'", f" {POOLED.replace('postgresql', 'postgres')}\n"]
)
def test_a_pasted_neon_address_becomes_the_direct_one(pasted):
    assert Settings(database_url=pasted).database_url == DIRECT


def test_other_addresses_are_left_alone():
    url = "postgresql://a:b@db-pooler.example.com:5432/x"
    assert Settings(database_url=url).database_url == url
