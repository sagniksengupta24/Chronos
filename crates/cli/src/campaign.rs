//! Fixed shard boundaries preserve decisions across worker counts. Only the first
//! witness in each worker needs to stay in memory.
use super::*;
use std::thread;

struct Worker {
    rows: Vec<(usize, Value)>,
    first: Option<(usize, Scenario, Trace)>,
}

struct Campaign<'a> {
    scenario: &'a Scenario,
    runs: usize,
    jobs: usize,
    seed: u64,
    raw: bool,
}

impl Campaign<'_> {
    fn worker(&self, job: usize, dir: &Path) -> Result<Worker> {
        let mut rows = Vec::new();
        let mut first = None;
        let model = get(&self.scenario.model)?;
        for i in (job..self.runs.div_ceil(1000)).step_by(self.jobs) {
            let n = 1000.min(self.runs - 1000 * i);
            let seed = self.seed.wrapping_add(i as u64);
            let r = chronos_search::sweep(self.scenario, model, Some(seed), n)?;
            let mut lines = String::new();
            for row in r.rows {
                lines.push_str(&canonical(&row));
                lines.push('\n');
            }
            if self.raw {
                ev::file(&dir.join(format!("{i:04}.jsonl")), &lines)?;
            }
            let mut summary = r.summary;
            summary["digest"] = json!(digest(lines.as_bytes()));
            rows.push((i, summary));
            if first.is_none() {
                first = r.witness.map(|(s, t)| (i, s, t));
            }
        }
        Ok(Worker { rows, first })
    }

    fn execute(&self, dir: &Path) -> Result<Value> {
        let results = thread::scope(|scope| {
            let handles = (0..self.jobs)
                .map(|job| scope.spawn(move || self.worker(job, dir)))
                .collect::<Vec<_>>();
            handles
                .into_iter()
                .map(|h| h.join().map_err(|_| "campaign worker failed")?)
                .collect::<Result<Vec<_>>>()
        })?;
        if let Some((i, cfg, t)) = results
            .iter()
            .filter_map(|w| w.first.as_ref())
            .min_by_key(|v| v.0)
        {
            ev::save(&dir.join("first"), cfg, t, &json!({"shard":i}))?;
        }
        let mut rows = results.into_iter().flat_map(|v| v.rows).collect::<Vec<_>>();
        rows.sort_by_key(|v| v.0);
        let sum = |key: &str| rows.iter().map(|r| r.1[key].as_u64().unwrap()).sum::<u64>();
        let report = json!({
            "format":"chronos.campaign/1","input":self.scenario,"seed":self.seed.to_string(),
            "runs":self.runs,"shard_size":1000,"passed":sum("passed"),
            "violations":sum("violations"),"inconclusive":sum("inconclusive"),
            "shards":rows.iter().map(|r|&r.1).collect::<Vec<_>>()
        });
        ev::file(&dir.join("campaign.json"), &canonical(&report))?;
        Ok(report)
    }
}

pub fn run_batches(
    s: &Scenario,
    runs: usize,
    jobs: usize,
    seed: u64,
    out: &Path,
    raw: bool,
) -> Outcome {
    if !(1..=1_000_000).contains(&runs)
        || !(1..=32).contains(&jobs)
        || s.model == "routes/1"
        || s.horizon_ms < 95
    {
        return Err(invalid(
            "expected 1..1000000 trials, 1..32 workers and checkout or queue with horizon >=95"
                .into(),
        ));
    }
    let campaign = Campaign {
        scenario: s,
        runs,
        jobs: jobs.min(runs.div_ceil(1000)),
        seed,
        raw,
    };
    let mut report = Value::Null;
    ev::publish(out, |dir| {
        report = campaign.execute(dir)?;
        Ok(())
    })
    .map_err(internal)?;
    report.as_object_mut().unwrap().remove("shards");
    let exit = if report["inconclusive"] != 0 {
        4
    } else if report["violations"] != 0 {
        1
    } else {
        0
    };
    Ok((exit, report))
}
