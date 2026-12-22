//! Deterministic schedule generation and signature-preserving minimization.
pub mod explorer;
use chronos_core::*;
use rand_chacha::ChaCha12Rng;
use rand_core::{RngCore, SeedableRng};
use serde_json::{Value, json};

pub struct Reduction {
    pub candidate: Scenario,
    pub trace: Trace,
    pub history: Vec<Value>,
    pub minimal: bool,
}
pub fn reduce(s: &Scenario, m: &dyn Model, budget: usize) -> Result<Reduction> {
    let baseline = run(s, m)?;
    if baseline.status != "violation" {
        return Err("reduction requires a violation".into());
    }
    let mut candidate = s.clone();
    let mut history = vec![];
    let mut parts = 2;
    let mut minimal = true;
    'search: while !candidate.faults.is_empty() {
        let n = candidate.faults.len();
        let width = n.div_ceil(parts);
        for lo in (0..n).step_by(width) {
            if history.len() >= budget {
                minimal = false;
                break 'search;
            }
            let mut trial = candidate.clone();
            let removed: Vec<_> = trial
                .faults
                .drain(lo..n.min(lo + width))
                .map(|f| f.id().to_owned())
                .collect();
            let result = run(&trial, m)?;
            let ok = result.status == baseline.status && result.reason == baseline.reason;
            history.push(json!({"removed":removed,"accepted":ok,"status":result.status,"reason":result.reason}));
            if ok {
                candidate = trial;
                parts = 2;
                continue 'search;
            }
        }
        if width == 1 {
            break;
        }
        parts = (parts * 2).min(n)
    }
    let trace = run(&candidate, m)?;
    for _ in 0..2 {
        if trace != run(&candidate, m)? {
            return Err("unstable witness".into());
        }
    }
    Ok(Reduction {
        candidate,
        trace,
        history,
        minimal,
    })
}
pub struct Sweep {
    pub rows: Vec<Value>,
    pub summary: Value,
    pub witness: Option<(Scenario, Trace)>,
    pub exit: i32,
}
pub fn sweep(s: &Scenario, m: &dyn Model, seed: Option<u64>, runs: usize) -> Result<Sweep> {
    search(s, m, seed, runs, true)
}
pub fn search(
    s: &Scenario,
    m: &dyn Model,
    seed: Option<u64>,
    runs: usize,
    guided: bool,
) -> Result<Sweep> {
    if !guided && runs > 1750 {
        return Err("only 1750 single-outage plans, use --guided for compound schedules".into());
    }
    let mut pool: Vec<u64> = (0..1750).collect();
    let mut rng = ChaCha12Rng::seed_from_u64(seed.unwrap_or_default());
    let mut rows = vec![];
    let (mut violations, mut incomplete) = (0, 0);
    let mut witness = None;
    let mut seen = std::collections::BTreeSet::new();
    let mut features = std::collections::BTreeSet::new();
    let mut corpus: Vec<[u64; 5]> = vec![];
    if seed.is_some() && s.horizon_ms < 95 {
        return Err("seeded search requires a 95ms horizon".into());
    }
    for n in 0..if seed.is_some() { runs } else { 400 } {
        let mut trial = s.clone();
        let mut selected = None;
        let (start_ms, duration) = if seed.is_some() && !guided {
            let k = pool.swap_remove((rng.next_u64() % pool.len() as u64) as usize);
            let t = k / 25;
            let d = k % 25 + 1;
            seen.insert([t, d, 0, 0, 0]);
            trial.faults = vec![Fault::Outage {
                id: "restart".into(),
                start_ms: t,
                end_ms: t + d,
            }];
            (t, d)
        } else if seed.is_some() {
            // Mutate an interesting parent on alternate trials, sample independently on the rest.
            let mut chosen = None;
            for retry in 0..128 {
                let mut genes = [
                    rng.next_u64() % 70,
                    1 + rng.next_u64() % 25,
                    rng.next_u64() % 50,
                    rng.next_u64() % 41,
                    rng.next_u64() % 4,
                ];
                if n % 2 == 1 && !corpus.is_empty() && retry < 12 {
                    let mut parent = corpus[(rng.next_u64() % corpus.len() as u64) as usize];
                    let gene = (rng.next_u64() % 5) as usize;
                    parent[gene] = genes[gene];
                    genes = parent;
                }
                if !seen.insert(genes) {
                    continue;
                }
                let [start, dur, lag, copy, loss] = genes;
                let mut faults = vec![Fault::Outage {
                    id: "restart".into(),
                    start_ms: start,
                    end_ms: start + dur,
                }];
                if lag > 0 {
                    faults.push(Fault::Delay {
                        id: "lag".into(),
                        kind_of_message: "ack".into(),
                        attempt: 1,
                        extra_ms: lag,
                    })
                }
                if copy > 0 {
                    faults.push(Fault::Duplicate {
                        id: "copy".into(),
                        kind_of_message: if s.model == "queue/1" {
                            "deliver"
                        } else {
                            "receive"
                        }
                        .into(),
                        attempt: 1,
                        after_ms: copy,
                    })
                }
                if loss == 1 {
                    faults.push(Fault::DropAck {
                        id: "loss".into(),
                        attempt: 1,
                    })
                }
                if loss >= 2 {
                    faults.push(Fault::Partition {
                        id: "link".into(),
                        from: "worker".into(),
                        to: if s.model == "queue/1" {
                            "broker"
                        } else {
                            "client"
                        }
                        .into(),
                        start_ms: 15,
                        end_ms: if loss == 2 { 35 } else { 65 },
                    })
                }
                trial.faults = faults;
                chosen = Some(genes);
                break;
            }
            selected = chosen;
            let g = chosen.ok_or("schedule sampling exhausted")?;
            (g[0], g[1])
        } else {
            let t = n as u64 / 10;
            let d = 1 + n as u64 % 10;
            trial.faults = vec![Fault::Outage {
                id: "restart".into(),
                start_ms: t,
                end_ms: t + d,
            }];
            (t, d)
        };
        let result = run(&trial, m)?;
        let old = features.len();
        for e in &result.events {
            features.insert((
                e.input.event.clone(),
                e.input.attempt,
                e.outcome.clone(),
                e.failure.clone(),
            ));
        }
        if let Some(genes) = selected.filter(|_| features.len() > old) {
            corpus.push(genes)
        }
        rows.push(json!({"case":n,"start":start_ms,"duration":duration,"status":result.status,"reason":result.reason,"events":result.events.len(),"last":result.events.last().unwrap().input.ms,"faults":trial.faults,"activated":result.activity(&trial),"features":features.len()}));
        if result.status == "violation" {
            violations += 1;
            if witness.is_none() {
                witness = Some((trial, result))
            }
        } else if result.status != "pass" {
            incomplete += 1
        }
    }
    let summary = json!({"feature_count":features.len(),"corpus_size":corpus.len(),"unique_plans":if seed.is_some(){seen.len()}else{400},"generator":if seed.is_some() && !guided{"outage-v2"}else if seed.is_some(){"guided-v2"}else{"checkout-v1"},"seed":seed.map(|v|v.to_string()),"model":s.model,"policy":s.policy,"cases":rows.len(),"violations":violations,"inconclusive":incomplete,"passed":rows.len()-violations-incomplete});
    Ok(Sweep {
        rows,
        summary,
        witness,
        exit: if incomplete > 0 {
            4
        } else if violations > 0 {
            1
        } else {
            0
        },
    })
}
pub mod properties;
