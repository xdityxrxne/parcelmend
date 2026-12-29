import pytest

from parcelmend import rag


@pytest.mark.parametrize(
    "query,expected",
    [
        ("parcel is late, delivery fee back", "shipping#2"),
        ("no carrier scan for 12 days, lost parcel", "shipping#3"),
        ("tracking says delivered but I did not receive it", "shipping#4"),
        ("item arrived broken, report damage", "damaged-items#1"),
        ("return something because I changed my mind", "returns#1"),
        ("final sale return", "returns#3"),
        ("cancel my order before it ships", "cancellations#1"),
        ("refund a gift card", "gift-cards#1"),
        ("stopped working after six months warranty", "warranty#1"),
        ("how long until the refund appears on my statement", "refunds#2"),
        ("change the delivery address", "cancellations#3"),
        ("can I have a discount code", "refunds#4"),
        ("How long does it take for a refund to show up on my card?", "refunds#2"),
        ("What does your warranty cover?", "warranty#1"),
    ],
)
async def test_expected_section_is_retrieved(query, expected):
    assert expected in [p.id for p in await rag.search(query)][:3]


async def test_odd_queries_do_not_break_search():
    for q in ("the of and", "'; drop table --", "!!!", "ünïcödé 🎁"):
        assert len(await rag.search(q)) <= 4
