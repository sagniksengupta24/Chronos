//! Matched counterfactual campaign. Never modify the original verdict or choose
//! schedules from candidate feedback. Three independently executed configurations.
use super::*;
use std::collections::BTreeMap;
use std::thread;

fn counts() -> BTreeMap<String, u64> {
    ["pass", "violation", "inconclusive"]
        .into_iter()
        .map(|k| (k.into(), 0))
        .collect()
}
fn record(t: &Trace) -> Value {
    json!({"status":t.status,"reason":t.reason,"events":t.events.len(),
           "last":t.events.last().map(|r|r.input.ms),"state":t.events.last().map(|r|&r.state)})
}
fn shard(base: &Scenario, seed: u64, n: usize, i: usize, dir: &Path) -> Result<Value> {
    let batch = chronos_search::sweep(base, get("checkout/1")?, Some(seed), n)?;
    let mut original = String::new();
    let mut receipt = String::new();
    let mut resolved = String::new();
    let mut retry = counts();
    let mut durable = counts();
    let mut transitions = BTreeMap::<String, u64>::new();
    let mut unresolved = 0u64;
    let mut first = false;
    for row in batch.rows {
        original.push_str(&canonical(&row));
        original.push('\n');
        let mut cfg = base.clone();
        cfg.faults = serde_json::from_value(row["faults"].clone()).map_err(|e| e.to_string())?;
        cfg.model = "checkout/2".into();
        let a = run(&cfg, get("checkout/2")?)?;
        let mut fixed = cfg.clone();
        fixed.policy = Policy::Durable;
        let b = run(&fixed, get("checkout/2")?)?;
        *retry.get_mut(&a.status).ok_or("unknown retry status")? += 1;
        *durable.get_mut(&b.status).ok_or("unknown durable status")? += 1;
        let before = row["status"].as_str().ok_or("invalid baseline")?;
        *transitions
            .entry(format!("{before}->{},{}", a.status, b.status))
            .or_default() += 1;
        receipt.push_str(&canonical(&json!([
            row["case"],
            a.status,
            a.reason,
            b.status,
            b.reason
        ])));
        receipt.push('\n');
        if before == "inconclusive" {
            let mut orig = cfg.clone();
            orig.model = "checkout/1".into();
            let t = run(&orig, get("checkout/1")?)?;
            if t.status != "inconclusive" || t.reason != row["reason"] {
                return Err("baseline replay mismatch".into());
            }
            if a.status == "inconclusive" {
                unresolved += 1;
            }
            resolved.push_str(&canonical(&json!({"shard":i,"seed":seed.to_string(),"case":row["case"],"faults":cfg.faults,
                "baseline":record(&t),"retry":record(&a),"durable":record(&b),
                "baseline_trace":trace_digest(&t),"retry_trace":trace_digest(&a),"durable_trace":trace_digest(&b)})));
            resolved.push('\n');
            if !first {
                // Store one complete replayable triplet per affected shard.
                let path = dir.join(format!("witness-{i:04}"));
                std::fs::create_dir(&path).map_err(|e| e.to_string())?;
                ev::save(
                    &path.join("baseline"),
                    &orig,
                    &t,
                    &json!({"shard":i,"case":row["case"]}),
                )?;
                ev::save(
                    &path.join("retry"),
                    &cfg,
                    &a,
                    &json!({"shard":i,"case":row["case"]}),
                )?;
                ev::save(
                    &path.join("durable"),
                    &fixed,
                    &b,
                    &json!({"shard":i,"case":row["case"]}),
                )?;
                first = true;
            }
        }
    }
    if !resolved.is_empty() {
        ev::file(&dir.join(format!("recovered-{i:04}.jsonl")), &resolved)?;
    }
    Ok(json!({"index":i,"seed":seed.to_string(),"cases":n,
        "baseline":batch.summary,"baseline_digest":digest(original.as_bytes()),
        "retry":retry,"durable":durable,"transitions":transitions,
        "matched_verdict_digest":digest(receipt.as_bytes()),
        "recovered_digest":digest(resolved.as_bytes()),"remaining_original_unknown":unresolved}))
}
pub fn recover(base: &Scenario, runs: usize, jobs: usize, seed: u64, out: &Path) -> Outcome {
    if base.model != "checkout/1"
        || !base.faults.is_empty()
        || base.policy != Policy::Volatile
        || base.horizon_ms < 95
        || !(1..=1_000_000).contains(&runs)
        || !(1..=32).contains(&jobs)
    {
        return Err(invalid("recover expects an empty-fault volatile checkout/1 scenario, horizon >=95, 1..1000000 runs and 1..32 workers".into()));
    }
    let jobs = jobs.min(runs.div_ceil(1000));
    let mut report = Value::Null;
    ev::publish(out, |dir| {
        let mut shards = thread::scope(|scope| {
            let handles = (0..jobs).map(|j| scope.spawn(move || {
                (j..runs.div_ceil(1000)).step_by(jobs)
                    .map(|i| shard(base,seed.wrapping_add(i as u64),1000.min(runs-i*1000),i,dir))
                    .collect::<Result<Vec<_>>>()
            })).collect::<Vec<_>>();
            let mut all=Vec::new();
            for h in handles { all.extend(h.join().map_err(|_|"recovery worker failed")??); }
            Ok::<_,String>(all)
        })?;
        shards.sort_by_key(|r|r["index"].as_u64().unwrap());
        let mut a=counts();
        let mut b=counts();
        let mut c=counts();
        let mut transitions=BTreeMap::<String,u64>::new();
        let mut remain=0;
        for s in &shards {
            for (k,v) in &mut a {
                let key=if k=="pass" {"passed".to_owned()} else if k=="violation" {"violations".to_owned()} else {k.clone()};
                *v+=s["baseline"][key].as_u64().ok_or("baseline counts")?;
            }
            for (k,v) in &mut b {*v+=s["retry"][k].as_u64().ok_or("retry counts")?;}
            for (k,v) in &mut c {*v+=s["durable"][k].as_u64().ok_or("durable counts")?;}
            for (k,v) in s["transitions"].as_object().ok_or("transition counts")? {
                *transitions.entry(k.clone()).or_default()+=v.as_u64().ok_or("transition count")?;
            }
            remain+=s["remaining_original_unknown"].as_u64().ok_or("remaining counts")?;
        }
        if [&a,&b,&c].iter().any(|x| x.values().sum::<u64>() != runs as u64) {
            return Err("recovery accounting".into());
        }
        report=json!({"format":"chronos.recovery/1","input":base,"seed":seed.to_string(),"runs":runs,
            "baseline_model":"checkout/1 volatile","retry_model":"checkout/2 volatile","durable_model":"checkout/2 durable",
            "baseline":a,"retry":b,"durable":c,"transitions":transitions,
            "remaining_original_unknown":remain,"shards":shards});
        ev::file(&dir.join("recovery.json"),&canonical(&report))?;
        Ok(())
    }).map_err(internal)?;
    report.as_object_mut().unwrap().remove("shards");
    // The durable candidate is the explicit proposed remediation. The baseline
    // and retry-only safety failures remain visible and are never overwritten.
    let exit = if report["durable"]["inconclusive"] != 0 || report["retry"]["inconclusive"] != 0 {
        4
    } else if report["durable"]["violation"] != 0
        || report["retry"]["violation"] != 0
        || report["baseline"]["violation"] != 0
    {
        1
    } else {
        0
    };
    Ok((exit, report))
}
