use chronos_core::*;
use chronos_evidence as ev;
use chronos_models::Checkout;
use serde_json::{Value, json};
use std::fs;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};
use std::thread;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

fn bin() -> &'static str {
    env!("CARGO_BIN_EXE_chronos")
}

fn temp_dir(prefix: &str) -> PathBuf {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos();
    let dir = std::env::temp_dir().join(format!("chronos-{prefix}-{}-{nanos}", std::process::id()));
    fs::create_dir_all(&dir).unwrap();
    dir
}

fn run_cli(args: &[&str]) -> Output {
    Command::new(bin()).args(args).output().unwrap()
}

fn parse_stdout(out: &Output) -> Value {
    serde_json::from_slice(&out.stdout).unwrap_or_else(|e| {
        panic!(
            "stdout not valid JSON: {e}\nstdout={}\nstderr={}",
            String::from_utf8_lossy(&out.stdout),
            String::from_utf8_lossy(&out.stderr)
        )
    })
}

fn create_sample_bundle(dir: &Path) -> (PathBuf, Scenario, Trace) {
    let s = Scenario::parse(include_bytes!("../../../examples/retry.json")).unwrap();
    let t = run(&s, &Checkout).unwrap();
    let bundle = dir.join("bundle");
    ev::save(&bundle, &s, &t, &json!({})).unwrap();
    (bundle, s, t)
}

#[test]
fn doctor_reports_host_tools_env_and_determinism() {
    let out = run_cli(&["--json", "doctor"]);
    assert_eq!(out.status.code(), Some(0));
    let v = parse_stdout(&out);
    assert_eq!(v["status"], "ok");
    assert_eq!(v["engine"], "chronos/0.3.0");
    assert!(v["host"]["arch"].as_str().is_some_and(|s| !s.is_empty()));
    assert!(v["host"]["os"].as_str().is_some_and(|s| !s.is_empty()));
    assert!(v["host"]["cpus"].as_u64().is_some_and(|n| n >= 1));
    assert!(v["tools"].is_object());
    assert!(v["environment"].is_object());
    assert_eq!(v["determinism"]["passed"], true);
    assert_eq!(v["determinism"]["runs"], 2);
    assert!(
        v["determinism"]["digest"]
            .as_str()
            .is_some_and(|d| d.len() == 64)
    );
}

#[test]
fn benchmark_runs_and_rejects_invalid_count() {
    let out = run_cli(&["--json", "benchmark", "--runs", "25"]);
    assert_eq!(out.status.code(), Some(0));
    let v = parse_stdout(&out);
    assert_eq!(v["runs"], 25);
    assert_eq!(v["determinism_ok"], true);
    assert_eq!(
        v["events_total"].as_u64().unwrap(),
        25 * v["events_per_run"].as_u64().unwrap()
    );
    assert!(v["runs_per_sec"].as_f64().is_some_and(|x| x > 0.0));
    assert!(v["events_per_sec"].as_f64().is_some_and(|x| x > 0.0));

    let bad = run_cli(&["--json", "benchmark", "--runs", "0"]);
    assert_eq!(bad.status.code(), Some(2));
}

