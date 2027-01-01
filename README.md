# Dual-Clock Time Gate

A standalone GenLayer Intelligent Contract that records an **unlock checkpoint** only when two independently operated public time APIs agree within a policy skew limit and their **conservative minimum time** has reached an owner-set unlock timestamp. It is a reusable time-attestation primitive for cliffs, vesting, timelocks and scheduled release activation.

## Why this exists

A single clock API can lag, jump, or be manipulated. This contract uses two independent exchange time services (Binance and Kraken) and takes `min(binance, kraken)` as `consensus_time`, so the gate never claims a time later than what both operators agree has passed. A disagreement beyond `max_skew` is recorded as `clock_skew_exceeded` rather than being averaged away.

## GenLayer consensus

At deployment the owner sets `unlock_after` (Unix seconds) and `max_skew` (1–3600 s). `attest_time()` fetches Coinbase's `/v2/time` (`data.epoch` seconds) and Kraken's `/0/public/Time` (`result.unixtime` seconds), bounds each response at 16 KB, and rejects duplicate JSON keys or API error payloads. Both endpoints are unauthenticated public JSON and are reachable from GenLayer validator infrastructure; Binance's time endpoint was avoided because its geofencing returns non-200 to some validator regions.

Validators independently re-query both clocks in a **two-stage equivalence check**:

1. The proposed raw readings must be within 5 seconds of the validator's own readings.
2. **Every policy-dependent field (`consensus_time`, `admitted`, `reason`) is recomputed from the proposed readings and policy** via the same `derive()` function the leader uses, and must match the proposal exactly.

Tolerance only absorbs honest sub-5-second request delay; it can never unlock before `unlock_after` or hide excessive clock skew.

## State and calls

| Call | Result |
| --- | --- |
| `policy()` | Immutable owner, unlock timestamp and skew limit |
| `unlocked()` | True once an admitted checkpoint exists |
| `attest_time()` | Owner-only; records a complete two-clock verdict |
| `current()` | Latest admitted receipt, or empty string |
| `checkpoint(number)` | An exact historic receipt, or empty string |

Admission is separate from activation: `before_unlock` and `clock_skew_exceeded` are auditable receipts that never set `unlocked()`. Unavailable, non-200, oversized, duplicate-key or malformed sources revert atomically with no receipt.

## Verdict shape

```json
{
  "unlock_after": 1700000000,
  "max_skew": 60,
  "times": {"binance": 1798797579, "kraken": 1798797580},
  "consensus_time": 1798797579,
  "admitted": true,
  "reason": ""
}
```

## Scope and bounds

This is a wall-clock agreement primitive, **not** a cryptographic time source, a NTP implementation, or a legal timestamp. It trusts two public API operators (Coinbase and Kraken) and bounds responses at 16 KB, unix seconds to `[1e9, 9.999999999e9]`, and skew to 3600 s. An unavailable source causes an atomic rollback with no receipt; retry in a later consensus round. Empty or zero constructor arguments select the documented example policy (`unlock_after: 1700000000`, `max_skew: 60`), so a bare Studio deploy works.

## Reproduce (no wallet required)

```
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:GENVM_VERSION="v0.6.0-rc19"; .\.venv\Scripts\python.exe -m pytest -q
$env:GENVM_VERSION="v0.6.0-rc19"; .\.venv\Scripts\python.exe scripts/replay_clocks.py
```

On macOS/Linux use `python3.12 -m venv .venv`, `source .venv/bin/activate` and normal shell exports.

The replay downloads live Coinbase and Kraken time over HTTPS and feeds them through the same Direct Mode contract and captured validators: the default policy admits, while a policy set one hour in the future records `before_unlock`. Validators agree on both. Output goes to `evidence/replay_output.json`.

## Layout

- `contracts/dual_clock_time_gate.py` — the Intelligent Contract
- `tests/test_gate.py` — Direct Mode suite (26 tests)
- `scripts/replay_clocks.py` — live two-clock replay with no wallet
- `evidence/` — local verification and replay output
- `verification.json` — machine-readable verification record
- `DEPLOY.md` — Studio constructor arguments

[Coinbase API](https://docs.cdp.coinbase.com/coinbase-app/docs/reference/v2-get-current-time) · [Kraken API](https://docs.kraken.com/api/docs/rest-api/get-server-time/) · [GenLayer Direct Mode](https://docs.genlayer.com/api-references/genlayer-test/direct)
