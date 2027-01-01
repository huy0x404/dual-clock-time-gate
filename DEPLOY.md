# Studio deployment — constructor arguments

`__init__(unlock_after: u256, max_skew: u256)`

| Position | Field | Example | Rule |
| --- | --- | --- | --- |
| 0 | `unlock_after` | `1700000000` | Unix seconds in `[1000000000, 9999999999]` |
| 1 | `max_skew` | `60` | integer 1–3600 seconds |

Empty or zero arguments select the documented defaults (`1700000000`, `60`), so a bare Studio deploy works.

Explicit deployment input:

```json
{"args":[1700000000,60]}
```

If the dialog asks for raw calldata, paste:

```
DgRhcmdzFYGQ/tQy4QM=
```

Keep `fee_value`, `salt_nonce`, `user_value` and `valid_until` as they are. After finalization check **GenVM Result: SUCCESS** — `FINALIZED` plus `Accepted` can still mean the validators agreed on an execution error.

## After deployment

1. Call `policy()` and confirm `unlock_after`, `max_skew` and the owner address.
2. Call `attest_time()` from the owner wallet. With the default past unlock timestamp expect `admitted: true`, `reason: ""`, and `unlocked()` returning `true`.
3. Deploy a second instance with `unlock_after` one hour ahead of current Unix time and call `attest_time()` — expect `admitted: false`, `reason: "before_unlock"`, `unlocked()` still `false`.
4. Send the deployment and attestation hashes back to record on-chain evidence.
