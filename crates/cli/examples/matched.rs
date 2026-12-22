//! Rebuild the million-case campaign from seeds. Check each shard digest before comparing outcomes.
use chronos_core::{Policy, Scenario, canonical, digest, run};
use chronos_models::{Checkout, CheckoutV2};
use serde_json::{Value, json};
use std::collections::BTreeMap;
fn main() {
    let source: Value =
        serde_json::from_slice(include_bytes!("../../../validation/million/campaign.json"))
            .unwrap();
    let shards = source["shards"].as_array().unwrap();
    assert_eq!(shards.len(), 1000);
    let base = Scenario::parse(canonical(&source["input"]).as_bytes()).unwrap();
    let threads = std::env::args()
        .nth(1)
        .map(|v| v.parse::<usize>().unwrap())
        .unwrap_or(4);
    assert!((1..=16).contains(&threads));
    let mut output = std::thread::scope(|scope| {
        let handles = (0..threads)
            .map(|worker| {
                let base = base.clone();
                scope.spawn(move || {
                    let mut rows = vec![];
                    for i in (worker..shards.len()).step_by(threads) {
                        let shard = &shards[i];
                        let seed = shard["seed"].as_str().unwrap().parse().unwrap();
                        let batch =
                            chronos_search::sweep(&base, &Checkout, Some(seed), 1000).unwrap();
                        let mut raw = String::new();
                        let mut v1 = BTreeMap::new();
                        let mut v2 = BTreeMap::new();
                        let mut s = base.clone();
                        s.policy = Policy::Durable;
                        for row in batch.rows {
                            raw.push_str(&canonical(&row));
                            raw.push('\n');
                            s.faults = serde_json::from_value(row["faults"].clone()).unwrap();
                            s.model = "checkout/1".into();
                            let a = run(&s, &Checkout).unwrap();
                            *v1.entry(a.status).or_insert(0usize) += 1;
                            s.model = "checkout/2".into();
                            let b = run(&s, &CheckoutV2).unwrap();
                            *v2.entry(b.status).or_insert(0usize) += 1;
                        }
                        assert_eq!(digest(raw.as_bytes()), shard["digest"]);
                        rows.push((i, json!({"seed":seed,"durable":v1,"durable_v2":v2})));
                    }
                    rows
                })
            })
            .collect::<Vec<_>>();
        handles
            .into_iter()
            .flat_map(|h| h.join().unwrap())
            .collect::<Vec<_>>()
    });
    output.sort_by_key(|x| x.0);
    let mut summary = json!({"shards_checked":output.len()});
    for policy in ["durable", "durable_v2"] {
        for status in ["pass", "violation", "inconclusive"] {
            summary[policy][status] = json!(
                output
                    .iter()
                    .map(|(_, r)| r[policy][status].as_u64().unwrap_or(0))
                    .sum::<u64>()
            );
        }
    }
    summary["shards"] = json!(output.iter().map(|v| &v.1).collect::<Vec<_>>());
    println!("{summary}");
    assert_eq!(summary["durable"]["violation"], 0);
    assert_eq!(summary["durable_v2"]["pass"], 1000000);
}
