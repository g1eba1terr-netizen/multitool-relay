"""OpenCode 2 Console Go windows via Relay's existing read-only CLI transport.

See anomalyco/opencode packages/{protocol/src/groups/usage,schema/src/usage-limits}.ts.
The local endpoint returns milliseconds, unlike the public Go usage API.
Never infer a provider allowance from Console budgets, prices or message counts.
"""

import time

_WINDOWS = (("rolling", "Go 5h", 300), ("weekly", "Go 7d", 10080),
            ("monthly", "Go monthly", None))


def read_quota(get=None):
    try:
        if get is None:
            from relay_sessions import api as get
        data = get("experimental/usage/limits")
    except Exception:
        return dict(quota=[], warning="opencode_unavailable")
    if data is None or (isinstance(data, dict) and data.get("go") is None
                        and isinstance(data.get("budgets"), list)):
        return dict(quota=[], warning="no_linked_plan")
    go = data.get("go") if isinstance(data, dict) else None
    windows = []
    now = time.time()
    for key, label, minutes in _WINDOWS:
        meter = go.get(key) if isinstance(go, dict) else None
        if not isinstance(meter, dict):
            continue
        spent, limited, reset = (meter.get(k) for k in ("percent", "limited", "resetsAt"))
        if not (type(spent) in (int, float) and 0 <= spent <= 100
                and type(limited) is bool and type(reset) in (int, float)
                and now * 1000 < reset <= 253402300799000):
            continue
        windows.append(dict(label=label, minutes=minutes, resets=int(reset // 1000),
                            remaining=0 if limited else 100 - spent))
    return dict(quota=windows, warning=None if windows else "opencode_unavailable")
