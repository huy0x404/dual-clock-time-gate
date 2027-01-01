# Local verification — Dual-Clock Time Gate

Date: 1 January 2027. No wallet was used; all checks ran locally in GenLayer Direct Mode.

## Environment

- Python 3.12.10, `genlayer-test==0.30.2`, `genlayer-py==0.19.2`, `cloudpickle==3.1.3`
- `GENVM_VERSION=v0.6.0-rc19`
- Contract source SHA-256: `d6ddf54c896087749cca5200ed88516c724adc341e9374a4b768f5f822a3f223`

## Tests

`python -m pytest -q` → **26 passed, 0 failed**.

Coverage includes:

- conservative `min()` consensus time and admission after `unlock_after`;
- auditable `before_unlock` and `clock_skew_exceeded` verdicts with no activation;
- two-stage validator equivalence: accepts sub-5-second drift, recomputes `consensus_time`, `admitted` and `reason` from the **proposed** raw readings, and rejects premature unlock, forged derived fields, forged raw times, and large clock drift;
- upstream failures that revert atomically: non-200 on each source, invalid JSON, duplicate JSON keys, Kraken error payload, non-integer millisecond/second values, out-of-range timestamps, oversized responses;
- owner-only attestation, monotone numbered receipts, default constructor arguments, and invalid policy bounds.

The contract was loaded and executed by GenVM v0.6.0-rc19 during every test; no AST-level restriction was encountered.

## Live replay

`python scripts/replay_clocks.py` fetched live time from Binance and Kraken over HTTPS and replayed both through the same contract and captured validators. Validators agreed on both runs; observed skew was **1 second**.

1. Default policy (`unlock_after: 1700000000`, `max_skew: 60`): `admitted: true`, `consensus_time: 1798797579`, `unlocked()` true.
2. Policy one hour in the future (`unlock_after: 1798801179`): `admitted: false`, `reason: "before_unlock"`, no active checkpoint.

Full output: `evidence/replay_output.json`; summary: `verification.json`.

## Studio Dev status

This build has **not** been deployed to Studio Dev because no wallet was available during verification. On-chain transaction hashes should be appended here after deployment under Full Consensus. Constructor arguments are in `DEPLOY.md`.
