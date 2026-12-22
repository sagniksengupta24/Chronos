//! Operational subcommands: `doctor`, `explain`, and `benchmark`.
//! All commands keep frozen bundle verification authoritative and add zero external crates.
use super::*;
use std::collections::BTreeSet;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream, ToSocketAddrs};
use std::process::Command as Proc;
use std::time::{Duration, Instant};

const DEFAULT_EXPLAIN_ENDPOINT: &str = "127.0.0.1:11434";
const DEFAULT_EXPLAIN_MODEL: &str = "llama3";
const MAX_HTTP_RESPONSE: usize = 64 * 1024;
const MAX_AI_COMMENTARY_CHARS: usize = 4096;
const MAX_OBSERVATIONS: usize = 16;

fn tool_version(name: &str) -> Value {
    match Proc::new(name).arg("--version").output() {
        Ok(out) if out.status.success() => {
            let text = String::from_utf8_lossy(&out.stdout);
            let fallback = String::from_utf8_lossy(&out.stderr);
            let line = text
                .lines()
                .find(|l| !l.trim().is_empty())
                .or_else(|| fallback.lines().find(|l| !l.trim().is_empty()))
                .unwrap_or("")
                .trim();
            if line.is_empty() {
                Value::Null
            } else {
                json!(line)
            }
        }
        _ => Value::Null,
    }
}

fn current_rss_kb() -> Value {
    let pid = std::process::id().to_string();
    match Proc::new("ps").args(["-o", "rss=", "-p", &pid]).output() {
        Ok(out) if out.status.success() => {
            let raw = String::from_utf8_lossy(&out.stdout);
            match raw.trim().parse::<u64>() {
                Ok(kb) => json!(kb),
                Err(_) => Value::Null,
            }
        }
        _ => Value::Null,
    }
}

pub fn doctor() -> Outcome {
    let cpus = std::thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(1);
    let mut env_report = serde_json::Map::new();
    for key in [
        "RUSTUP_HOME",
        "CARGO_HOME",
        "RUSTUP_TOOLCHAIN",
        "CARGO_TARGET_DIR",
        "CARGO_BUILD_JOBS",
    ] {
        env_report.insert(
            key.into(),
            match std::env::var(key) {
                Ok(v) if !v.is_empty() => json!(v),
                _ => Value::Null,
            },
        );
    }

    let mut tools = serde_json::Map::new();
    for t in ["rustc", "cargo", "python3", "git", "node", "go", "docker"] {
        tools.insert(t.into(), tool_version(t));
    }

    let det = (|| -> Result<Value> {
        let s = Scenario::parse(include_bytes!("../../../examples/retry.json"))?;
        let m = get(&s.model)?;
        let t1 = run(&s, m)?;
        let t2 = run(&s, m)?;
        let d1 = ev::trace_digest(&t1);
        let d2 = ev::trace_digest(&t2);
        let passed = d1 == d2
            && t1.status == t2.status
            && t1.reason == t2.reason
            && t1.events.len() == t2.events.len();
        Ok(json!({
            "passed": passed,
            "runs": 2,
            "model": s.model,
            "events": t1.events.len(),
            "status": t1.status,
            "reason": t1.reason,
            "digest": d1
        }))
    })()
    .map_err(internal)?;

    let ok = det["passed"] == json!(true);
    let code = if ok { 0 } else { 5 };
    Ok((
        code,
        json!({
            "status": if ok { "ok" } else { "error" },
            "engine": "chronos/0.3.0",
            "release": "0.9.0-rc.1",
            "host": {
                "os": std::env::consts::OS,
                "arch": std::env::consts::ARCH,
                "family": std::env::consts::FAMILY,
                "pointer_width": usize::BITS,
                "cpus": cpus
            },
            "tools": tools,
            "environment": env_report,
            "determinism": det
        }),
    ))
}

fn is_loopback_endpoint(endpoint: &str) -> std::result::Result<SocketAddr, String> {
    let stripped = endpoint
        .strip_prefix("http://")
        .unwrap_or(endpoint)
        .split('/')
        .next()
        .unwrap_or("");
    if endpoint.starts_with("https://") {
        return Err("https endpoints are not supported by the built-in loopback client".into());
    }
    let addrs: Vec<SocketAddr> = stripped
        .to_socket_addrs()
        .map_err(|e| format!("invalid endpoint address: {e}"))?
        .collect();
    let addr = addrs
        .into_iter()
        .find(|a| a.ip().is_loopback())
        .ok_or_else(|| "endpoint must resolve to a loopback address (127.0.0.1/::1)".to_string())?;
    Ok(addr)
}

