//! Bounded, data-only bundle codec.
use chronos_core::*;
use serde_json::{Value, json};
use std::{
    fs,
    io::{Read, Write},
    path::Path,
};

pub fn read(path: &Path, cap: u64) -> Result<Vec<u8>> {
    let stat = fs::symlink_metadata(path).map_err(|e| e.to_string())?;
    if !stat.is_file() || stat.len() > cap {
        return Err(format!("oversize or non-regular file {}", path.display()));
    }
    let mut b = Vec::new();
    fs::File::open(path)
        .and_then(|f| f.take(cap + 1).read_to_end(&mut b))
        .map_err(|e| e.to_string())?;
    if b.len() as u64 > cap {
        return Err("input too large".into());
    }
    Ok(b)
}
fn line<T: serde::Serialize>(t: &T) -> String {
    canonical(t) + "\n"
}
pub use chronos_core::trace_digest;
fn manifest(s: &Scenario, t: &Trace, extra: &Value) -> Value {
    json!({"format":"chronos.bundle/2","engine":"chronos/0.3.0","lock":digest(include_bytes!("../../../Cargo.lock")),
 "model":s.model,"scenario":digest(line(s).as_bytes()),"events":trace_digest(t),"choices":digest(b""),
 "activity":t.activity(s),"count":t.events.len(),"final":t.events.last().map(|r|&r.post),"status":t.status,"reason":t.reason,"provenance":extra})
}
pub fn file(path: &Path, data: &str) -> Result<()> {
    let mut f = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|e| format!("{}: {e}", path.display()))?;
    f.write_all(data.as_bytes())
        .and_then(|_| f.sync_all())
        .map_err(|e| e.to_string())
}
pub fn publish<F: FnOnce(&Path) -> Result<()>>(path: &Path, build: F) -> Result<()> {
    let parent = path.parent().ok_or("invalid output path")?;
    let name = path
        .file_name()
        .ok_or("output path has no file name")?
        .to_string_lossy();
    fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    if path.try_exists().map_err(|e| e.to_string())? {
        return Err("refusing to overwrite existing output".into());
    }
    let tmp = parent.join(format!(".{name}.{}.pending", std::process::id()));
    fs::create_dir(&tmp).map_err(|e| e.to_string())?;
    let outcome = (|| {
        build(&tmp)?;
        if path.exists() {
            return Err("output appeared during generation".into());
        }
        fs::rename(&tmp, path).map_err(|e| e.to_string())
    })();
    if outcome.is_err() {
        let _ = fs::remove_dir_all(&tmp);
    }
    outcome
}

/// Remove stale `.pending` staging directories left behind by an interrupted writer.
pub fn cleanup_pending(parent: &Path) -> Result<usize> {
    let mut removed = 0usize;
    for entry in fs::read_dir(parent).map_err(|e| e.to_string())? {
        let entry = entry.map_err(|e| e.to_string())?;
        let fname = entry.file_name().to_string_lossy().into_owned();
        if fname.starts_with('.')
            && fname.ends_with(".pending")
            && entry.file_type().map_err(|e| e.to_string())?.is_dir()
        {
            fs::remove_dir_all(entry.path()).map_err(|e| e.to_string())?;
            removed += 1;
        }
    }
    Ok(removed)
}

