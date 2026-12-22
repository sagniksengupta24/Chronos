mod campaign;
mod ops;
mod recovery;
use chronos_core::*;
use chronos_evidence as ev;
use chronos_models::get;
use chronos_search::{reduce, sweep};
use clap::{Parser, Subcommand};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

#[derive(Parser)]
#[command(
    name = "chronos",
    version = "0.9.0-rc.1",
    about = "Find and replay failures in deterministic service models"
)]
struct Args {
    #[arg(long, global = true)]
    json: bool,
    #[command(subcommand)]
    command: Command,
}
#[derive(Subcommand)]
enum Command {
    /// Check one completed read/write register history.
    History {
        file: PathBuf,
        #[arg(long, default_value_t = 100000)]
        budget: usize,
    },
    /// Verify a bundle and report a finite temporal rule with event vector clocks.
    Audit { directory: PathBuf, rule: PathBuf },
    /// Write a starter scenario in the current directory.
    Init {
        #[arg(default_value = "chronos.json")]
        file: PathBuf,
    },
    /// Run deterministic 1,000-case guided shards across CPU workers.
    Test {
        #[arg(default_value = "chronos.json")]
        file: PathBuf,
        #[arg(long, default_value_t = 10000)]
        runs: usize,
        #[arg(long, default_value_t = 4)]
        jobs: usize,
        #[arg(long, default_value_t = 42)]
        seed: u64,
        #[arg(long, default_value = "runs/campaign")]
        out: PathBuf,
        #[arg(long)]
        raw: bool,
    },
    /// Compare identical checkout schedules under three retries, four retries, and durable deduplication.
    Recover {
        #[arg(default_value = "examples/campaign.json")]
        file: PathBuf,
        #[arg(long, default_value_t = 10000)]
        runs: usize,
        #[arg(long, default_value_t = 4)]
        jobs: usize,
        #[arg(long, default_value_t = 42)]
        seed: u64,
        #[arg(long, default_value = "runs/recovery")]
        out: PathBuf,
    },
    /// Save a full checkpoint after N events.
    Snapshot {
        file: PathBuf,
        #[arg(long)]
        after: usize,
        #[arg(long)]
        out: PathBuf,
    },
    /// Restore a trusted checkpoint identified by its separately saved digest.
    Resume {
        file: PathBuf,
        #[arg(long)]
        digest: String,
        #[arg(long)]
        model: String,
    },
    /// Generate a two-policy offline timeline for a chosen scenario.
    Studio {
        #[arg(default_value = "chronos.json")]
        file: PathBuf,
        #[arg(long, default_value = "Studio.html")]
        out: PathBuf,
    },

