//! Generate once. Each policy gets the identical, ordered list of interventions.
use chronos_core::{Policy, Scenario, canonical, digest, run};
use chronos_models::{Checkout, CheckoutV2};
use serde_json::json;
use std::collections::{BTreeMap, BTreeSet};
fn main() {
    let mut s = Scenario::parse(include_bytes!("../../../examples/campaign.json")).unwrap();
    let seed = std::env::args()
        .nth(1)
        .map(|n| n.parse::<u64>().expect("seed as u64"))
        .unwrap_or(42);
    let batch = chronos_search::sweep(&s, &Checkout, Some(seed), 10000).unwrap();
    let mut plans = BTreeSet::new();
    let mut effects = BTreeSet::new();
    let mut outcomes = BTreeMap::new();
    let mut upgraded = BTreeMap::new();
    let mut first_unconfirmed = None;
    let mut order = String::new();
    let mut unused = 0;
    s.policy = Policy::Durable;
    for row in &batch.rows {
        let key = canonical(&row["faults"]);
        order.push_str(&key);
        assert!(plans.insert(key));
        s.faults = serde_json::from_value(row["faults"].clone()).unwrap();
        let fixed = run(&s, &Checkout).unwrap();
        if fixed.status == "inconclusive" && first_unconfirmed.is_none() {
            first_unconfirmed = Some(
                json!({"scenario":s,"reason":fixed.reason,"last":fixed.events.last().unwrap().input.ms}),
            );
        }
        s.model = "checkout/2".into();
        let next = run(&s, &CheckoutV2).unwrap();
        *upgraded.entry(next.status).or_insert(0usize) += 1;
        s.model = "checkout/1".into();
        *outcomes.entry(fixed.status).or_insert(0usize) += 1;
        let applied = s
            .faults
            .iter()
            .filter(|f| row["activated"][f.id()].as_u64().unwrap() > 0)
            .collect::<Vec<_>>();
        if applied.len() != s.faults.len() {
            unused += 1;
        }
        effects.insert(canonical(&applied));
    }
    let summary = json!({"durable_v2":upgraded,"first_unconfirmed":first_unconfirmed,"generation_policy":"volatile","ordered_plan_digest":digest(order.as_bytes()),"volatile":batch.summary,"durable":outcomes,"distinct_active_subsets_volatile":effects.len(),"plans_with_unused_faults_volatile":unused});
    println!("{}", serde_json::to_string_pretty(&summary).unwrap());
    assert_eq!(summary["durable_v2"]["pass"], 10000);
    assert!(summary["durable"].get("violation").is_none());
    assert!(summary["volatile"]["violations"].as_u64().unwrap() > 0);
}