/// Bounded streaming bundle writer producing `events.jsonl` plus a verified `events.idx`
/// byte-offset index (`event_index,offset,length,post_digest`).
pub fn save_streaming(
    path: &Path,
    s: &Scenario,
    m: &dyn Model,
    extra: &Value,
    max_bytes: u64,
) -> Result<Value> {
    use std::io::Seek;
    let mut info = Value::Null;
    publish(path, |tmp| {
        file(&tmp.join("scenario.json"), &line(s))?;
        file(&tmp.join("choices.jsonl"), "")?;
        let ev_file = fs::File::create_new(tmp.join("events.jsonl")).map_err(|e| e.to_string())?;
        let idx_file = fs::File::create_new(tmp.join("events.idx")).map_err(|e| e.to_string())?;
        let mut ev_out = std::io::BufWriter::new(ev_file);
        let mut idx_out = std::io::BufWriter::new(idx_file);
        let mut hasher = blake3::Hasher::new();
        let mut counts: std::collections::BTreeMap<String, usize> =
            s.faults.iter().map(|f| (f.id().to_owned(), 0)).collect();
        let mut count = 0usize;
        let mut offset = 0u64;
        let mut last_post: Option<String> = None;
        let (status, reason) = stream(s, m, |record| {
            let encoded = line(&record);
            let len = encoded.len() as u64;
            if offset.saturating_add(len) > max_bytes {
                return Err("streaming bundle byte cap exceeded".into());
            }
            ev_out
                .write_all(encoded.as_bytes())
                .map_err(|e| e.to_string())?;
            hasher.update(encoded.as_bytes());
            let idx_line = format!("{},{},{},{}\n", record.index, offset, len, record.post);
            idx_out
                .write_all(idx_line.as_bytes())
                .map_err(|e| e.to_string())?;
            for id in &record.activated {
                *counts.entry(id.clone()).or_default() += 1;
            }
            offset += len;
            last_post = Some(record.post);
            count += 1;
            Ok(())
        })?;
        ev_out
            .flush()
            .and_then(|_| ev_out.get_ref().sync_all())
            .map_err(|e| e.to_string())?;
        idx_out
            .flush()
            .and_then(|_| idx_out.get_ref().sync_all())
            .map_err(|e| e.to_string())?;
        let _ = ev_out.stream_position().map_err(|e| e.to_string())?;
        info = json!({
            "format": "chronos.bundle/2",
            "engine": "chronos/0.3.0",
            "lock": digest(include_bytes!("../../../Cargo.lock")),
            "model": s.model,
            "scenario": digest(line(s).as_bytes()),
            "events": hasher.finalize().to_hex().to_string(),
            "choices": digest(b""),
            "activity": counts,
            "count": count,
            "final": last_post,
            "status": status,
            "reason": reason,
            "provenance": extra,
            "indexed": true
        });
        if line(&info).len() > 1 << 20 {
            return Err("manifest too large".into());
        }
        file(&tmp.join("manifest.json"), &line(&info))
    })?;
    Ok(info)
}

