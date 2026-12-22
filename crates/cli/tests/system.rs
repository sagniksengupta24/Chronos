use chronos_core::*;
use chronos_models::{Checkout, Queue};
use chronos_search::{reduce, sweep};
use serde_json::{Value, json};
use std::{fs, process::Command};
fn base() -> Scenario {
    Scenario::parse(include_bytes!("../../../examples/retry.json")).unwrap()
}
fn checkout(s: &Scenario) -> Trace {
    run(s, &Checkout).unwrap()
}
fn outcome(t: &Trace) -> Value {
    let mut v = json!({"status":t.status,"events":t.events.iter().map(|r|{
 let i=&r.input;let a=&r.state;
 json!({"id":i.id,"ms":i.ms,"attempt":i.attempt,"event":i.event,"parent":i.parent,"fault":i.fault,"outcome":r.outcome,"epoch":a["epoch"],"up":a["up"]==1,"seen":a["seen"]==1,"acked":a["acked"]==1,"debits":a["debits"],"total":a["total"]})
 }).collect::<Vec<_>>()});
    if t.status == "violation" {
        v["invariant"] = json!(t.reason);
        v["key"] = json!("order-42")
    }
    v
}
#[test]
fn four_frozen_projections() {
    let expected: Value =
        serde_json::from_str(include_str!("../../../examples/expected.json")).unwrap();
    let mut s = base();
    for key in ["original", "minimal", "fixed", "clean"] {
        match key {
            "minimal" => {
                s.faults.remove(0);
            }
            "fixed" => s.policy = Policy::Durable,
            "clean" => {
                s = base();
                s.faults.clear()
            }
            _ => (),
        }
        assert_eq!(outcome(&checkout(&s)), expected[key], "{key}")
    }
}
#[test]
fn analytic_grid() {
    for policy in [Policy::Volatile, Policy::Durable] {
        let mut s = base();
        s.policy = policy;
        let r = sweep(&s, &Checkout, None, 400).unwrap();
        assert_eq!(r.rows.len(), 400);
        for (n, row) in r.rows.iter().enumerate() {
            assert_eq!(row["start"], n / 10);
            assert_eq!(row["duration"], n % 10 + 1);
            let fail = (11..=15).contains(&(n / 10)) && policy == Policy::Volatile;
            assert_eq!(row["status"], if fail { "violation" } else { "pass" });
            if fail {
                assert_eq!(row["last"], 50);
                assert_eq!(row["reason"], "at_most_once")
            }
        }
    }
}
#[test]
fn seed_and_trace_repeat() {
    let a = base();
    let t = checkout(&a);
    for _ in 0..100 {
        assert_eq!(checkout(&a), t)
    }
    let grid = |seed| sweep(&a, &Checkout, Some(seed), 30).unwrap().rows;
    assert_eq!(grid(7), grid(7));
    assert_ne!(grid(7), grid(8));
}
#[test]
fn shrink_control() {
    let s = base();
    let r = reduce(&s, &Checkout, 200).unwrap();
    assert!(r.minimal);
    assert_eq!(r.candidate.faults, &s.faults[1..]);
    assert!(!reduce(&s, &Checkout, 0).unwrap().minimal);
    let mut f = r.candidate;
    f.policy = Policy::Durable;
    assert!(reduce(&f, &Checkout, 100).is_err())
}
#[test]
fn queue_uses_same_kernel() {
    let mut s = base();
    s.model = "queue/1".into();
    let t = run(&s, &Queue).unwrap();
    assert_eq!(t.reason, "unique_output");
    assert_eq!(t.events.last().unwrap().input.ms, 38);
    s.policy = Policy::Durable;
    let t = run(&s, &Queue).unwrap();
    assert_eq!(t.exit(), 0);
    assert_eq!(t.events.last().unwrap().state["outputs"], 1);
}
#[test]
fn loss_partition_and_duplicate() {
    let mut s = base();
    s.faults = vec![Fault::DropAck {
        id: "lost".into(),
        attempt: 1,
    }];
    assert_eq!(checkout(&s).exit(), 0);
    s.faults = vec![Fault::Partition {
        id: "cut".into(),
        from: "client".into(),
        to: "worker".into(),
        start_ms: 10,
        end_ms: 50,
    }];
    let t = checkout(&s);
    assert_eq!(t.exit(), 0);
    assert_eq!(t.events[1].outcome, "partition drop");
    s.faults = vec![
        Fault::Duplicate {
            id: "dup".into(),
            kind_of_message: "receive".into(),
            attempt: 1,
            after_ms: 0,
        },
        Fault::Delay {
            id: "delay".into(),
            kind_of_message: "receive".into(),
            attempt: 1,
            extra_ms: 8,
        },
    ];
    let t = checkout(&s);
    assert_eq!(t.events[1].input.ms, 18);
    assert_eq!(t.events[2].outcome, "duplicate suppressed");
    assert_eq!(t.exit(), 0)
}
#[test]
fn limits_never_pass() {
    let mut s = base();
    s.max_events = 3;
    assert_eq!(checkout(&s).exit(), 4);
    s = base();
    s.horizon_ms = 49;
    assert_eq!(checkout(&s).exit(), 4);
    s = base();
    s.faults = vec![Fault::Outage {
        id: "long".into(),
        start_ms: 1,
        end_ms: 99,
    }];
    s.horizon_ms = 150;
    assert_eq!(checkout(&s).reason, "unconfirmed")
}
#[test]
fn decoder() {
    let a = canonical(&base());
    for b in [
        a.replace("700", "true"),
        a.replace("700", "0"),
        a.replacen('{', r#"{"x":1,"#, 1),
        a.replace("700", r#"700,"amount":22"#),
        a.replace("noise", "restart"),
        a.replace("12", "25"),
        a.replace("drop_ack", "magic"),
    ] {
        assert!(Scenario::parse(b.as_bytes()).is_err(), "{b}")
    }
}
#[test]
fn verify_detects_divergence() {
    let s = base();
    let mut t = checkout(&s);
    t.events[1].outcome = "wrong".into();
    assert!(
        chronos_evidence::verify(&s, &t, &Checkout)
            .unwrap_err()
            .contains("event 1 field outcome")
    )
}
#[test]
fn end_to_end() {
    let tmp = std::env::temp_dir().join(format!("chronos-test-{}", std::process::id()));
    fs::create_dir(&tmp).unwrap();
    fs::write(tmp.join("in.json"), canonical(&base())).unwrap();
    let cli = |args: &str, want| {
        let o = Command::new(env!("CARGO_BIN_EXE_chronos"))
            .arg("--json")
            .args(args.split_whitespace())
            .current_dir(&tmp)
            .output()
            .unwrap();
        assert_eq!(o.status.code(), Some(want), "{args} {o:?}");
        serde_json::from_slice::<Value>(&o.stdout).unwrap()
    };
    cli("run in.json --out bad", 1);
    cli("run in.json --out bad", 5);
    cli("inspect bad", 0);
    cli("replay bad --verify", 0);
    cli("reduce bad --out small", 0);
    cli("check small/scenario.json --expect at_most_once", 0);
    cli("check small/scenario.json --expect unrelated", 1);
    cli("run small/scenario.json --policy durable --out fixed", 0);
    cli("compare small fixed --html report.html", 0);
    cli("compare bad fixed --html wrong.html", 2);
    cli(
        "sweep in.json --seed 1 --runs 10 --out sample --policy durable",
        0,
    );
    fs::write(tmp.join("bad/choices.jsonl"), "{}").unwrap();
    cli("replay bad", 3);
    fs::write(tmp.join("small/events.jsonl"), "{}").unwrap();
    cli("inspect small", 3);
    fs::remove_dir_all(tmp).unwrap()
}
