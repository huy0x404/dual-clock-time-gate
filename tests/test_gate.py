from pathlib import Path
import json
import re
import pytest
from gltest.direct import VMContext, create_address, deploy_contract

SRC = Path(__file__).resolve().parents[1] / "contracts" / "dual_clock_time_gate.py"
OWNER = create_address("clock-owner")
OTHER = create_address("clock-other")
TS = 1_798_797_478


def dump(v) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"))


def fixture(t1=TS, t2=TS + 3):
    coinbase = {"data": {"iso": "2027-01-01T09:57:58Z", "epoch": t1}}
    kraken = {"error": [], "result": {"unixtime": t2, "rfc1123": "Fri, 01 Jan 27 09:57:58 +0000"}}
    return coinbase, kraken


def urls():
    return "https://api.coinbase.com/v2/time", "https://api.kraken.com/0/public/Time"


def feed(vm, binance, kraken, b_status=200, k_status=200):
    vm.clear_mocks()
    b_url, k_url = urls()
    vm.mock_web("^" + re.escape(b_url) + "$", {"status": b_status, "body": dump(binance)})
    vm.mock_web("^" + re.escape(k_url) + "$", {"status": k_status, "body": dump(kraken)})


@pytest.fixture
def node():
    vm = VMContext()
    vm.check_pickling = True
    with vm.activate(), vm.prank(OWNER):
        yield vm, deploy_contract(SRC, vm, TS - 100, 60)


def test_admitted_after_unlock_and_conservative_consensus(node):
    vm, c = node
    feed(vm, *fixture())
    first = c.attest_time()
    d = json.loads(first)["decision"]
    assert d["admitted"] is True and d["reason"] == ""
    assert d["consensus_time"] == TS
    assert d["times"] == {"coinbase": TS, "kraken": TS + 3}
    assert c.unlocked() is True and c.current() == first
    assert c.checkpoint(1) == first
    assert vm.run_validator() is True


def test_before_unlock_is_auditable():
    vm = VMContext()
    vm.check_pickling = True
    with vm.activate(), vm.prank(OWNER):
        c = deploy_contract(SRC, vm, TS + 10, 60)
        feed(vm, *fixture())
        d = json.loads(c.attest_time())["decision"]
        assert d["admitted"] is False and d["reason"] == "before_unlock"
        assert c.unlocked() is False and c.current() == ""
        assert vm.run_validator() is True


def test_clock_skew_exceeded_blocks_unlock():
    vm = VMContext()
    vm.check_pickling = True
    with vm.activate(), vm.prank(OWNER):
        c = deploy_contract(SRC, vm, TS - 100, 10)
        feed(vm, *fixture(t1=TS, t2=TS + 50))
        d = json.loads(c.attest_time())["decision"]
        assert d["admitted"] is False and d["reason"] == "clock_skew_exceeded"
        assert c.unlocked() is False
        assert vm.run_validator() is True


def test_validator_tolerates_small_clock_drift(node):
    vm, c = node
    feed(vm, *fixture(t1=TS, t2=TS + 3))
    first = json.loads(c.attest_time())["decision"]
    feed(vm, *fixture(t1=TS + 2, t2=TS + 5))
    assert vm.run_validator(leader_result=dump(first)) is True


def test_validator_rejects_large_clock_drift(node):
    vm, c = node
    feed(vm, *fixture())
    first = json.loads(c.attest_time())["decision"]
    feed(vm, *fixture(t1=TS + 30, t2=TS + 33))
    assert vm.run_validator(leader_result=dump(first)) is False


def test_validator_recomputes_admission_from_proposed_times():
    # unlock_after = TS + 1. Validator sees TS / TS+3, so the proposed raw
    # times' conservative minimum (TS) is before unlock. Claiming admitted
    # must fail even though the readings are within clock tolerance.
    vm = VMContext()
    vm.check_pickling = True
    with vm.activate(), vm.prank(OWNER):
        c = deploy_contract(SRC, vm, TS + 1, 60)
        feed(vm, *fixture(t1=TS, t2=TS + 3))
        c.attest_time()
        forged = {
            "unlock_after": TS + 1, "max_skew": 60,
            "times": {"coinbase": TS, "kraken": TS + 3},
            "consensus_time": TS, "admitted": True, "reason": "",
        }
        assert vm.run_validator(leader_result=dump(forged)) is False