/// Read a single record by index using `events.idx` and verify its offset, length, and post digest.
pub fn read_indexed(path: &Path, target: usize) -> Result<Record> {
    use std::io::{Seek, SeekFrom};
    let idx_bytes = read(&path.join("events.idx"), 64 << 20)?;
    let idx_str = std::str::from_utf8(&idx_bytes).map_err(|e| e.to_string())?;
    let line_in = idx_str
        .lines()
        .nth(target)
        .ok_or_else(|| format!("index entry {target} not found"))?;
    let parts: Vec<&str> = line_in.split(',').collect();
    if parts.len() != 4 {
        return Err("corrupted index entry".into());
    }
    let idx: usize = parts[0].parse().map_err(|_| "invalid index number")?;
    let offset: u64 = parts[1].parse().map_err(|_| "invalid index offset")?;
    let len: u64 = parts[2].parse().map_err(|_| "invalid index length")?;
    let expected_post = parts[3];
    if idx != target || len == 0 || len > (1 << 20) {
        return Err("index entry out of bounds or mismatched".into());
    }
    let mut f = fs::File::open(path.join("events.jsonl")).map_err(|e| e.to_string())?;
    let file_len = f.metadata().map_err(|e| e.to_string())?.len();
    if offset.saturating_add(len) > file_len {
        return Err("index points past end of events.jsonl".into());
    }
    f.seek(SeekFrom::Start(offset)).map_err(|e| e.to_string())?;
    let mut buf = vec![0u8; len as usize];
    f.read_exact(&mut buf).map_err(|e| e.to_string())?;
    let r: Record = serde_json::from_slice(&buf).map_err(|e| format!("corrupt record: {e}"))?;
    if r.index != target || r.post != expected_post || line(&r).as_bytes() != buf.as_slice() {
        return Err("indexed record digest or canonical encoding mismatch".into());
    }
    Ok(r)
}
pub fn save(path: &Path, s: &Scenario, t: &Trace, extra: &Value) -> Result<Value> {
    let info = manifest(s, t, extra);
    publish(path, |tmp| {
        file(&tmp.join("scenario.json"), &line(s))?;
        file(&tmp.join("choices.jsonl"), "")?;
        let out = fs::File::create_new(tmp.join("events.jsonl")).map_err(|e| e.to_string())?;
        let mut out = std::io::BufWriter::new(out);
        for record in &t.events {
            out.write_all(line(record).as_bytes())
                .map_err(|e| e.to_string())?;
        }
        out.flush()
            .and_then(|_| out.get_ref().sync_all())
            .map_err(|e| e.to_string())?;
        if line(&info).len() > 1 << 20 {
            return Err("manifest too large".into());
        }
        file(&tmp.join("manifest.json"), &line(&info))
    })?;
    Ok(info)
}
pub fn load(path: &Path) -> Result<(Scenario, Trace, Value)> {
    if !fs::symlink_metadata(path)
        .map_err(|e| e.to_string())?
        .is_dir()
    {
        return Err("not a run directory".into());
    }
    let meta = read(&path.join("manifest.json"), 1 << 20)?;
    let info: Value = serde_json::from_slice(&meta).map_err(|e| e.to_string())?;
    let raw = read(&path.join("scenario.json"), 1 << 20)?;
    let s = Scenario::parse(&raw)?;
    if line(&s).as_bytes() != raw {
        return Err("scenario differs from canonical encoding".into());
    }
    read(&path.join("choices.jsonl"), 0)?;
    let data = read(&path.join("events.jsonl"), 64 << 20)?;
    let raw = std::str::from_utf8(&data).map_err(|e| e.to_string())?;
    let mut events: Vec<Record> = vec![];
    for (i, line_in) in raw.split_inclusive('\n').enumerate() {
        if i >= s.max_events || line_in.len() > 1 << 20 {
            return Err("record limit".into());
        }
        let r: Record = serde_json::from_str(line_in).map_err(|e| format!("event {i}: {e}"))?;
        if line(&r) != line_in
            || r.index != i
            || events
                .last()
                .is_some_and(|prev| prev.post != r.pre || prev.input.ms > r.input.ms)
        {
            return Err(format!("invalid event chain at {i}"));
        }
        events.push(r)
    }
    if events.is_empty() {
        return Err("empty run".into());
    }
    let t = Trace {
        status: info["status"].as_str().unwrap_or("").into(),
        reason: info["reason"].as_str().unwrap_or("").into(),
        events,
    };
    if line(&manifest(&s, &t, &info["provenance"])).as_bytes() != meta {
        return Err("manifest digest, version or dependency mismatch".into());
    }
    Ok((s, t, info))
}
pub fn verify(s: &Scenario, t: &Trace, m: &dyn Model) -> Result<()> {
    let mut count = 0;
    let (status, reason) = stream(s, m, |b| {
        let a = t.events.get(count).ok_or("extra event during replay")?;
        count += 1;
        if a != &b {
            let expected = serde_json::to_value(a).unwrap();
            let actual = serde_json::to_value(&b).unwrap();
            let key = expected
                .as_object()
                .unwrap()
                .keys()
                .find(|k| expected[*k] != actual[*k])
                .unwrap();
            return Err(format!(
                "divergence event {} field {key}: expected {}, got {}",
                a.index, expected[key], actual[key]
            ));
        }
        Ok(())
    })?;
    if count != t.events.len() || status != t.status || reason != t.reason {
        return Err("divergent event count or verdict".into());
    }
    Ok(())
}
