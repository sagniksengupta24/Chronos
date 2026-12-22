use chronos_core::{lab::*, *};
use chronos_evidence as ev;
use chronos_models::Checkout;
use chronos_search::{explorer, properties};
use serde_json::json;
use std::fs;

fn base() -> Scenario {
    Scenario::parse(include_bytes!("../../../examples/retry.json")).unwrap()
}

#[test]
fn publish_cleans_pending_on_error() {
    let dir = std::env::temp_dir().join(format!("chronos-publish-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    let out = dir.join("bundle");
    let res = ev::publish(&out, |tmp| {
        ev::file(&tmp.join("partial.txt"), "incomplete")?;
        Err("simulated write failure".into())
    });
    assert!(res.is_err());
    assert!(!out.exists());
    let pending: Vec<_> = fs::read_dir(&dir)
        .unwrap()
        .filter_map(|e| e.ok())
        .filter(|e| e.file_name().to_string_lossy().ends_with(".pending"))
        .collect();
    assert!(pending.is_empty(), "pending dir leaked: {pending:?}");

    // Verify explicit stale pending cleanup
    let stale = dir.join(".stale.99999.pending");
    fs::create_dir(&stale).unwrap();
    fs::write(stale.join("leftover"), b"x").unwrap();
    assert_eq!(ev::cleanup_pending(&dir).unwrap(), 1);
    assert!(!stale.exists());
    fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn streaming_indexed_bundle_and_corruption_detection() {
    let dir = std::env::temp_dir().join(format!("chronos-stream-{}", std::process::id()));
    let _ = fs::remove_dir_all(&dir);
    fs::create_dir_all(&dir).unwrap();
    let s = base();
    let t = run(&s, &Checkout).unwrap();
    let out = dir.join("indexed");
    let info = ev::save_streaming(&out, &s, &Checkout, &json!({}), 64 << 20).unwrap();
    assert_eq!(info["events"], json!(ev::trace_digest(&t)));
    assert_eq!(info["count"], json!(t.events.len()));
    assert_eq!(info["indexed"], json!(true));
    for (idx, expected) in t.events.iter().enumerate() {
        let got = ev::read_indexed(&out, idx).unwrap();
        assert_eq!(&got, expected);
    }
    assert!(ev::read_indexed(&out, t.events.len()).is_err());

    // Byte cap enforcement cleans up pending dir
    let capped = dir.join("capped");
    assert!(ev::save_streaming(&capped, &s, &Checkout, &json!({}), 10).is_err());
    assert!(!capped.exists());

    // Corrupted index entry is rejected
    let idx_path = out.join("events.idx");
    let orig = fs::read_to_string(&idx_path).unwrap();
    fs::write(&idx_path, orig.replace(",0,", ",999999,")).unwrap();
    assert!(ev::read_indexed(&out, 0).is_err());

    // Bad post digest in index is rejected
    fs::write(&idx_path, orig.replace(&t.events[0].post, &"0".repeat(64))).unwrap();
    assert!(ev::read_indexed(&out, 0).is_err());

    fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn checkpoint_accessors_and_diff_summary() {
    let s = base();
    let root = initial(&s, &Checkout).unwrap();
    let after2 = root.clone().seek(&Checkout, 2).unwrap();
    assert_eq!(root.index(), 0);
    assert_eq!(after2.index(), 2);
    assert!(after2.time() >= root.time());
    assert!(after2.bytes() > 0);
    assert!(!after2.pre_digest().is_empty());
    let diff = after2.diff_summary(&root);
    assert_eq!(diff["from_index"], 0);
    assert_eq!(diff["to_index"], 2);
    assert_ne!(diff["parent_fingerprint"], diff["child_fingerprint"]);
}

#[test]
fn lab_disk_clock_and_cooperative_scheduler() {
    let mut disk = Disk::default();
    disk.write("a.log", b"hello").unwrap();
    disk.write("b.log", b"world").unwrap();
    assert!(disk.is_dirty("a.log"));
    assert_eq!(disk.dirty_paths(), vec!["a.log", "b.log"]);
    disk.sync_all(Flush::Normal).unwrap();
    assert!(disk.dirty_paths().is_empty());
    assert_eq!(disk.stable_paths(), vec!["a.log", "b.log"]);
    disk.write("a.log", b"HELLO!").unwrap();
    assert!(disk.sync("a.log", Flush::Fail).is_err());
    disk.crash();
    assert_eq!(disk.read("a.log").unwrap(), b"hello");

    assert!(
        Clock {
            skew_ms: 0,
            drift_ppm: -1_000_000
        }
        .read(100)
        .is_err()
    );
    assert_eq!(
        Clock {
            skew_ms: 5,
            drift_ppm: -500_000
        }
        .read(100)
        .unwrap(),
        55
    );

    let mut sched = CooperativeScheduler::new();
    sched.enqueue("a");
    sched.enqueue("b");
    sched.enqueue("c");
    sched.pause("b");
    assert_eq!(sched.next_step().as_deref(), Some("a"));
    assert_eq!(sched.next_step().as_deref(), Some("c"));
    assert_eq!(sched.next_step(), None);
    assert_eq!(sched.pending(), 1);
    sched.resume("b");
    assert_eq!(sched.next_step().as_deref(), Some("b"));
    assert_eq!(sched.executed(), &["a", "c", "b"]);
}

#[test]
fn extended_history_multikey_cas_incomplete_and_ties() {
    // Multi-key independent registers
    let mk: properties::History = serde_json::from_value(json!({
        "initial": 0,
        "calls": [
            {"op": "write", "key": "x", "client": "c1", "start": 0, "end": 1, "value": 10},
            {"op": "write", "key": "y", "client": "c2", "start": 0, "end": 1, "value": 20},
            {"op": "read", "key": "x", "client": "c2", "start": 2, "end": 3, "value": 10},
            {"op": "read", "key": "y", "client": "c1", "start": 2, "end": 3, "value": 20}
        ]
    }))
    .unwrap();
    assert_eq!(
        properties::history(&mk, 1000).unwrap()["status"],
        "linearizable"
    );

    // CAS success then failed CAS seeing new value
    let cas_ok: properties::History = serde_json::from_value(json!({
        "initial": 0,
        "calls": [
            {"op": "cas", "client": "c1", "start": 0, "end": 2, "expected": 0, "value": 5, "ok": true},
            {"op": "cas", "client": "c2", "start": 1, "end": 3, "expected": 0, "value": 9, "ok": false},
            {"op": "read", "client": "c3", "start": 4, "end": 5, "value": 5}
        ]
    }))
    .unwrap();
    assert_eq!(
        properties::history(&cas_ok, 1000).unwrap()["status"],
        "linearizable"
    );

    // Invalid CAS outcome (cannot fail when value equals expected)
    let cas_bad: properties::History = serde_json::from_value(json!({
        "initial": 0,
        "calls": [
            {"op": "cas", "start": 0, "end": 1, "expected": 0, "value": 1, "ok": false}
        ]
    }))
    .unwrap();
    assert_eq!(
        properties::history(&cas_bad, 1000).unwrap()["status"],
        "violation"
    );

    // Incomplete write MAY justify a concurrent read
    let inc_ok: properties::History = serde_json::from_value(json!({
        "initial": 0,
        "calls": [
            {"op": "write", "start": 0, "value": 7},
            {"op": "read", "start": 1, "end": 2, "value": 7}
        ]
    }))
    .unwrap();
    assert_eq!(
        properties::history(&inc_ok, 1000).unwrap()["status"],
        "linearizable"
    );

    // Strict tie semantics: end == start forbids reordering read before write
    let tie: properties::History = serde_json::from_value(json!({
        "initial": 0,
        "strict_ties": true,
        "calls": [
            {"op": "write", "start": 0, "end": 2, "value": 1},
            {"op": "read", "start": 2, "end": 3, "value": 0}
        ]
    }))
    .unwrap();
    assert_eq!(
        properties::history(&tie, 1000).unwrap()["status"],
        "violation"
    );
    let tie_loose: properties::History = serde_json::from_value(json!({
        "initial": 0,
        "strict_ties": false,
        "calls": [
            {"op": "write", "start": 0, "end": 2, "value": 1},
            {"op": "read", "start": 2, "end": 3, "value": 0}
        ]
    }))
    .unwrap();
    assert_eq!(
        properties::history(&tie_loose, 1000).unwrap()["status"],
        "linearizable"
    );
}

#[test]
fn correlated_response_monitor() {
    // Clean durable run: attempt 1 receive gets attempt 1 ack within 20ms.
    let mut clean = base();
    clean.policy = Policy::Durable;
    clean.faults.clear();
    let t_clean = run(&clean, &Checkout).unwrap();
    let ok = properties::monitor(
        &t_clean,
        serde_json::from_value(json!({
            "rule": "correlated_response",
            "trigger": "receive",
            "reply": "ack",
            "within_ms": 20
        }))
        .unwrap(),
    )
    .unwrap();
    assert_eq!(ok["status"], "satisfied");

    let tight = properties::monitor(
        &t_clean,
        serde_json::from_value(json!({
            "rule": "correlated_response",
            "trigger": "receive",
            "reply": "ack",
            "within_ms": 1
        }))
        .unwrap(),
    )
    .unwrap();
    assert_eq!(tight["status"], "violation");

    // Outage durable run: attempt 1 receive is dropped; attempt 2 ack must NOT mask attempt 1.
    let mut s = base();
    s.policy = Policy::Durable;
    let t_outage = run(&s, &Checkout).unwrap();
    assert_eq!(t_outage.status, "pass");
    let missed = properties::monitor(
        &t_outage,
        serde_json::from_value(json!({
            "rule": "correlated_response",
            "trigger": "receive",
            "reply": "ack",
            "within_ms": 20
        }))
        .unwrap(),
    )
    .unwrap();
    assert_eq!(missed["status"], "violation");
}

#[test]
fn dpor_bitmask_agrees_with_bfs_on_deadlock_and_aliasing() {
    let deadlock: explorer::Plan = serde_json::from_value(json!({
        "name": "deadlock-case",
        "initial": {"a": 0, "b": 0},
        "processes": {
            "p1": [{"name": "wait_a", "wait": {"a": 1}, "set": {"b": 1}}],
            "p2": [{"name": "wait_b", "wait": {"b": 1}, "set": {"a": 1}}]
        },
        "forbidden": [{"a": 2}]
    }))
    .unwrap();
    let bfs = explorer::explore(&deadlock, 5000, false, false).unwrap();
    let dpor = explorer::dynamic(&deadlock, 5000).unwrap();
    assert_eq!(bfs["status"], "violation");
    assert_eq!(dpor["status"], "violation");
    assert_eq!(dpor["reason"], "deadlock");

    // Conditional write toggling visibility
    let toggle: explorer::Plan = serde_json::from_value(json!({
        "name": "conditional-toggle",
        "initial": {"x": 0, "y": 0, "z": 0},
        "processes": {
            "p1": [
                {"name": "set_x", "set": {"x": 1}},
                {"name": "copy_x", "when": {"y": 0}, "set": {"z": "x"}}
            ],
            "p2": [
                {"name": "block", "set": {"y": 1}}
            ]
        },
        "forbidden": [{"z": 1}]
    }))
    .unwrap();
    assert_eq!(
        explorer::explore(&toggle, 5000, false, false).unwrap()["status"],
        "violation"
    );
    assert_eq!(
        explorer::dynamic(&toggle, 5000).unwrap()["status"],
        "violation"
    );
}

#[test]
fn incident_24_torn_flush_and_normal_control() {
    for (fault, expected) in [(Flush::Tear(3), b"NEWold"), (Flush::Normal, b"NEWnew")] {
        let mut disk = Disk::default();
        disk.write("journal", b"OLDold").unwrap();
        disk.sync("journal", Flush::Normal).unwrap();
        disk.write("journal", b"NEWnew").unwrap();
        let result = disk.sync("journal", fault);
        assert_eq!(result.is_ok(), matches!(fault, Flush::Normal));
        disk.crash();
        assert_eq!(disk.read("journal"), Some(expected.as_slice()));
    }
}
