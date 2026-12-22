//! A minimal standalone SDK model and reproducible full-trace microbenchmark.
use chronos_core::*;
use std::collections::BTreeMap;
use std::time::Instant;
struct Pulse;
impl Model for Pulse {
    fn id(&self) -> &str {
        "pulse/1"
    }
    fn actors(&self) -> Vec<&str> {
        vec!["worker"]
    }
    fn start(&self) -> (&str, &str) {
        ("worker", "tick")
    }
    fn step(&self, s: &Scenario, _: &Input, h: &Host) -> Result<Step> {
        let n = h.disk.get("ticks").copied().unwrap_or(0) + 1;
        let mut st = Step::new("tick");
        st.set(true, "ticks", n);
        if n < s.amount {
            st.timer("tick", 1, 1)
        }
        Ok(st)
    }
    fn violation(&self, s: &Scenario, h: &Hosts) -> Option<String> {
        (h["worker"].disk["ticks"] > s.amount).then(|| "extra_tick".into())
    }
    fn complete(&self, s: &Scenario, h: &Hosts) -> bool {
        h["worker"].disk.get("ticks") == Some(&s.amount)
    }
    fn project(&self, _: &Scenario, h: &Hosts) -> BTreeMap<String, u64> {
        h["worker"].disk.clone()
    }
}
fn main() {
    let s = Scenario {
        routes: vec![],
        schema: "chronos.scenario/1".into(),
        model: "pulse/1".into(),
        request_id: "bench".into(),
        policy: Policy::Durable,
        amount: 10000,
        horizon_ms: 10000,
        max_events: 10000,
        faults: vec![],
    };
    let t = run(&s, &Pulse).unwrap();
    assert_eq!(t.exit(), 0);
    assert_eq!(t.events.len(), 10000);
    println!("trial,events,execution_and_compare_us");
    for n in 1..=20 {
        let start = Instant::now();
        let r = run(&s, &Pulse).unwrap();
        assert_eq!(t, r);
        println!("{n},{},{}", r.events.len(), start.elapsed().as_micros());
    }
}