fn parse_http_json_reply(raw: &[u8]) -> Result<String> {
    let text = std::str::from_utf8(raw).map_err(|_| "non-UTF8 endpoint reply".to_string())?;
    let (head, body) = text
        .split_once("\r\n\r\n")
        .or_else(|| text.split_once("\n\n"))
        .ok_or_else(|| "malformed HTTP response headers".to_string())?;
    let status_line = head
        .lines()
        .next()
        .ok_or_else(|| "missing HTTP status line".to_string())?;
    let code: u16 = status_line
        .split_whitespace()
        .nth(1)
        .ok_or_else(|| "malformed HTTP status line".to_string())?
        .parse()
        .map_err(|_| "invalid HTTP status code".to_string())?;
    if !(200..300).contains(&code) {
        return Err(format!("endpoint returned HTTP {code}"));
    }
    let parsed: Value =
        serde_json::from_str(body.trim()).map_err(|_| "malformed JSON endpoint reply")?;
    let content = parsed["choices"][0]["message"]["content"]
        .as_str()
        .or_else(|| parsed["response"].as_str())
        .ok_or_else(|| "endpoint reply missing text content field".to_string())?;
    let cleaned: String = content
        .chars()
        .filter(|c| !c.is_control() || *c == '\n' || *c == '\t')
        .take(MAX_AI_COMMENTARY_CHARS)
        .collect();
    let trimmed = cleaned.trim();
    if trimmed.is_empty() {
        return Err("endpoint returned empty commentary".into());
    }
    Ok(trimmed.to_string())
}

fn query_loopback_ai(
    endpoint: &str,
    model: &str,
    timeout_ms: u64,
    summary_prompt: &str,
) -> Result<String> {
    let addr = is_loopback_endpoint(endpoint)?;
    let timeout = Duration::from_millis(timeout_ms.clamp(50, 10_000));
    let mut stream = TcpStream::connect_timeout(&addr, timeout)
        .map_err(|e| format!("endpoint unavailable or timed out: {e}"))?;
    stream
        .set_read_timeout(Some(timeout))
        .map_err(|e| e.to_string())?;
    stream
        .set_write_timeout(Some(timeout))
        .map_err(|e| e.to_string())?;

    let payload = json!({
        "model": model,
        "temperature": 0,
        "messages": [
            {
                "role": "system",
                "content": "You summarize verified Chronos trace observations concisely. Distinguish observations from inferences. Never override or decide the verdict."
            },
            {
                "role": "user",
                "content": summary_prompt
            }
        ]
    });
    let body = canonical(&payload);
    let req = format!(
        "POST /v1/chat/completions HTTP/1.1\r\nHost: {addr}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
        body.len()
    );
    stream
        .write_all(req.as_bytes())
        .map_err(|e| format!("endpoint write failed: {e}"))?;
    stream.flush().map_err(|e| e.to_string())?;

    let mut buf = Vec::new();
    stream
        .take((MAX_HTTP_RESPONSE + 1) as u64)
        .read_to_end(&mut buf)
        .map_err(|e| format!("endpoint read failed or timed out: {e}"))?;
    if buf.len() > MAX_HTTP_RESPONSE {
        return Err("endpoint reply exceeded 64 KiB cap".into());
    }
    parse_http_json_reply(&buf)
}

