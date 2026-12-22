//! A minimal standalone SDK model and reproducible full-trace microbenchmark.
use chronos_core::*;
use std::collections::BTreeMap;
use std::time::Instant;
struct Pulse(u64);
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
        if n == 1 {
            for _ in 0..self.0 {
                st.timer("tick", 1, 1)
            }
        } else if n + self.0 <= s.amount {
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
        amount: 2000,
        horizon_ms: 2000,
        max_events: 2000,
        faults: vec![],
    };

    if std::env::args().any(|v| v == "--million") {
        let mut s = s;
        s.amount = 1_000_000;
        s.max_events = 1_000_000;
        s.horizon_ms = 1_000_000;
        let start = Instant::now();
        let mut last = String::new();
        let mut count = 0;
        let (status, _) = stream(&s, &Pulse(63), |r| {
            count += 1;
            last = r.post;
            Ok(())
        })
        .unwrap();
        assert_eq!(status, "pass");
        assert_eq!(count, s.amount);
        println!(
            "{}",
            serde_json::json!({"count":count,"status":status,"last":last,"elapsed_ms":start.elapsed().as_millis()})
        );
        return;
    }
    for depth in [1, 8, 63] {
        let m = Pulse(depth);
        let t = run(&s, &m).unwrap();
        assert_eq!(t.exit(), 0);
        for _ in 0..9 {
            let now = Instant::now();
            let a = run(&s, &m).unwrap();
            assert_eq!(a, t);
            println!("{} {} {}", depth, a.events.len(), now.elapsed().as_micros())
        }
    }
}
