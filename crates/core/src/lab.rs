//! Optional deterministic model primitives. No host filesystem access or wall time.
use crate::{Result, Trace};
use std::{collections::BTreeMap, sync::Arc};

#[derive(Clone, Copy)]
pub struct Clock {
    pub skew_ms: i64,
    pub drift_ppm: i32,
}
impl Clock {
    pub fn read(self, global_ms: u64) -> Result<i64> {
        if self.drift_ppm <= -1_000_000 {
            return Err("clock rate must be positive".into());
        }
        let time = i128::from(global_ms) * (1_000_000 + i128::from(self.drift_ppm)) / 1_000_000
            + i128::from(self.skew_ms);
        time.try_into().map_err(|_| "clock overflow".into())
    }
}
#[derive(Debug, Clone, Copy)]
pub enum Flush {
    Normal,
    Fail,
    Tear(usize),
}
type Files = Arc<BTreeMap<String, Arc<[u8]>>>;
#[derive(Clone, Default)]
pub struct Disk {
    stable: Files,
    dirty: Files,
}
impl Disk {
    pub fn write(&mut self, path: &str, data: &[u8]) -> Result<()> {
        if path.is_empty() || path.len() > 128 || data.len() > 1 << 20 {
            return Err("virtual file limit".into());
        }
        Arc::make_mut(&mut self.dirty).insert(path.to_owned(), data.into());
        Ok(())
    }
    pub fn read(&self, path: &str) -> Option<&[u8]> {
        self.dirty
            .get(path)
            .or_else(|| self.stable.get(path))
            .map(AsRef::as_ref)
    }
    pub fn sync(&mut self, path: &str, fault: Flush) -> Result<()> {
        let bytes = self.dirty.get(path).ok_or("no pending write")?;
        match fault {
            Flush::Fail => Err("storage failure".into()),
            Flush::Normal => {
                Arc::make_mut(&mut self.stable).insert(path.into(), bytes.clone());
                Arc::make_mut(&mut self.dirty).remove(path);
                Ok(())
            }
            Flush::Tear(n) => {
                if n > bytes.len() {
                    return Err("torn prefix longer than write".into());
                }
                let mut torn = bytes[..n].to_vec();
                if let Some(old) = self.stable.get(path) {
                    torn.extend_from_slice(old.get(n..).unwrap_or_default())
                }
                Arc::make_mut(&mut self.stable).insert(path.into(), torn.into());
                Err("partial flush".into())
            }
        }
    }
    pub fn crash(&mut self) {
        self.dirty = Files::default()
    }
    pub fn dirty_paths(&self) -> Vec<String> {
        self.dirty.keys().cloned().collect()
    }
    pub fn stable_paths(&self) -> Vec<String> {
        self.stable.keys().cloned().collect()
    }
    pub fn sync_all(&mut self, fault: Flush) -> Result<()> {
        let paths = self.dirty_paths();
        for p in paths {
            self.sync(&p, fault)?;
        }
        Ok(())
    }
    pub fn is_dirty(&self, path: &str) -> bool {
        self.dirty.contains_key(path)
    }
}

/// Deterministic, single-threaded cooperative task scheduler with explicit step boundaries.
/// It does not intercept OS threads or syscalls.
#[derive(Clone, Debug, Default)]
pub struct CooperativeScheduler {
    ready: std::collections::VecDeque<String>,
    executed: Vec<String>,
    paused: std::collections::BTreeSet<String>,
}
impl CooperativeScheduler {
    pub fn new() -> Self {
        Self::default()
    }
    pub fn enqueue(&mut self, task: &str) {
        self.ready.push_back(task.to_owned());
    }
    pub fn pause(&mut self, task: &str) {
        self.paused.insert(task.to_owned());
    }
    pub fn resume(&mut self, task: &str) {
        self.paused.remove(task);
    }
    pub fn next_step(&mut self) -> Option<String> {
        let n = self.ready.len();
        for _ in 0..n {
            let task = self.ready.pop_front()?;
            if self.paused.contains(&task) {
                self.ready.push_back(task);
            } else {
                self.executed.push(task.clone());
                return Some(task);
            }
        }
        None
    }
    pub fn executed(&self) -> &[String] {
        &self.executed
    }
    pub fn pending(&self) -> usize {
        self.ready.len()
    }
}
pub type Vector = BTreeMap<String, u64>;
pub fn before(a: &Vector, b: &Vector) -> bool {
    a.iter().all(|(k, v)| *v <= b.get(k).copied().unwrap_or(0))
        && b.iter().any(|(k, v)| *v > a.get(k).copied().unwrap_or(0))
}
impl Trace {
    /// Local execution order plus message/timer parent edges for a complete trace.
    pub fn clocks(&self) -> Result<BTreeMap<u64, Vector>> {
        let mut actors: BTreeMap<String, Vector> = BTreeMap::new();
        let mut events: BTreeMap<u64, Vector> = BTreeMap::new();
        for r in &self.events {
            let i = &r.input;
            let clock = actors.entry(i.actor.clone()).or_default();
            if let Some(id) = i.parent {
                for (k, v) in events.get(&id).ok_or("parent missing from prefix")? {
                    let slot = clock.entry(k.clone()).or_default();
                    *slot = (*slot).max(*v)
                }
            }
            *clock.entry(i.actor.clone()).or_default() += 1;
            if events.insert(i.id, clock.clone()).is_some() {
                return Err("duplicate event ID".into());
            }
        }
        Ok(events)
    }
}