    /// Execute a trusted, registered model.
    Run {
        #[arg(long)]
        strict: bool,
        scenario: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        policy: Option<String>,
    },
    /// Check encoding, identity and digest chain without executing the model.
    Inspect { directory: PathBuf },
    /// Re-execute a saved run. Verification is always enabled.
    Replay {
        directory: PathBuf,
        #[arg(long)]
        verify: bool,
    },
    /// Minimize a witness while keeping the violated rule and key.
    #[command(visible_alias = "minimize")]
    Reduce {
        directory: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(long, default_value_t = 200)]
        budget: usize,
    },
    /// Run the 400-case timing grid or generate a seeded sample.
    Sweep {
        scenario: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        policy: Option<String>,
        #[arg(long, conflicts_with = "seed")]
        grid: Option<String>,
        #[arg(long)]
        seed: Option<u64>,
        #[arg(long, requires = "seed")]
        guided: bool,
        #[arg(long, default_value_t = 100)]
        runs: usize,
    },
    /// Produce a portable Studio report for a matched pair.
    Compare {
        left: PathBuf,
        right: PathBuf,
        #[arg(long)]
        html: PathBuf,
    },
    /// Verify a volatile witness and its durable control as a CI regression.
    Check {
        scenario: PathBuf,
        #[arg(long)]
        expect: String,
    },
    /// Regenerate a witness from a saved branch experiment and compare the full report.
    Regress { file: PathBuf },
    /// Fork verified execution after N transitions and move an outstanding delivery or timer.
    Fork {
        directory: PathBuf,
        #[arg(long)]
        after: usize,
        #[arg(long)]
        event: u64,
        #[arg(long)]
        delay_ms: u64,
        #[arg(long)]
        out: PathBuf,
    },
    /// Explore all enabled interleavings in a finite concurrent program.
    Explore {
        program: PathBuf,
        #[arg(long, default_value_t = 50000)]
        budget: usize,
        #[arg(long)]
        por: bool,
        #[arg(long)]
        dfs: bool,
        /// Stateful dynamic sleep-set reduction.
        #[arg(long,conflicts_with_all=["dfs","por","legacy_dpor"])]
        dpor: bool,
        /// Historical stateless dynamic backtracking, retained for comparison.
        #[arg(long,conflicts_with_all=["dfs","por","dpor"])]
        legacy_dpor: bool,
    },
    /// Generate both example pairs, the timing grid and an offline Studio report.
    Demo {
        #[arg(long, default_value = "runs/demo")]
        out: PathBuf,
    },
    /// Report host arch, available tools, isolated environment, and determinism check.
    Doctor,
    /// Explain a verified bundle with deterministic citations and optional loopback AI commentary.
    Explain {
        bundle: PathBuf,
        #[arg(long)]
        endpoint: Option<String>,
        #[arg(long)]
        model: Option<String>,
        #[arg(long, default_value_t = 1500)]
        timeout_ms: u64,
        #[arg(long)]
        no_ai: bool,
    },
    /// Run a quick built-in throughput, determinism, and memory check.
    Benchmark {
        #[arg(long)]
        scenario: Option<PathBuf>,
        #[arg(long, default_value_t = 200)]
        runs: usize,
    },
}
type Outcome = std::result::Result<(i32, Value), (i32, String)>;
fn invalid(e: String) -> (i32, String) {
    (2, e)
}
fn integrity(e: String) -> (i32, String) {
    (3, e)
}
fn internal(e: String) -> (i32, String) {
    (5, e)
}
fn scenario(p: &Path, policy: Option<String>) -> std::result::Result<Scenario, (i32, String)> {
    let mut s = Scenario::parse(&ev::read(p, 1 << 20).map_err(internal)?).map_err(invalid)?;
    if let Some(v) = policy {
        s.policy = match v.as_str() {
            "volatile" => Policy::Volatile,
            "durable" => Policy::Durable,
            _ => return Err(invalid("policy must be durable or volatile".into())),
        }
    }
    get(&s.model).map_err(invalid)?;
    Ok(s)
}
fn pair(s: &Scenario, a: &Trace, b: &Trace) -> Value {
    json!({"scenario":s,"left":a,"right":b})
}
fn html(path: &Path, data: Value) -> Result<()> {
    let text = canonical(&data)
        .replace('<', "\\u003c")
        .replace('>', "\\u003e")
        .replace('&', "\\u0026");
    ev::file(
        path,
        &include_str!("../../../studio/index.html").replace("/*DATA*/null", &text),
    )
}
fn demo(out: &Path) -> Result<()> {
    ev::publish(out, |dir| {
        let (mut pairs, mut grid) = (vec![], vec![]);
        for (name, input) in [
            (
                "checkout",
                include_bytes!("../../../examples/retry.json").as_slice(),
            ),
            (
                "queue",
                include_bytes!("../../../examples/queue.json").as_slice(),
            ),
        ] {
            let s = Scenario::parse(input)?;
            let m = get(&s.model)?;
            let t = run(&s, m)?;
            let original = ev::save(&dir.join(format!("{name}-original")), &s, &t, &Value::Null)?;
            let red = reduce(&s, m, 200)?;
            let mut f = red.candidate.clone();
            f.policy = Policy::Durable;
            let fixed = run(&f, m)?;
            if fixed.status != "pass" || !red.minimal {
                return Err("control failed".into());
            }
            ev::save(
                &dir.join(format!("{name}-bad")),
                &red.candidate,
                &red.trace,
                &json!({"parent":original["scenario"],"trials":red.history,"minimal":true}),
            )?;
            ev::save(&dir.join(format!("{name}-fixed")), &f, &fixed, &Value::Null)?;
            for variant in [("bad", &red.candidate, &red.trace), ("fixed", &f, &fixed)] {
                let (cfg, trace, _) = ev::load(&dir.join(format!("{name}-{}", variant.0)))?;
                ev::verify(&cfg, &trace, m)?;
            }
            pairs.push(pair(&red.candidate, &red.trace, &fixed));
            if name == "checkout" {
                for spec in [&red.candidate, &f] {
                    let r = sweep(spec, m, None, 400)?;
                    grid.push(json!({"summary":r.summary,"rows":r.rows}))
                }
            }
        }
        html(&dir.join("Studio.html"), json!({"pairs":pairs,"grid":grid}))
    })
}
fn execute(c: Command) -> Outcome {
    match c {
        Command::History { file, budget } => {
            let h = serde_json::from_slice(&ev::read(&file, 1 << 20).map_err(internal)?)
                .map_err(|e| invalid(e.to_string()))?;
            let v = chronos_search::properties::history(&h, budget).map_err(invalid)?;
            Ok((
                match v["status"].as_str() {
                    Some("linearizable") => 0,
                    Some("violation") => 1,
                    _ => 4,
                },
                v,
            ))
        }
        Command::Audit { directory, rule } => {
            let (s, t, _) = ev::load(&directory).map_err(integrity)?;
            ev::verify(&s, &t, get(&s.model).map_err(invalid)?).map_err(integrity)?;
            let prop = serde_json::from_slice(&ev::read(&rule, 1 << 20).map_err(internal)?)
                .map_err(|e| invalid(e.to_string()))?;
            let mut v = chronos_search::properties::monitor(&t, prop).map_err(invalid)?;
            if t.events.len() > 10000 {
                return Err(invalid("clock report bounded at 10000 events".into()));
            }
            v["clocks"] = json!(t.clocks().map_err(internal)?);
            Ok((
                match v["status"].as_str() {
                    Some("satisfied") => 0,
                    Some("violation") => 1,
                    _ => 4,
                },
                v,
            ))
        }

        Command::Init { file } => {
            ev::file(&file, include_str!("../../../examples/starter.json")).map_err(internal)?;
            Ok((0, json!({"created":file})))
        }
        Command::Test {
            file,
            runs,
            jobs,
            seed,
            out,
            raw,
        } => campaign::run_batches(&scenario(&file, None)?, runs, jobs, seed, &out, raw),
        Command::Recover {
            file,
            runs,
            jobs,
            seed,
            out,
        } => recovery::recover(&scenario(&file, None)?, runs, jobs, seed, &out),
        Command::Snapshot { file, after, out } => {
            let s = scenario(&file, None)?;
            let m = get(&s.model).map_err(invalid)?;
            let cp = initial(&s, m)
                .and_then(|c| c.seek(m, after))
                .map_err(invalid)?;
            let data = cp.encode().map_err(internal)?;
            ev::file(&out, std::str::from_utf8(&data).unwrap()).map_err(internal)?;
            Ok((
                0,
                json!({"model":s.model,"after":after,"digest":digest(&data),"state":cp.fingerprint()}),
            ))
        }
        Command::Resume {
            file,
            digest,
            model,
        } => {
            let m = get(&model).map_err(invalid)?;
            let cp = Checkpoint::restore(&ev::read(&file, 64 << 20).map_err(internal)?, &digest, m)
                .map_err(integrity)?;
            let t = cp.resume(m).map_err(internal)?;
            Ok((t.exit(), json!(t)))
        }
        Command::Studio { file, out } => {
            let mut s = scenario(&file, Some("volatile".into()))?;
            let m = get(&s.model).map_err(invalid)?;
            let t = run(&s, m).map_err(invalid)?;
            s.policy = Policy::Durable;
            let f = run(&s, m).map_err(invalid)?;
            s.policy = Policy::Volatile;
            html(&out, json!({"pairs":[pair(&s,&t,&f)],"grid":[]})).map_err(internal)?;
            Ok((0, json!({"report":out})))
        }

        Command::Run {
            strict,
            scenario: p,
            out,
            policy,
        } => {
            let s = scenario(&p, policy)?;
            let t = run(&s, get(&s.model).map_err(invalid)?).map_err(invalid)?;
            let activity = t.activity(&s);
            let unused = activity
                .iter()
                .filter(|(_, n)| **n == 0)
                .map(|(id, _)| id)
                .collect::<Vec<_>>();
            let info = ev::save(&out, &s, &t, &Value::Null).map_err(internal)?;
            Ok((
                if strict && !unused.is_empty() {
                    4
                } else {
                    t.exit()
                },
                json!({"strict_satisfied":unused.is_empty(),"unmatched":unused,"activity":activity,"status":t.status,"reason":t.reason,"path":out,"count":t.events.len(),"ms":t.events.last().unwrap().input.ms,"digest":info["events"]}),
            ))
        }
        Command::Inspect { directory } => {
            let (_, _, info) = ev::load(&directory).map_err(integrity)?;
            Ok((0, info))
        }
        Command::Replay { directory, .. } => {
            let (s, t, info) = ev::load(&directory).map_err(integrity)?;
            ev::verify(&s, &t, get(&s.model).map_err(invalid)?).map_err(integrity)?;
            Ok((
                0,
                json!({"verified":true,"status":t.status,"reason":t.reason,"digest":info["events"]}),
            ))
        }
        Command::Reduce {
            directory,
            out,
            budget,
        } => {
            if budget > 2000 {
                return Err(invalid("budget exceeds 2000".into()));
            }
            let (s, t, info) = ev::load(&directory).map_err(integrity)?;
            let m = get(&s.model).map_err(invalid)?;
            ev::verify(&s, &t, m).map_err(integrity)?;
            let r = reduce(&s, m, budget).map_err(invalid)?;
            ev::save(
                &out,
                &r.candidate,
                &r.trace,
                &json!({"parent":info["scenario"],"trials":r.history,"minimal":r.minimal}),
            )
            .map_err(internal)?;
            Ok((
                if r.minimal { 0 } else { 4 },
                json!({"minimal":r.minimal,"before":s.faults.len(),"after":r.candidate.faults.len(),"trials":r.history.len(),"path":out,"rule":r.trace.reason}),
            ))
        }
        Command::Sweep {
            scenario: p,
            out,
            policy,
            seed,
            guided,
            runs,
            grid,
        } => {
            let s = scenario(&p, policy)?;
            if s.model == "routes/1"
                || grid.as_deref().is_some_and(|g| g != "checkout-v1")
                || !(1..=10000).contains(&runs)
                || seed.is_none() && s.model != "checkout/1"
            {
                return Err(invalid(
                    "use checkout-v1 for checkout, or --seed with 1..10000 runs".into(),
                ));
            }
            let r = chronos_search::search(&s, get(&s.model).map_err(invalid)?, seed, runs, guided)
                .map_err(invalid)?;
            ev::publish(&out, |dir| {
                ev::file(&dir.join("input.json"), &canonical(&s))?;
                ev::file(
                    &dir.join("cases.jsonl"),
                    &r.rows
                        .iter()
                        .map(|v| canonical(v) + "\n")
                        .collect::<String>(),
                )?;
                if let Some((cfg, t)) = &r.witness {
                    ev::save(&dir.join("first"), cfg, t, &r.summary)?;
                }
                ev::file(&dir.join("summary.json"), &canonical(&r.summary))
            })
            .map_err(internal)?;
            Ok((r.exit, r.summary))
        }
        Command::Compare {
            left,
            right,
            html: path,
        } => {
            let (mut s, a, _) = ev::load(&left).map_err(integrity)?;
            let (f, b, _) = ev::load(&right).map_err(integrity)?;
            if s.policy != Policy::Volatile || f.policy != Policy::Durable {
                return Err(invalid("expected volatile then durable".into()));
            }
            let m = get(&s.model).map_err(invalid)?;
            ev::verify(&s, &a, m).map_err(integrity)?;
            s.policy = f.policy;
            if s != f {
                return Err(invalid("different schedules".into()));
            }
            ev::verify(&f, &b, m).map_err(integrity)?;
            s.policy = Policy::Volatile;
            html(&path, json!({"pairs":[pair(&s,&a,&b)],"grid":[]})).map_err(internal)?;
            Ok((0, json!({"report":path,"left":a.status,"right":b.status})))
        }
        Command::Check {
            scenario: p,
            expect,
        } => {
            let mut s = scenario(&p, Some("volatile".into()))?;
            let m = get(&s.model).map_err(invalid)?;
            let a = run(&s, m).map_err(internal)?;
            s.policy = Policy::Durable;
            let b = run(&s, m).map_err(internal)?;
            let ok = a.status == "violation" && a.reason == expect && b.status == "pass";
            Ok((
                if ok { 0 } else { 1 },
                json!({"matched":ok,"rule":a.reason,"control":b.status,"key":s.request_id}),
            ))
        }
        Command::Regress { file } => {
            let data = ev::read(&file, 150 << 20).map_err(internal)?;
            let expected: Value =
                serde_json::from_slice(&data).map_err(|e| invalid(e.to_string()))?;
            let s =
                Scenario::parse(canonical(&expected["scenario"]).as_bytes()).map_err(invalid)?;
            let m = get(&s.model).map_err(invalid)?;
            let edit: Intervention = serde_json::from_value(expected["edit"].clone())
                .map_err(|e| invalid(e.to_string()))?;
            let t = run(&s, m).map_err(internal)?;
            let mut actual = branch(&s, m, &edit).map_err(invalid)?;
            actual["ancestors"] = json!(t.ancestors(t.events.len() - 1));
            actual["scenario"] = json!(s);
            actual["parent"] = json!(ev::trace_digest(&t));
            if actual != expected {
                return Err(integrity("branch changed".into()));
            }
            Ok((
                0,
                json!({"verified":true,"branch":actual["branch"]["status"],"baseline":t.status}),
            ))
        }
        Command::Fork {
            directory,
            after,
            event,
            delay_ms,
            out,
        } => {
            let (s, t, meta) = ev::load(&directory).map_err(integrity)?;
            let m = get(&s.model).map_err(invalid)?;
            ev::verify(&s, &t, m).map_err(integrity)?;
            let mut report = branch(
                &s,
                m,
                &Intervention {
                    after,
                    event,
                    delay_ms,
                },
            )
            .map_err(invalid)?;
            report["parent"] = meta["events"].clone();
            report["scenario"] = json!(s);
            report["ancestors"] = json!(t.ancestors(t.events.len() - 1));
            ev::file(&out, &canonical(&report)).map_err(internal)?;
            Ok((
                0,
                json!({"out":out,"baseline":report["baseline"]["status"],"branch":report["branch"]["status"]}),
            ))
        }
        Command::Explore {
            program,
            budget,
            por,
            dfs,
            dpor,
            legacy_dpor,
        } => {
            let p = serde_json::from_slice(&ev::read(&program, 1 << 20).map_err(internal)?)
                .map_err(|e| invalid(e.to_string()))?;
            let report = if dpor {
                chronos_search::explorer::dynamic(&p, budget)
            } else if legacy_dpor {
                chronos_search::explorer::dynamic_legacy(&p, budget)
            } else {
                chronos_search::explorer::explore(&p, budget, por, dfs)
            }
            .map_err(invalid)?;
            Ok((
                match report["status"].as_str() {
                    Some("safe") => 0,
                    Some("violation") => 1,
                    _ => 4,
                },
                report,
            ))
        }
        Command::Demo { out } => {
            demo(&out).map_err(internal)?;
            Ok((
                0,
                json!({"report":out.join("Studio.html"),"models":2,"schedules":800}),
            ))
        }
        Command::Doctor => ops::doctor(),
        Command::Explain {
            bundle,
            endpoint,
            model,
            timeout_ms,
            no_ai,
        } => ops::explain(&bundle, endpoint, model, timeout_ms, no_ai),
        Command::Benchmark { scenario, runs } => ops::benchmark(scenario, runs),
    }
}
fn main() {
    let args = Args::parse();
    let (code, v) = execute(args.command).unwrap_or_else(|(c, msg)| (c, json!({"error":msg})));
    if args.json {
        println!("{}", canonical(&v))
    } else if code == 0 || code == 1 || code == 4 {
        println!("{}", serde_json::to_string_pretty(&v).unwrap())
    } else {
        eprintln!("{v}")
    }
    std::process::exit(code)
}