pub fn explain(
    directory: &Path,
    endpoint: Option<String>,
    model: Option<String>,
    timeout_ms: u64,
    no_ai: bool,
) -> Outcome {
    let (s, t, info) = ev::load(directory).map_err(integrity)?;
    ev::verify(&s, &t, get(&s.model).map_err(invalid)?).map_err(integrity)?;

    let mut chosen = BTreeSet::new();
    chosen.insert(0usize);
    for r in &t.events {
        if (!r.activated.is_empty() || r.failure.is_some()) && chosen.len() < MAX_OBSERVATIONS {
            chosen.insert(r.index);
        }
    }
    if let Some(last) = t.events.last() {
        chosen.insert(last.index);
    }

    let mut observations = Vec::new();
    let mut citations = Vec::new();
    let mut fault_events = Vec::new();
    for idx in &chosen {
        let r = &t.events[*idx];
        citations.push(r.index);
        if !r.activated.is_empty() {
            fault_events.push(r.index);
        }
        let post_prefix = r.post.chars().take(12).collect::<String>();
        let fact = if let Some(fail) = &r.failure {
            format!(
                "Event #{index} (id={id}, t={ms}ms, actor={actor}, event={ev}) recorded outcome={out} with failure={fail} [post={post_prefix}].",
                index = r.index,
                id = r.input.id,
                ms = r.input.ms,
                actor = r.input.actor,
                ev = r.input.event,
                out = r.outcome,
            )
        } else if !r.activated.is_empty() {
            format!(
                "Event #{index} (id={id}, t={ms}ms, actor={actor}, event={ev}) activated faults {faults:?} and recorded outcome={out} [post={post_prefix}].",
                index = r.index,
                id = r.input.id,
                ms = r.input.ms,
                actor = r.input.actor,
                ev = r.input.event,
                faults = r.activated,
                out = r.outcome,
            )
        } else {
            format!(
                "Event #{index} (id={id}, t={ms}ms, actor={actor}, event={ev}) recorded outcome={out} [post={post_prefix}].",
                index = r.index,
                id = r.input.id,
                ms = r.input.ms,
                actor = r.input.actor,
                ev = r.input.event,
                out = r.outcome,
            )
        };
        observations.push(json!({
            "kind": "observation",
            "event_index": r.index,
            "input_id": r.input.id,
            "ms": r.input.ms,
            "actor": r.input.actor,
            "event": r.input.event,
            "outcome": r.outcome,
            "activated": r.activated,
            "failure": r.failure,
            "text": fact
        }));
    }

    let mut inferences = Vec::new();
    let last_idx = t.events.len().saturating_sub(1);
    if t.status == "violation" {
        if s.policy == Policy::Volatile && !fault_events.is_empty() {
            inferences.push(json!({
                "kind": "inference",
                "confidence": "heuristic",
                "cited_events": fault_events,
                "text": format!(
                    "The bundle ran under volatile policy and activated faults at event(s) {fault_events:?} before violation '{}' at event #{last_idx}; unpersisted state across faults is a plausible contributing factor. This inference does not alter the verified verdict.",
                    t.reason
                )
            }));
        } else {
            inferences.push(json!({
                "kind": "inference",
                "confidence": "heuristic",
                "cited_events": [last_idx],
                "text": format!(
                    "Invariant violation '{}' surfaced at event #{last_idx} after {} total transitions. Inspect preceding events to isolate the minimal trigger. This inference does not alter the verified verdict.",
                    t.reason,
                    t.events.len()
                )
            }));
        }
    } else if t.status == "pass" {
        inferences.push(json!({
            "kind": "inference",
            "confidence": "heuristic",
            "cited_events": citations,
            "text": format!(
                "No invariant violation occurred across {} verified events under {:?} policy (faults observed at {fault_events:?}). Passing one schedule does not prove absence of bugs under other schedules.",
                t.events.len(),
                s.policy
            )
        }));
    } else {
        inferences.push(json!({
            "kind": "inference",
            "confidence": "heuristic",
            "cited_events": [last_idx],
            "text": format!(
                "The verified run ended with non-decisive status '{}' ({}) at event #{last_idx}.",
                t.status, t.reason
            )
        }));
    }

    let mut mode = "deterministic";
    let mut ai_commentary = Value::Null;
    let mut fallback_reason = Value::Null;

    if no_ai {
        fallback_reason = json!("disabled by --no-ai");
    } else {
        let ep = endpoint
            .or_else(|| std::env::var("CHRONOS_EXPLAIN_ENDPOINT").ok())
            .filter(|v| !v.trim().is_empty())
            .unwrap_or_else(|| DEFAULT_EXPLAIN_ENDPOINT.to_string());
        let mdl = model
            .filter(|v| !v.trim().is_empty())
            .unwrap_or_else(|| DEFAULT_EXPLAIN_MODEL.to_string());
        let prompt = format!(
            "Bundle model={} policy={:?} status={} reason={} digest={}\nObservations:\n{}",
            s.model,
            s.policy,
            t.status,
            t.reason,
            info["events"].as_str().unwrap_or(""),
            observations
                .iter()
                .filter_map(|o| o["text"].as_str())
                .collect::<Vec<_>>()
                .join("\n")
        );
        match query_loopback_ai(&ep, &mdl, timeout_ms, &prompt) {
            Ok(content) => {
                mode = "ai_assisted";
                ai_commentary = json!({
                    "source": ep,
                    "model": mdl,
                    "advisory_only": true,
                    "content": content
                });
            }
            Err(err) => {
                fallback_reason = json!(err);
            }
        }
    }

    Ok((
        0,
        json!({
            "mode": mode,
            "fallback_reason": fallback_reason,
            "verdict": {
                "status": t.status,
                "reason": t.reason,
                "authoritative": true,
                "note": "Verdict comes strictly from verified bundle replay; explanations never decide or alter verdicts."
            },
            "bundle": {
                "path": directory,
                "model": s.model,
                "policy": s.policy,
                "request_id": s.request_id,
                "events": t.events.len(),
                "digest": info["events"]
            },
            "citations": citations,
            "observations": observations,
            "inferences": inferences,
            "ai_commentary": ai_commentary
        }),
    ))
}

