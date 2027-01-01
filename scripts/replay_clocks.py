"""Replay live Binance and Kraken time endpoints through Direct Mode."""
from pathlib import Path
import json
import re
import requests
from gltest.direct import VMContext, create_address, deploy_contract

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "contracts" / "dual_clock_time_gate.py"
BINANCE = "https://api.binance.com/api/v3/time"
KRAKEN = "https://api.kraken.com/0/public/Time"


def get(url):
    response = requests.get(url, timeout=20)
    response.raise_for_status()
    return response.content


b_body, k_body = get(BINANCE), get(KRAKEN)
live = json.loads(b_body)["serverTime"] // 1000
print("live unix time:", live)


def run(unlock_after, max_skew, seed):
    vm = VMContext()
    vm.check_pickling = True
    with vm.activate(), vm.prank(create_address(seed)):
        c = deploy_contract(CONTRACT, vm, unlock_after, max_skew)
        vm.clear_mocks()
        vm.mock_web("^" + re.escape(BINANCE) + "$", {"status": 200, "body": b_body})
        vm.mock_web("^" + re.escape(KRAKEN) + "$", {"status": 200, "body": k_body})
        receipt = c.attest_time()
        assert vm.run_validator() is True
        return json.loads(receipt)


first = run(1_700_000_000, 60, "clock-replay-owner")
assert first["decision"]["admitted"] is True and first["decision"]["reason"] == ""

second = run(live + 3600, 60, "clock-replay-future")
assert second["decision"]["admitted"] is False
assert second["decision"]["reason"] == "before_unlock"

receipts = [first, second]
out = ROOT / "evidence" / "replay_output.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(receipts, indent=2) + "\n", encoding="utf-8")
print(json.dumps(receipts, indent=2))
