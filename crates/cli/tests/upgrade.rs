use chronos_core::*;
use chronos_models::*;
use chronos_search::explorer::*;
use std::fs;
fn s() -> Scenario {
    Scenario::parse(include_bytes!("../../../examples/retry.json")).unwrap()
}
#[test]
fn compare_search_strategies() {
    let mut count = 0;
    let mut reductions = 0;
    for f in fs::read_dir("../../examples/protocols").unwrap() {
        let p: Plan = serde_json::from_slice(&fs::read(f.unwrap().path()).unwrap()).unwrap();
        for dfs in [true, false] {
            for por in [true, false] {
                let r = explore(&p, 50000, por, dfs).unwrap();
                assert_eq!(
                    r["status"],
                    if p.name.ends_with("bad") {
                        "violation"
                    } else {
                        "safe"
                    },
                    "{r}"
                );
                reductions += r["pruned"].as_u64().unwrap();
                assert_eq!(explore(&p, 1, por, dfs).unwrap()["status"], "inconclusive");
                count += 1
            }
        }
    }
    assert_eq!(count, 64);
    assert!(reductions > 0)
}
#[test]
fn selectors() {
    let mut a = s();
    a.faults.push(Fault::Delay {
        id: "late".into(),
        kind_of_message: "akc".into(),
        extra_ms: 40,
        attempt: 1,
    });
    assert!(run(&a, &Checkout).is_err());
    let r = run(&s(), &Checkout).unwrap();
    assert_eq!(r.activity(&s())["restart"], 1);
    assert_eq!(r.activity(&s())["noise"], 0);
}
#[test]
fn checkpoint_restores_and_forks() {
    let a = s();
    let r = run(&a, &Checkout).unwrap();
    let root = initial(&a, &Checkout).unwrap();
    for n in 0..r.events.len() {
        let c = root.clone().seek(&Checkout, n).unwrap();
        assert_eq!(c.resume(&Checkout).unwrap().events, r.events[n..]);
    }
    let c = root.seek(&Checkout, 1).unwrap();
    let mut branch = c.clone();
    branch.delay(4, 17).unwrap();
    assert_eq!(branch.resume(&Checkout).unwrap().status, "pass");
    assert_eq!(c.resume(&Checkout).unwrap().status, "violation");
    assert!(r.ancestors(6).contains(&3));
}
#[test]
fn concurrent_paths() {
    let mut a = Scenario::parse(include_bytes!("../../../examples/routes.json")).unwrap();
    assert_eq!(run(&a, &Routes).unwrap().reason, "duplicate_output_1");
    a.policy = Policy::Durable;
    let r = run(&a, &Routes).unwrap();
    assert_eq!(r.status, "pass");
    assert_eq!(r.events.last().unwrap().state["outputs"], 4)
}
#[test]
fn mixed_search() {
    let r = chronos_search::sweep(&s(), &Checkout, Some(42), 500).unwrap();
    let plans = r
        .rows
        .iter()
        .map(|v| canonical(&v["faults"]))
        .collect::<std::collections::BTreeSet<_>>();
    assert_eq!(plans.len(), 500);
    assert!(r.summary["corpus_size"].as_u64().unwrap() > 1);
    assert!(r.witness.is_some())
}
#[test]
fn branch_and_strict_cli() {
    let tmp = std::env::temp_dir().join(format!("chronos-branch-{}", std::process::id()));
    fs::create_dir(&tmp).unwrap();
    let invoke = |args: &[&str], code: i32| {
        let out = std::process::Command::new(env!("CARGO_BIN_EXE_chronos"))
            .args(args)
            .current_dir(&tmp)
            .output()
            .unwrap();
        assert_eq!(out.status.code(), Some(code), "{out:?}");
    };
    fs::write(tmp.join("s.json"), canonical(&s())).unwrap();
    invoke(&["run", "s.json", "--strict", "--out", "witness"], 4);
    invoke(
        &[
            "fork",
            "witness",
            "--after",
            "1",
            "--event",
            "4",
            "--delay-ms",
            "17",
            "--out",
            "fork.json",
        ],
        0,
    );
    invoke(&["regress", "fork.json"], 0);
    let p = tmp.join("fork.json");
    let mut bad: serde_json::Value = serde_json::from_slice(&fs::read(&p).unwrap()).unwrap();
    bad["branch"]["status"] = "violation".into();
    fs::write(&p, canonical(&bad)).unwrap();
    invoke(&["regress", "fork.json"], 3);
    fs::remove_dir_all(tmp).unwrap();
}
#[test]
fn stream_and_invalid_edits() {
    let a = s();
    let t = run(&a, &Checkout).unwrap();
    let mut n = 0;
    let (status, reason) = stream(&a, &Checkout, |r| {
        assert_eq!(r, t.events[n]);
        n += 1;
        Ok(())
    })
    .unwrap();
    assert_eq!((status, reason, n), (t.status, t.reason, t.events.len()));
    let mut cp = initial(&a, &Checkout).unwrap().seek(&Checkout, 1).unwrap();
    let before = cp.fingerprint();
    for (id, delay) in [(1, 1), (4, u64::MAX), (4, 99), (999, 1)] {
        assert!(cp.delay(id, delay).is_err());
        assert_eq!(cp.fingerprint(), before)
    }
}
#[test]
fn retry_liveness_and_bounds() {
    let mut a = Scenario::parse(include_bytes!("../../../examples/exhausted.json")).unwrap();
    let before = run(&a, &Checkout).unwrap();
    assert_eq!(before.reason, "unconfirmed");
    a.model = "checkout/2".into();
    let after = run(&a, &CheckoutV2).unwrap();
    assert_eq!(after.status, "pass");
    assert_eq!(after.events.last().unwrap().state["debits"], 1);
    a.horizon_ms = 125;
    assert_eq!(run(&a, &CheckoutV2).unwrap().status, "inconclusive");
}
#[test]
fn durable_checkpoint_roundtrip() {
    let scenario = s();
    let c = initial(&scenario, &Checkout)
        .unwrap()
        .seek(&Checkout, 1)
        .unwrap();
    let raw = c.encode().unwrap();
    let mut fork = Checkpoint::restore(&raw, &digest(&raw), &Checkout).unwrap();
    assert_eq!(fork.fingerprint(), c.fingerprint());
    fork.delay(4, 17).unwrap();
    assert_eq!(fork.resume(&Checkout).unwrap().status, "pass");
    assert!(Checkpoint::restore(&raw, "wrong", &Checkout).is_err());
    assert_eq!(c.resume(&Checkout).unwrap().status, "violation");
}
#[test]
fn storage_and_time() {
    use chronos_core::lab::*;
    let mut disk = Disk::default();
    disk.write("journal", b"before").unwrap();
    disk.sync("journal", Flush::Normal).unwrap();
    let mut fork = disk.clone();
    fork.write("journal", b"after!").unwrap();
    assert!(fork.sync("journal", Flush::Tear(2)).is_err());
    fork.crash();
    assert_eq!(fork.read("journal").unwrap(), b"affore");
    assert_eq!(disk.read("journal").unwrap(), b"before");
    disk.write("journal", b"temp").unwrap();
    assert!(disk.sync("journal", Flush::Fail).is_err());
    disk.crash();
    assert_eq!(disk.read("journal").unwrap(), b"before");
    assert_eq!(
        Clock {
            skew_ms: -20,
            drift_ppm: 10
        }
        .read(1_000_000)
        .unwrap(),
        999990
    );
    let trace = run(&s(), &Checkout).unwrap();
    let clocks = trace.clocks().unwrap();
    for r in trace.events {
        if let Some(id) = r.input.parent {
            assert!(before(&clocks[&id], &clocks[&r.input.id]))
        }
    }
}
#[test]
fn shard_order() {
    let dir = std::env::temp_dir().join(format!("chronos-shards-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    fs::write(
        dir.join("base.json"),
        include_bytes!("../../../examples/campaign.json"),
    )
    .unwrap();
    for jobs in ["1", "3"] {
        let out = std::process::Command::new(env!("CARGO_BIN_EXE_chronos"))
            .current_dir(&dir)
            .args([
                "test",
                "base.json",
                "--jobs",
                jobs,
                "--runs",
                "2100",
                "--out",
                jobs,
            ])
            .output()
            .unwrap();
        assert_eq!(out.status.code(), Some(4));
    }
    assert_eq!(
        fs::read(dir.join("1/campaign.json")).unwrap(),
        fs::read(dir.join("3/campaign.json")).unwrap()
    );
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn matched_recovery_is_worker_invariant_and_preserves_failure() {
    let dir = std::env::temp_dir().join(format!("chronos-recovery-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    fs::write(
        dir.join("base.json"),
        include_bytes!("../../../examples/campaign.json"),
    )
    .unwrap();
    let run = |jobs: &str, out: &str| {
        let p = std::process::Command::new(env!("CARGO_BIN_EXE_chronos"))
            .current_dir(&dir)
            .args([
                "--json",
                "recover",
                "base.json",
                "--jobs",
                jobs,
                "--runs",
                "2100",
                "--out",
                out,
            ])
            .output()
            .unwrap();
        assert_eq!(p.status.code(), Some(1), "{p:?}");
        serde_json::from_slice::<serde_json::Value>(&p.stdout).unwrap()
    };
    let a = run("1", "one");
    let b = run("3", "three");
    assert_eq!(a, b);
    assert_eq!(a["retry"]["inconclusive"], 0);
    assert_eq!(a["durable"]["pass"], 2100);
    assert!(a["baseline"]["inconclusive"].as_u64().unwrap() > 0);
    assert_eq!(
        a["retry"]["violation"].as_u64().unwrap(),
        a["baseline"]["violation"].as_u64().unwrap()
            + a["baseline"]["inconclusive"].as_u64().unwrap()
    );
    assert_eq!(
        fs::read(dir.join("one/recovery.json")).unwrap(),
        fs::read(dir.join("three/recovery.json")).unwrap()
    );
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn recovery_does_not_hide_real_budget_exhaustion() {
    let dir = std::env::temp_dir().join(format!("chronos-recovery-bounded-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let mut base: serde_json::Value =
        serde_json::from_slice(include_bytes!("../../../examples/campaign.json")).unwrap();
    base["max_events"] = serde_json::json!(1);
    fs::write(dir.join("base.json"), serde_json::to_vec(&base).unwrap()).unwrap();
    let run = std::process::Command::new(env!("CARGO_BIN_EXE_chronos"))
        .current_dir(&dir)
        .args([
            "--json",
            "recover",
            "base.json",
            "--runs",
            "10",
            "--out",
            "bounded",
        ])
        .output()
        .unwrap();
    assert_eq!(run.status.code(), Some(4), "{run:?}");
    let r: serde_json::Value = serde_json::from_slice(&run.stdout).unwrap();
    assert_eq!(r["retry"]["inconclusive"], 10);
    assert_eq!(r["durable"]["inconclusive"], 10);
    fs::remove_dir_all(dir).unwrap();
}