@pytest.mark.parametrize("field,value", [
    ("admitted", False),
    ("reason", "before_unlock"),
    ("consensus_time", TS + 100),
    ("unlock_after", TS),
    ("max_skew", 120),
])
def test_validator_rejects_forged_derived_fields(node, field, value):
    vm, c = node
    feed(vm, *fixture())
    first = json.loads(c.attest_time())["decision"]
    bad = json.loads(dump(first))
    bad[field] = value
    assert vm.run_validator(leader_result=dump(bad)) is False


@pytest.mark.parametrize("source", ["coinbase", "kraken"])
def test_validator_rejects_forged_raw_times(node, source):
    vm, c = node
    feed(vm, *fixture())
    first = json.loads(c.attest_time())["decision"]
    bad = json.loads(dump(first))
    bad["times"][source] += 50
    bad["consensus_time"] = min(bad["times"].values())
    assert vm.run_validator(leader_result=dump(bad)) is False


@pytest.mark.parametrize("bad", ["c_500", "k_500", "bad_json", "duplicate_key", "kraken_error", "bad_epoch", "bad_unixtime", "oversized"])
def test_bad_source_reverts_without_receipt(node, bad):
    vm, c = node
    coinbase, kraken = fixture()
    c_status, k_status = 200, 200
    body_c = None
    if bad == "bad_json":
        body_c = "{broken"
    if bad == "duplicate_key":
        body_c = '{"data":{"epoch":' + str(TS) + ',"epoch":0}}'
    if bad == "kraken_error":
        kraken = {"error": ["EGeneral:Invalid arguments"], "result": None}
    if bad == "bad_epoch":
        coinbase = {"data": {"epoch": "not an int"}}
    if bad == "bad_unixtime":
        kraken = {"error": [], "result": {"unixtime": 12}}
    if bad == "oversized":
        kraken = {"error": [], "result": {"unixtime": TS, "pad": "x" * 16_385}}
    feed(vm, coinbase, kraken,
         b_status=500 if bad == "c_500" else c_status,
         k_status=500 if bad == "k_500" else k_status)
    if body_c is not None:
        c_url, k_url = urls()
        vm.clear_mocks()
        vm.mock_web("^" + re.escape(c_url) + "$", {"status": 200, "body": body_c})
        vm.mock_web("^" + re.escape(k_url) + "$", {"status": 200, "body": dump(kraken)})
    with vm.expect_revert():
        c.attest_time()
    assert c.unlocked() is False and c.checkpoint(1) == ""


def test_owner_only_and_monotonic_receipts(node):
    vm, c = node
    with vm.prank(OTHER), vm.expect_revert("Only the owner"):
        c.attest_time()
    feed(vm, *fixture())
    first = c.attest_time()
    second = c.attest_time()
    assert first != second and json.loads(second)["number"] == 2
    assert c.current() == second and c.checkpoint(1) == first


def test_empty_deploy_args_use_default_policy():
    vm = VMContext()
    vm.check_pickling = True
    owner = create_address("clock-default-owner")
    with vm.activate(), vm.prank(owner):
        c = deploy_contract(SRC, vm, "", "")
        policy = json.loads(c.policy())
        assert policy["unlock_after"] == 1_700_000_000 and policy["max_skew"] == 60
        feed(vm, *fixture())
        assert json.loads(c.attest_time())["decision"]["admitted"] is True


def test_no_deploy_args_use_default_policy():
    vm = VMContext()
    vm.check_pickling = True
    owner = create_address("clock-noargs-owner")
    with vm.activate(), vm.prank(owner):
        c = deploy_contract(SRC, vm)
        feed(vm, *fixture())
        assert json.loads(c.attest_time())["decision"]["admitted"] is True


@pytest.mark.parametrize("unlock,skew", [(999_999_999, 60), (1_700_000_000, 3601)])
def test_invalid_policy_reverts(unlock, skew):
    vm = VMContext()
    vm.check_pickling = True
    with vm.activate(), vm.prank(OWNER):
        with vm.expect_revert():
            deploy_contract(SRC, vm, unlock, skew)
