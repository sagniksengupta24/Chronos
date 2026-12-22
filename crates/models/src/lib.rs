//! Service models sharing the same engine.
use chronos_core::*;
use std::collections::BTreeMap;
pub struct Checkout;
pub struct CheckoutV2;
pub struct Queue;
pub struct Routes;
pub fn get(id: &str) -> Result<&'static dyn Model> {
    match id {
        "checkout/1" => Ok(&Checkout),
        "checkout/2" => Ok(&CheckoutV2),
        "queue/1" => Ok(&Queue),
        "routes/1" => Ok(&Routes),
        _ => Err("unknown model".into()),
    }
}
fn count(h: &Host) -> u64 {
    h.disk.keys().filter(|k| k.starts_with("entry:")).count() as u64
}
fn seen(h: &Host) -> bool {
    h.disk.contains_key("seen") || h.memory.contains_key("seen")
}
fn confirmed(h: &Host) -> bool {
    h.memory.contains_key("acked")
}
fn commit(s: &Scenario, h: &Host, i: &Input, label: &str) -> Step {
    if seen(h) {
        return Step::new("duplicate suppressed");
    }
    let mut st = Step::new(label);
    st.set(true, &format!("entry:{}", i.id), s.amount);
    st.set(s.policy == Policy::Durable, "seen", 1);
    st
}
fn reply(s: &Scenario, i: &Input, to: &str) -> Step {
    for f in &s.faults {
        if let Fault::DropAck { attempt, id } = f {
            if *attempt == i.attempt {
                return Step {
                    fault: Some(id.clone()),
                    ..Step::new("ack dropped")
                };
            }
        }
    }
    let mut st = Step::new("reply sent");
    st.send(to, "ack", 5, i.attempt);
    st
}
fn state(h: &Hosts, client: &str) -> BTreeMap<String, u64> {
    let w = &h["worker"];
    [
        ("epoch", w.epoch as u64),
        ("up", (!w.down) as u64),
        ("acked", confirmed(&h[client]) as u64),
        ("seen", seen(w) as u64),
        ("debits", count(w)),
        (
            "total",
            w.disk.values().sum::<u64>() - w.disk.get("seen").copied().unwrap_or(0),
        ),
    ]
    .into_iter()
    .map(|(k, v)| (k.into(), v))
    .collect()
}
impl Model for Checkout {
    fn id(&self) -> &str {
        "checkout/1"
    }
    fn actors(&self) -> Vec<&str> {
        vec!["client", "worker"]
    }
    fn start(&self) -> (&str, &str) {
        ("client", "submit")
    }
    fn step(&self, s: &Scenario, i: &Input, h: &Host) -> Result<Step> {
        let a = i.attempt;
        Ok(match i.event.as_str() {
            "submit" | "timeout" => {
                if confirmed(h) {
                    Step::new("timer ignored")
                } else if i.event == "timeout" && a >= if s.model == "checkout/2" { 4 } else { 3 } {
                    Step::new("attempts exhausted")
                } else {
                    let n = if i.event == "submit" { 1 } else { a + 1 };
                    let mut x = Step::new(if n == 1 { "request sent" } else { "retry sent" });
                    x.send("worker", "receive", 10, n);
                    x.timer("timeout", 40, n);
                    x
                }
            }
            "receive" => {
                let mut x = commit(s, h, i, "debit committed");
                x.timer("flush", 5, a);
                x
            }
            "flush" => reply(s, i, "client"),
            "ack" => {
                let mut x = Step::new("client confirmed");
                x.set(false, "acked", 1);
                x
            }
            _ => return Err("unexpected checkout event".into()),
        })
    }
    fn project(&self, _: &Scenario, h: &Hosts) -> BTreeMap<String, u64> {
        state(h, "client")
    }
    fn violation(&self, _: &Scenario, h: &Hosts) -> Option<String> {
        (count(&h["worker"]) > 1).then(|| "at_most_once".into())
    }
    fn complete(&self, _: &Scenario, h: &Hosts) -> bool {
        confirmed(&h["client"]) && count(&h["worker"]) == 1
    }
}
impl Model for Queue {
    fn id(&self) -> &str {
        "queue/1"
    }
    fn actors(&self) -> Vec<&str> {
        vec!["producer", "broker", "worker"]
    }
    fn start(&self) -> (&str, &str) {
        ("producer", "publish")
    }
    fn step(&self, s: &Scenario, i: &Input, h: &Host) -> Result<Step> {
        let a = i.attempt;
        Ok(match i.event.as_str() {
            "publish" => {
                let mut x = Step::new("job published");
                x.send("broker", "enqueue", 2, 1);
                x
            }
            "enqueue" | "expire" => {
                if confirmed(h) {
                    Step::new("lease cleared")
                } else if i.event == "expire" && a >= 3 {
                    Step::new("redelivery limit")
                } else {
                    let n = if i.event == "enqueue" { 1 } else { a + 1 };
                    let mut x = Step::new(if n == 1 {
                        "lease issued"
                    } else {
                        "job redelivered"
                    });
                    x.set(true, "leases", n.into());
                    x.send("worker", "deliver", 6, n);
                    x.timer("expire", 30, n);
                    x
                }
            }
            "deliver" => {
                let mut x = commit(s, h, i, "output appended");
                x.timer("flush", 7, a);
                x
            }
            "flush" => reply(s, i, "broker"),
            "ack" => {
                let mut x = Step::new("job acknowledged");
                x.set(false, "acked", 1);
                x
            }
            _ => return Err("unexpected queue event".into()),
        })
    }
    fn project(&self, _: &Scenario, h: &Hosts) -> BTreeMap<String, u64> {
        let mut p = state(h, "broker");
        p.insert(
            "leases".into(),
            *h["broker"].disk.get("leases").unwrap_or(&0),
        );
        let n = p.remove("debits").unwrap();
        p.insert("outputs".into(), n);
        p
    }
    fn violation(&self, _: &Scenario, h: &Hosts) -> Option<String> {
        (count(&h["worker"]) > 1).then(|| "unique_output".into())
    }
    fn complete(&self, _: &Scenario, h: &Hosts) -> bool {
        confirmed(&h["broker"]) && count(&h["worker"]) == 1
    }
}

