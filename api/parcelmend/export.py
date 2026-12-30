"""Copy what the website shows without the API: scenarios, recordings and evaluation results.

    python -m parcelmend.export

The site then works at once while a sleeping server wakes up. A test fails if the copies are out of date.
"""

import json
from pathlib import Path
from typing import Any

from . import replay
from .seed import CUSTOMERS, ORDERS, SCENARIOS

SITE_DATA = Path(__file__).parents[2] / "web" / "public" / "data"
RESULTS = Path(__file__).parent / "evals" / "results"


def reports() -> list[dict[str, Any]]:
    """What the Results page shows. AI engines come first, then the baseline, then the hostile test."""
    found = [json.loads(p.read_text()) for p in RESULTS.glob("*.json")]
    for r in found:
        misses = [c for c in r["cases"] if not c["resolved_correctly"] and "Hostile" not in r["engine"]]
        r["misses"] = [{k: c[k] for k in ("id", "split", "message", "problems")} for c in misses]
        del r["cases"]
    return sorted(found, key=lambda r: (not r["uses_ai"], "Hostile" in r["engine"], r["engine"]))


def files() -> dict[str, Any]:
    shop = {
        "scenarios": SCENARIOS,
        "waiting_approvals": 0,
        "customers": [
            {"id": cid, "name": name,
             "orders": [{"order_no": o.order_no, "status": o.status, "items": [i.name for i in o.items]}
                        for o in sorted(ORDERS, key=lambda o: o.order_no) if o.customer == cid]}
            for cid, name, _ in sorted(CUSTOMERS, key=lambda c: c[1])
        ],
    }  # fmt: skip
    recordings = {f"replays/{s['id']}.json": replay.load(s["id"]) for s in SCENARIOS}
    return {"shop.json": shop, "results.json": reports(), **recordings}


def main() -> None:
    (SITE_DATA / "replays").mkdir(parents=True, exist_ok=True)
    for name, content in files().items():
        (SITE_DATA / name).write_text(json.dumps(content) + "\n")


if __name__ == "__main__":
    main()