pub fn benchmark(scenario_path: Option<PathBuf>, runs: usize) -> Outcome {
    if !(1..=10_000).contains(&runs) {
        return Err(invalid("benchmark --runs must be in 1..=10000".into()));
    }
    let s = match scenario_path {
        Some(p) => scenario(&p, None)?,
        None => Scenario::parse(include_bytes!("../../../examples/retry.json")).map_err(invalid)?,
    };
    let m = get(&s.model).map_err(invalid)?;

    let first = run(&s, m).map_err(internal)?;
    let expected_digest = ev::trace_digest(&first);
    let mut total_events = 0usize;
    let mut determinism_ok = true;

    let start = Instant::now();
    for _ in 0..runs {
        let t = run(&s, m).map_err(internal)?;
        total_events += t.events.len();
        if ev::trace_digest(&t) != expected_digest {
            determinism_ok = false;
        }
    }
    let elapsed = start.elapsed();
    let elapsed_ms = elapsed.as_secs_f64() * 1000.0;
    let secs = elapsed.as_secs_f64().max(1e-9);
    let runs_per_sec = (runs as f64) / secs;
    let events_per_sec = (total_events as f64) / secs;

    let code = if determinism_ok { 0 } else { 5 };
    Ok((
        code,
        json!({
            "model": s.model,
            "policy": s.policy,
            "runs": runs,
            "events_total": total_events,
            "events_per_run": first.events.len(),
            "elapsed_ms": (elapsed_ms * 100.0).round() / 100.0,
            "runs_per_sec": (runs_per_sec * 100.0).round() / 100.0,
            "events_per_sec": (events_per_sec * 100.0).round() / 100.0,
            "rss_kb": current_rss_kb(),
            "determinism_ok": determinism_ok,
            "digest": expected_digest,
            "status": first.status,
            "reason": first.reason
        }),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_non_loopback_endpoint() {
        assert!(is_loopback_endpoint("example.com:11434").is_err());
        assert!(is_loopback_endpoint("https://127.0.0.1:11434").is_err());
        assert!(is_loopback_endpoint("127.0.0.1:11434").is_ok());
    }

    #[test]
    fn parses_valid_and_rejects_malformed_http_replies() {
        let valid = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n{\"choices\":[{\"message\":{\"content\":\"Observed fault at event #2.\"}}]}";
        assert_eq!(
            parse_http_json_reply(valid).unwrap(),
            "Observed fault at event #2."
        );

        let non200 = b"HTTP/1.1 500 Internal Server Error\r\n\r\n{}";
        assert!(parse_http_json_reply(non200).is_err());

        let bad_json = b"HTTP/1.1 200 OK\r\n\r\n{not json";
        assert!(parse_http_json_reply(bad_json).is_err());

        let missing_field = b"HTTP/1.1 200 OK\r\n\r\n{\"hello\":\"world\"}";
        assert!(parse_http_json_reply(missing_field).is_err());

        let empty_content =
            b"HTTP/1.1 200 OK\r\n\r\n{\"choices\":[{\"message\":{\"content\":\"   \"}}]}";
        assert!(parse_http_json_reply(empty_content).is_err());
    }
}
