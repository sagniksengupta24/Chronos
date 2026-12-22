"""Executable checkout specification. Python 3.10+, no network or packages."""
import copy, heapq, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def simulate(s):
    # Trusted teaching fixture only. Production validation is specified in docs.
    q, rows, serial = [], [], 0
    up, epoch, seen, acked, count = True, 0, False, False, 0
    drops = {}
    def push(t, kind, attempt=0, generation=0, parent=None, fault=None):
        nonlocal serial
        serial += 1
        heapq.heappush(q, (t, serial, kind, attempt, generation, parent, fault))
    for f in s['faults']:
        if f['kind'] == 'outage':
            push(f['start_ms'], 'crash', fault=f['id'])
            push(f['end_ms'], 'restart', fault=f['id'])
        elif f['kind'] == 'drop_ack':
            drops[f['attempt']] = f['id']
        else:
            raise ValueError('unknown fault')
    push(0, 'submit', 1)
    while q:
        t, seq, kind, attempt, generation, parent, fault = heapq.heappop(q)
        if t > s['horizon_ms'] or len(rows) >= s['max_events']:
            return dict(status='inconclusive', events=rows)
        def send(delay, name, a=attempt):
            push(t+delay, name, a, epoch, seq)
        outcome = kind
        if kind == 'crash':
            up, epoch = False, epoch+1
            if s['policy'] == 'volatile':
                seen = False
            outcome = 'worker offline'
        elif kind == 'restart':
            up = True
            outcome = 'worker online'
        elif kind == 'submit':
            send(10, 'receive')
            send(40, 'timeout')
            outcome = 'request sent'
        elif kind == 'receive':
            if not up:
                outcome = 'request dropped'
            else:
                if not seen:
                    count += 1
                    seen = True
                    outcome = 'debit committed'
                else:
                    outcome = 'duplicate suppressed'
                send(5, 'flush')
        elif kind == 'flush':
            if generation != epoch or not up:
                outcome = 'stale reply cancelled'
            elif attempt in drops:
                fault = drops[attempt]
                outcome = 'ack dropped'
            else:
                send(5, 'ack')
                outcome = 'reply sent'
        elif kind == 'ack':
            acked = True
            outcome = 'client confirmed'
        elif kind == 'timeout':
            if acked:
                outcome = 'timer ignored'
            elif attempt < 3:
                send(10, 'receive', attempt+1)
                send(40, 'timeout', attempt+1)
                outcome = 'retry sent'
            else:
                outcome = 'attempts exhausted'
        rows.append(dict(id=seq, parent=parent, ms=t, event=kind, attempt=attempt,
                         fault=fault, outcome=outcome, up=up, epoch=epoch,
                         seen=seen, acked=acked, debits=count, total=count*s['amount']))
        if count > 1:
            return dict(status='violation', invariant='at_most_once', key=s['request_id'], events=rows)
    return dict(status='pass' if acked and count == 1 else 'inconclusive', events=rows)

def reduce_faults(s):
    original = simulate(s)
    if original['status'] != 'violation':
        raise ValueError('expected failing input')
    best = copy.deepcopy(s)
    for f in s['faults']:
        trial = dict(best, faults=[x for x in best['faults'] if x != f])
        r = simulate(trial)
        if (r['status'], r.get('invariant'), r.get('key')) == ('violation',original['invariant'],original['key']):
            best = trial
    return best

def examples():
    s = json.loads((ROOT/'examples/retry.json').read_text())
    m = reduce_faults(s)
    return {k:simulate(v) for k,v in [('original',s), ('minimal',m),
             ('fixed',dict(m,policy='durable')), ('clean',dict(s,faults=[]))]}
if __name__ == '__main__':
    if len(sys.argv)>1:
        print(json.dumps(simulate(json.loads(Path(sys.argv[1]).read_text())), indent=2))
    else:
        for name, result in examples().items():
            last=result['events'][-1]
            print(name,result['status'],last['ms'],last['debits'])
