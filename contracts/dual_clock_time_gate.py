# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }
"""Conservative dual-clock time gate with derived-field validator equivalence."""
import json
import genlayer as gl
from genlayer import Address, u256
from genlayer.storage import TreeMap

MAX_BODY = 16_384
CLOCK_TOLERANCE = 5
DEFAULT_UNLOCK = 1_700_000_000
DEFAULT_SKEW = 60
FIELDS = ["unlock_after", "max_skew", "times", "consensus_time", "admitted", "reason"]
TIME_FIELDS = ["coinbase", "kraken"]


def dump(v) -> str:
    return json.dumps(v, sort_keys=True, separators=(",", ":"))


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key")
        result[k] = v
    return result


def read_json(url: str) -> dict:
    result = gl.nondet.web.get(url)
    data = result.body
    if result.status != 200 or not isinstance(data, bytes) or len(data) > MAX_BODY:
        raise ValueError("Clock source unavailable, non-200, or oversized")
    doc = json.loads(data, object_pairs_hook=unique)
    if not isinstance(doc, dict):
        raise ValueError("Invalid clock response")
    return doc


def unix_seconds(value, divisor: int, lower: int, upper: int) -> int:
    if type(value) is not int:
        raise ValueError("Malformed timestamp")
    seconds = value // divisor
    if not lower <= seconds <= upper:
        raise ValueError("Timestamp outside policy range")
    return seconds


def derive(times: dict, unlock_after: int, max_skew: int) -> dict:
    # Single source of truth for every policy-dependent verdict field.
    # consensus_time is the MINIMUM of the two independent clocks: the gate
    # never claims a time later than what both operators agree has passed.
    t1, t2 = times["coinbase"], times["kraken"]
    consensus = t1 if t1 <= t2 else t2
    reasons = []
    if abs(t1 - t2) > max_skew:
        reasons.append("clock_skew_exceeded")
    elif consensus < unlock_after:
        reasons.append("before_unlock")
    return {
        "unlock_after": unlock_after,
        "max_skew": max_skew,
        "times": {"coinbase": t1, "kraken": t2},
        "consensus_time": consensus,
        "admitted": len(reasons) == 0,
        "reason": reasons[0] if reasons else "",
    }


def observe(unlock_after: int, max_skew: int) -> str:
    c_doc = read_json("https://api.coinbase.com/v2/time")
    c_data = c_doc.get("data")
    k_doc = read_json("https://api.kraken.com/0/public/Time")
    k_error = k_doc.get("error")
    k_result = k_doc.get("result")
    if not isinstance(c_data, dict):
        raise ValueError("Coinbase time error")
    if not isinstance(k_error, list) or len(k_error) != 0 or not isinstance(k_result, dict):
        raise ValueError("Kraken time error")
    times = {
        "coinbase": unix_seconds(c_data.get("epoch"), 1, 1_000_000_000, 9_999_999_999),
        "kraken": unix_seconds(k_result.get("unixtime"), 1, 1_000_000_000, 9_999_999_999),
    }
    return dump(derive(times, unlock_after, max_skew))


def equivalent(expected: str, proposed: str, unlock_after: int, max_skew: int) -> bool:
    # Two-stage check. First, the proposed raw clock readings must be within
    # CLOCK_TOLERANCE of this validator's own reading. Second, EVERY derived
    # field is recomputed from the PROPOSED readings and policy; no tolerance
    # can hide a premature unlock or a clock-skew violation.
    try:
        own, prop = json.loads(expected), json.loads(proposed)
    except Exception:
        return False
    if not isinstance(own, dict) or not isinstance(prop, dict):
        return False
    if sorted(own.keys()) != sorted(FIELDS) or sorted(prop.keys()) != sorted(FIELDS):
        return False
    for key in ["unlock_after", "max_skew"]:
        if own[key] != prop[key] or own[key] != (unlock_after if key == "unlock_after" else max_skew):
            return False
    ot, pt = own["times"], prop["times"]
    if not isinstance(ot, dict) or not isinstance(pt, dict):
        return False
    if sorted(ot.keys()) != sorted(TIME_FIELDS) or sorted(pt.keys()) != sorted(TIME_FIELDS):
        return False
    for name in TIME_FIELDS:
        if type(ot[name]) is not int or type(pt[name]) is not int:
            return False
        if abs(ot[name] - pt[name]) > CLOCK_TOLERANCE:
            return False
    recomputed = derive({"coinbase": pt["coinbase"], "kraken": pt["kraken"]}, unlock_after, max_skew)
    for key in ["times", "consensus_time", "admitted", "reason"]:
        if prop[key] != recomputed[key]:
            return False
    return True


class DualClockTimeGate(gl.contract.Contract):
    owner: Address
    unlock_after: u256
    max_skew: u256
    active_receipt: str
    attempts: u256
    checkpoints: TreeMap[u256, str]

    def __init__(self, unlock_after: u256 = DEFAULT_UNLOCK, max_skew: u256 = DEFAULT_SKEW):
        unlock = DEFAULT_UNLOCK if unlock_after == "" or int(unlock_after) == 0 else int(unlock_after)
        skew = DEFAULT_SKEW if max_skew == "" or int(max_skew) == 0 else int(max_skew)
        if not 1_000_000_000 <= unlock <= 9_999_999_999:
            raise ValueError("Unlock time outside policy range")
        if not 1 <= skew <= 3600:
            raise ValueError("Skew limit must be between 1 and 3600 seconds")
        self.owner = gl.message.sender_address
        self.unlock_after = u256(unlock)
        self.max_skew = u256(skew)
        self.active_receipt = ""
        self.attempts = u256(0)

    @gl.public.view
    def policy(self) -> str:
        return dump({
            "unlock_after": int(self.unlock_after), "max_skew": int(self.max_skew),
            "owner": str(self.owner),
        })

    @gl.public.view
    def unlocked(self) -> bool:
        return self.active_receipt != ""

    @gl.public.view
    def current(self) -> str:
        return self.active_receipt

    @gl.public.view
    def checkpoint(self, number: u256) -> str:
        return self.checkpoints.get(number, "")

    @gl.public.write
    def attest_time(self) -> str:
        if gl.message.sender_address != self.owner:
            raise ValueError("Only the owner may attest a time checkpoint")
        unlock = int(self.unlock_after)
        skew = int(self.max_skew)

        def observe_fn():
            return observe(unlock, skew)

        def validate(proposed: gl.vm.Result) -> bool:
            if not isinstance(proposed, gl.vm.Return) or type(proposed.calldata) is not str:
                return False
            try:
                return equivalent(observe_fn(), proposed.calldata, unlock, skew)
            except Exception:
                return False

        decision = json.loads(gl.vm.run_nondet(observe_fn, validate))
        number = u256(int(self.attempts) + 1)
        receipt = dump({"number": int(number), "decision": decision})
        self.checkpoints[number] = receipt
        self.attempts = number
        if decision["admitted"]:
            self.active_receipt = receipt
        return receipt
