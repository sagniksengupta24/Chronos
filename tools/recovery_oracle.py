"""Independent checkout reference interpreter including compound network faults.
No Rust calls or event-digest assumptions; same documented bounded event semantics.
"""
import heapq


def evaluate(s):
    model = s["model"]
    if model not in ("checkout/1", "checkout/2"):
        raise ValueError("checkout model required")
    attempts = 3 if model == "checkout/1" else 4
    faults = s["faults"]
    q = []
    seq = 0
    up = True
    epoch = 0
    seen = False
    acked = False
    count = 0
    events = 0
    last = None

    def push(ms, kind, attempt=0, generation=None, sender="root"):
        nonlocal seq
        seq += 1
        heapq.heappush(q, (ms, seq, kind, attempt, generation, sender))

    def send(ms, kind, attempt, sender):
        delay, copies = 0, []
        for f in faults:
            if f.get("kind_of_message") == kind and f.get("attempt") == attempt:
                if f["kind"] == "delay":
                    delay += f["extra_ms"]
                elif f["kind"] == "duplicate":
                    copies.append(f["after_ms"])
        push(ms + delay, kind, attempt, None, sender)
        for copy in copies:
            push(ms + delay + copy, kind, attempt, None, sender)

    for f in faults:
        if f["kind"] == "outage":
            push(f["start_ms"], "crash")
            push(f["end_ms"], "restart")
        elif f["kind"] not in ("drop_ack", "delay", "duplicate", "partition"):
            raise ValueError("unsupported independent oracle fault")
    push(0, "submit", 1)
    status, reason = "inconclusive", "unconfirmed"
    while q:
        ms, _, kind, attempt, gen, sender = heapq.heappop(q)
        if ms > s["horizon_ms"] or events >= s["max_events"]:
            reason = "horizon" if ms > s["horizon_ms"] else "event limit"
            break
        events += 1
        last = ms
        if kind == "crash":
            up = False
            epoch += 1
            if s["policy"] == "volatile":
                seen = False
        elif kind == "restart":
            up = True
        elif kind in ("submit", "timeout"):
            if not acked and (kind == "submit" or attempt < attempts):
                n = 1 if kind == "submit" else attempt + 1
                send(ms + 10, "receive", n, "client")
                push(ms + 40, "timeout", n, 0, "client")
        elif kind == "receive":
            blocked = any(f["kind"] == "partition" and f["from"] == sender and f["to"] == "worker" and f["start_ms"] <= ms < f["end_ms"] for f in faults)
            if up and not blocked:
                if not seen:
                    count += 1
                    seen = True
                push(ms + 5, "flush", attempt, epoch, "worker")
        elif kind == "flush":
            if up and gen == epoch and not any(f["kind"] == "drop_ack" and f["attempt"] == attempt for f in faults):
                send(ms + 5, "ack", attempt, "worker")
        elif kind == "ack":
            blocked = any(f["kind"] == "partition" and f["from"] == sender and f["to"] == "client" and f["start_ms"] <= ms < f["end_ms"] for f in faults)
            if not blocked:
                acked = True
        else:
            raise ValueError(kind)
        if count > 1:
            status, reason = "violation", "at_most_once"
            break
    else:
        if acked and count == 1:
            status, reason = "pass", "confirmed"
    return dict(status=status, reason=reason, events=events, last=last,
                state=dict(epoch=epoch, up=int(up), acked=int(acked), seen=int(seen),
                           debits=count, total=count * s["amount"]))