#[test]
fn explain_deterministic_no_ai_and_citations() {
    let dir = temp_dir("explain-det");
    let (bundle, _s, t) = create_sample_bundle(&dir);

    let out = run_cli(&["--json", "explain", bundle.to_str().unwrap(), "--no-ai"]);
    assert_eq!(out.status.code(), Some(0));
    let v = parse_stdout(&out);
    assert_eq!(v["mode"], "deterministic");
    assert_eq!(v["verdict"]["status"], t.status);
    assert_eq!(v["verdict"]["reason"], t.reason);
    assert_eq!(v["verdict"]["authoritative"], true);
    assert!(v["ai_commentary"].is_null());

    let obs = v["observations"].as_array().unwrap();
    let inf = v["inferences"].as_array().unwrap();
    assert!(!obs.is_empty());
    assert!(!inf.is_empty());
    assert!(obs.iter().all(|o| o["kind"] == "observation"));
    assert!(inf.iter().all(|i| i["kind"] == "inference"));

    for c in v["citations"].as_array().unwrap() {
        let idx = c.as_u64().unwrap() as usize;
        assert!(idx < t.events.len(), "cited event {idx} out of bounds");
    }

    fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn explain_falls_back_on_offline_malformed_and_timeout_endpoints() {
    let dir = temp_dir("explain-fb");
    let (bundle, _s, t) = create_sample_bundle(&dir);

    // 1. Offline / closed port
    let closed_port = {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        l.local_addr().unwrap().port()
    };
    let closed_ep = format!("127.0.0.1:{closed_port}");
    let out = run_cli(&[
        "--json",
        "explain",
        bundle.to_str().unwrap(),
        "--endpoint",
        &closed_ep,
        "--timeout-ms",
        "200",
    ]);
    assert_eq!(out.status.code(), Some(0));
    let v = parse_stdout(&out);
    assert_eq!(v["mode"], "deterministic");
    assert!(v["fallback_reason"].as_str().is_some());
    assert_eq!(v["verdict"]["status"], t.status);

    // 2. Malformed HTTP / JSON reply
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let ep = listener.local_addr().unwrap().to_string();
    let handle = thread::spawn(move || {
        if let Ok((mut stream, _)) = listener.accept() {
            let mut buf = [0u8; 4096];
            let _ = stream.read(&mut buf);
            let _ = stream.write_all(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n{broken-json",
            );
            let _ = stream.flush();
        }
    });
    let out = run_cli(&[
        "--json",
        "explain",
        bundle.to_str().unwrap(),
        "--endpoint",
        &ep,
        "--timeout-ms",
        "500",
    ]);
    handle.join().unwrap();
    assert_eq!(out.status.code(), Some(0));
    let v = parse_stdout(&out);
    assert_eq!(v["mode"], "deterministic");
    assert!(
        v["fallback_reason"]
            .as_str()
            .is_some_and(|s| s.contains("malformed"))
    );
    assert_eq!(v["verdict"]["status"], t.status);

    // 3. Timeout endpoint (accepts and stalls)
    let slow_listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let slow_ep = slow_listener.local_addr().unwrap().to_string();
    let slow_handle = thread::spawn(move || {
        if let Ok((stream, _)) = slow_listener.accept() {
            thread::sleep(Duration::from_millis(450));
            drop(stream);
        }
    });
    let out = run_cli(&[
        "--json",
        "explain",
        bundle.to_str().unwrap(),
        "--endpoint",
        &slow_ep,
        "--timeout-ms",
        "120",
    ]);
    slow_handle.join().unwrap();
    assert_eq!(out.status.code(), Some(0));
    let v = parse_stdout(&out);
    assert_eq!(v["mode"], "deterministic");
    assert!(v["fallback_reason"].as_str().is_some());

    // 4. Valid loopback OpenAI-compatible reply remains advisory only
    let ok_listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let ok_ep = ok_listener.local_addr().unwrap().to_string();
    let ok_handle = thread::spawn(move || {
        if let Ok((mut stream, _)) = ok_listener.accept() {
            let mut buf = [0u8; 4096];
            let _ = stream.read(&mut buf);
            let body = r#"{"choices":[{"message":{"content":"Advisory: fault activated before violation; verdict should remain unchanged."}}]}"#;
            let resp = format!(
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            );
            let _ = stream.write_all(resp.as_bytes());
            let _ = stream.flush();
        }
    });
    let out = run_cli(&[
        "--json",
        "explain",
        bundle.to_str().unwrap(),
        "--endpoint",
        &ok_ep,
        "--timeout-ms",
        "500",
    ]);
    ok_handle.join().unwrap();
    assert_eq!(out.status.code(), Some(0));
    let v = parse_stdout(&out);
    assert_eq!(v["mode"], "ai_assisted");
    assert_eq!(v["ai_commentary"]["advisory_only"], true);
    assert_eq!(v["verdict"]["authoritative"], true);
    assert_eq!(v["verdict"]["status"], t.status);

    fs::remove_dir_all(&dir).unwrap();
}

#[test]
fn explain_and_load_reject_invalid_manifest_and_truncation() {
    let dir = temp_dir("bundle-reject");
    let (bundle, s, t) = create_sample_bundle(&dir);

    // 1. Invalid manifest JSON
    let bad_manifest = dir.join("bad-manifest");
    ev::save(&bad_manifest, &s, &t, &json!({})).unwrap();
    fs::write(bad_manifest.join("manifest.json"), b"{not valid json").unwrap();
    assert!(ev::load(&bad_manifest).is_err());
    let out = run_cli(&[
        "--json",
        "explain",
        bad_manifest.to_str().unwrap(),
        "--no-ai",
    ]);
    assert_eq!(out.status.code(), Some(3));

    // 2. Tampered manifest digest
    let bad_digest = dir.join("bad-digest");
    ev::save(&bad_digest, &s, &t, &json!({})).unwrap();
    let orig = fs::read_to_string(bad_digest.join("manifest.json")).unwrap();
    fs::write(
        bad_digest.join("manifest.json"),
        orig.replace(&ev::trace_digest(&t), &"f".repeat(64)),
    )
    .unwrap();
    assert!(ev::load(&bad_digest).is_err());

    // 3. Truncated events.jsonl
    let trunc = dir.join("truncated");
    ev::save(&trunc, &s, &t, &json!({})).unwrap();
    let ev_bytes = fs::read(trunc.join("events.jsonl")).unwrap();
    fs::write(trunc.join("events.jsonl"), &ev_bytes[..ev_bytes.len() / 2]).unwrap();
    assert!(ev::load(&trunc).is_err());
    let out = run_cli(&["--json", "explain", trunc.to_str().unwrap(), "--no-ai"]);
    assert_eq!(out.status.code(), Some(3));

    // 4. Truncated events.jsonl breaks save_streaming/read_indexed
    let streamed = dir.join("streamed");
    let info = ev::save_streaming(&streamed, &s, &Checkout, &json!({}), 64 << 20).unwrap();
    assert_eq!(info["count"], t.events.len());
    assert_eq!(
        ev::read_indexed(&streamed, t.events.len() - 1).unwrap(),
        *t.events.last().unwrap()
    );
    let s_bytes = fs::read(streamed.join("events.jsonl")).unwrap();
    fs::write(
        streamed.join("events.jsonl"),
        &s_bytes[..s_bytes.len() - 10],
    )
    .unwrap();
    assert!(ev::read_indexed(&streamed, t.events.len() - 1).is_err());

    // 5. Non-canonical scenario.json rejected
    let noncanon = dir.join("noncanon");
    ev::save(&noncanon, &s, &t, &json!({})).unwrap();
    let raw_s = fs::read_to_string(noncanon.join("scenario.json")).unwrap();
    fs::write(noncanon.join("scenario.json"), format!(" {raw_s}")).unwrap();
    assert!(ev::load(&noncanon).is_err());

    // 6. Non-empty choices.jsonl rejected
    let bad_choices = dir.join("bad-choices");
    ev::save(&bad_choices, &s, &t, &json!({})).unwrap();
    fs::write(bad_choices.join("choices.jsonl"), b"x\n").unwrap();
    assert!(ev::load(&bad_choices).is_err());

    // Reference valid bundle stays intact
    assert!(ev::load(&bundle).is_ok());

    fs::remove_dir_all(&dir).unwrap();
}