/// A workload is a list of paths. The union of all paths defines a directed graph.
/// The attempt byte carries the 1-based logical operation number in this model.
impl Model for Routes {
    fn id(&self) -> &str {
        "routes/1"
    }
    fn actors(&self) -> Vec<&str> {
        vec!["dispatch"]
    }
    fn start(&self) -> (&str, &str) {
        ("dispatch", "submit")
    }
    fn step(&self, s: &Scenario, i: &Input, h: &Host) -> Result<Step> {
        if i.event == "submit" {
            let mut st = Step::new("batch dispatched");
            for (n, path) in s.routes.iter().enumerate() {
                st.send(&path[0], "hop0", 1, (n + 1) as u8)
            }
            return Ok(st);
        }
        let k = i
            .event
            .strip_prefix("hop")
            .and_then(|v| v.parse::<usize>().ok())
            .ok_or("unknown hop")?;
        let path = &s.routes[i.attempt as usize - 1];
        if k + 1 < path.len() {
            let mut st = Step::new("forwarded");
            st.send(&path[k + 1], &format!("hop{}", k + 1), 1, i.attempt);
            return Ok(st);
        }
        let key = format!("request_{}", i.attempt);
        if h.disk.contains_key(&key) || h.memory.contains_key(&key) {
            return Ok(Step::new("duplicate suppressed"));
        }
        let mut st = Step::new("output committed");
        st.set(true, &format!("entry:{}:{}", i.attempt, i.id), s.amount);
        st.set(s.policy == Policy::Durable, &key, 1);
        Ok(st)
    }
    fn project(&self, _: &Scenario, h: &Hosts) -> BTreeMap<String, u64> {
        let outputs = h.values().map(count).sum::<u64>();
        let total = h
            .values()
            .flat_map(|w| &w.disk)
            .filter(|(k, _)| k.starts_with("entry:"))
            .map(|(_, v)| v)
            .sum();
        BTreeMap::from([
            ("outputs".into(), outputs),
            ("total".into(), total),
            (
                "online".into(),
                h.values().filter(|a| !a.down).count() as u64,
            ),
        ])
    }
    fn violation(&self, _: &Scenario, h: &Hosts) -> Option<String> {
        let mut keys = std::collections::BTreeSet::new();
        for w in h.values() {
            for key in w.disk.keys() {
                if let Some(k) = key.strip_prefix("entry:") {
                    let id = k.split(':').next().unwrap();
                    if !keys.insert(id) {
                        return Some(format!("duplicate_output_{id}"));
                    }
                }
            }
        }
        None
    }
    fn complete(&self, s: &Scenario, h: &Hosts) -> bool {
        h.values().map(count).sum::<u64>() == s.routes.len() as u64
    }
}

// Same model with one additional retry. Keep v1 traces and attempt semantics frozen.
impl Model for CheckoutV2 {
    fn id(&self) -> &str {
        "checkout/2"
    }
    fn actors(&self) -> Vec<&str> {
        Checkout.actors()
    }
    fn start(&self) -> (&str, &str) {
        Checkout.start()
    }
    fn step(&self, s: &Scenario, i: &Input, h: &Host) -> Result<Step> {
        Checkout.step(s, i, h)
    }
    fn violation(&self, s: &Scenario, h: &Hosts) -> Option<String> {
        Checkout.violation(s, h)
    }
    fn complete(&self, s: &Scenario, h: &Hosts) -> bool {
        Checkout.complete(s, h)
    }
    fn project(&self, s: &Scenario, h: &Hosts) -> BTreeMap<String, u64> {
        Checkout.project(s, h)
    }
}
