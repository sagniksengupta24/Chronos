use crate::{Fault, Result, Scenario, canonical, digest};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::sync::Arc;

#[derive(Default, Serialize, Deserialize, Clone, Debug)]
pub struct Host {
    pub down: bool,
    pub epoch: u32,
    pub memory: BTreeMap<String, u64>,
    pub disk: BTreeMap<String, u64>,
    pub last_writer: Option<u64>,
}
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq, Eq)]
pub struct Input {
    pub id: u64,
    pub parent: Option<u64>,
    pub ms: u64,
    pub event: String,
    pub from: String,
    pub actor: String,
    pub attempt: u8,
    pub epoch: Option<u32>,
    pub fault: Option<String>,
}
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq, Eq)]
pub enum Effect {
    Send {
        to: String,
        kind: String,
        delay: u64,
        attempt: u8,
    },
    Timer {
        kind: String,
        delay: u64,
        attempt: u8,
    },
    Write {
        durable: bool,
        key: String,
        value: u64,
    },
}
#[derive(Default)]
pub struct Step {
    pub outcome: String,
    pub effects: Vec<Effect>,
    pub fault: Option<String>,
}
impl Step {
    pub fn new(outcome: &str) -> Self {
        Self {
            outcome: outcome.into(),
            ..Self::default()
        }
    }
    pub fn send(&mut self, to: &str, kind: &str, delay: u64, attempt: u8) {
        self.effects.push(Effect::Send {
            to: to.into(),
            kind: kind.into(),
            delay,
            attempt,
        })
    }
    pub fn timer(&mut self, kind: &str, delay: u64, attempt: u8) {
        self.effects.push(Effect::Timer {
            kind: kind.into(),
            delay,
            attempt,
        })
    }
    pub fn set(&mut self, durable: bool, key: &str, value: u64) {
        self.effects.push(Effect::Write {
            durable,
            key: key.into(),
            value,
        })
    }
}
pub type Hosts = BTreeMap<String, Host>;
pub trait Model {
    fn id(&self) -> &str;
    fn actors(&self) -> Vec<&str>;
    fn start(&self) -> (&str, &str);
    fn step(&self, s: &Scenario, i: &Input, host: &Host) -> Result<Step>;
    fn project(&self, s: &Scenario, hosts: &Hosts) -> BTreeMap<String, u64>;
    fn violation(&self, s: &Scenario, hosts: &Hosts) -> Option<String>;
    fn complete(&self, s: &Scenario, hosts: &Hosts) -> bool;
}
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Record {
    pub index: usize,
    pub input: Input,
    pub outcome: String,
    pub effects: Vec<Effect>,
    pub activated: Vec<String>,
    pub prior_writer: Option<u64>,
    pub pre: String,
    pub post: String,
    pub state: BTreeMap<String, u64>,
    pub failure: Option<String>,
}
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq, Eq)]
pub struct Trace {
    pub status: String,
    pub reason: String,
    pub events: Vec<Record>,
}
impl Trace {
    pub fn exit(&self) -> i32 {
        match self.status.as_str() {
            "pass" => 0,
            "violation" => 1,
            _ => 4,
        }
    }
}
#[derive(Default, Clone)]
struct World {
    activated: Vec<String>,
    now: u64,
    next: u64,
    hosts: Arc<Hosts>,
    q: Arc<BTreeMap<(u64, u64), Input>>,
}
impl World {
    fn hash(&self) -> String {
        digest(
            canonical(&(
                self.now,
                self.next,
                self.hosts.as_ref(),
                self.q.values().collect::<Vec<_>>(),
            ))
            .as_bytes(),
        )
    }
    fn enqueue(&mut self, mut i: Input) -> Result<()> {
        if self.q.len() >= 4096
            || i.ms < self.now
            || !self.hosts.contains_key(&i.actor)
            || i.event.is_empty()
            || i.event.len() > 64
        {
            return Err("invalid destination, event or queue capacity".into());
        }
        self.next = self.next.checked_add(1).ok_or("id overflow")?;
        i.id = self.next;
        Arc::make_mut(&mut self.q).insert((i.ms, i.id), i);
        Ok(())
    }
    fn root(
        &mut self,
        ms: u64,
        actor: &str,
        event: &str,
        attempt: u8,
        fault: Option<String>,
    ) -> Result<()> {
        self.enqueue(Input {
            id: 0,
            ms,
            actor: actor.into(),
            event: event.into(),
            from: "root".into(),
            attempt,
            epoch: None,
            parent: None,
            fault,
        })
    }
    fn apply(&mut self, s: &Scenario, i: &Input, e: &Effect) -> Result<()> {
        let h = Arc::make_mut(&mut self.hosts)
            .get_mut(&i.actor)
            .ok_or("unknown actor")?;
        let (actor, event, delay, attempt, epoch) = match e {
            Effect::Write {
                durable,
                key,
                value,
            } => {
                let map = if *durable { &mut h.disk } else { &mut h.memory };
                if key.len() > 128 || map.len() >= 1024 && !map.contains_key(key) {
                    return Err("store limit".into());
                }
                map.insert(key.clone(), *value);
                h.last_writer = Some(i.id);
                return Ok(());
            }
            Effect::Timer {
                kind,
                delay,
                attempt,
            } => (&i.actor, kind, *delay, *attempt, Some(h.epoch)),
            Effect::Send {
                to,
                kind,
                delay,
                attempt,
            } => (to, kind, *delay, *attempt, None),
        };
        if matches!(event.as_str(), "crash" | "restart") {
            return Err("reserved event".into());
        }
        let mut t = i.ms.checked_add(delay).ok_or("time overflow")?;
        let mut dup = None;
        let mut fault = None;
        if epoch.is_none() {
            for f in &s.faults {
                match f {
                    Fault::Delay {
                        kind_of_message: k,
                        attempt: a,
                        extra_ms,
                        id,
                    } if k == event && *a == attempt => {
                        t = t.checked_add(*extra_ms).ok_or("delay overflow")?;
                        self.activated.push(id.clone());
                        fault = Some(id.clone())
                    }
                    Fault::Duplicate {
                        kind_of_message: k,
                        attempt: a,
                        after_ms,
                        id,
                    } if k == event && *a == attempt => {
                        self.activated.push(id.clone());
                        dup = Some((*after_ms, id.clone()))
                    }
                    _ => (),
                }
            }
        }
        let mut item = Input {
            id: 0,
            ms: t,
            actor: actor.clone(),
            event: event.clone(),
            from: i.actor.clone(),
            attempt,
            epoch,
            parent: Some(i.id),
            fault,
        };
        self.enqueue(item.clone())?;
        if let Some((d, id)) = dup {
            item.ms = t.checked_add(d).ok_or("copy overflow")?;
            item.fault = Some(id);
            self.enqueue(item)?
        }
        Ok(())
    }
    fn dispatch(&mut self, s: &Scenario, m: &dyn Model, i: &mut Input) -> Result<Step> {
        let h = Arc::make_mut(&mut self.hosts)
            .get_mut(&i.actor)
            .ok_or("unknown actor")?;
        if i.event == "crash" {
            if let Some(id) = &i.fault {
                self.activated.push(id.clone())
            }
            h.down = true;
            h.epoch += 1;
            h.memory.clear();
            h.last_writer = Some(i.id);
            return Ok(Step::new(&format!("{} offline", i.actor)));
        }
        if i.event == "restart" {
            h.down = false;
            h.last_writer = Some(i.id);
            return Ok(Step::new(&format!("{} online", i.actor)));
        }
        if let Some(g) = i.epoch {
            if h.down || g != h.epoch {
                return Ok(Step::new("stale reply cancelled"));
            }
        } else {
            for f in &s.faults {
                if let Fault::Partition {
                    from,
                    to,
                    start_ms,
                    end_ms,
                    id,
                } = f
                {
                    if from == &i.from && to == &i.actor && (*start_ms..*end_ms).contains(&i.ms) {
                        self.activated.push(id.clone());
                        i.fault = Some(id.clone());
                        return Ok(Step::new("partition drop"));
                    }
                }
            }
            if h.down {
                return Ok(Step::new("request dropped"));
            }
        }
        m.step(s, i, h)
    }
}
// A checkpoint owns the pending queue and mutable stores. Clones occur only on explicit forks.
#[derive(Clone)]
pub struct Checkpoint {
    w: World,
    pre: String,
    index: usize,
    bytes: usize,
    cfg: Arc<Scenario>,
}
#[derive(Serialize, Deserialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct Intervention {
    pub after: usize,
    pub event: u64,
    pub delay_ms: u64,
}
pub fn initial(s: &Scenario, m: &dyn Model) -> Result<Checkpoint> {
    s.validate()?;
    if m.id() != s.model {
        return Err("model mismatch".into());
    }
    let mut w = World::default();
    for a in m.actors() {
        if Arc::make_mut(&mut w.hosts)
            .insert(a.into(), Host::default())
            .is_some()
        {
            return Err("duplicate actor".into());
        }
    }
    for node in s.routes.iter().flatten() {
        Arc::make_mut(&mut w.hosts).entry(node.clone()).or_default();
    }
    for f in &s.faults {
        match f {
            Fault::Outage {
                start_ms,
                end_ms,
                id,
            } => {
                w.root(*start_ms, "worker", "crash", 0, Some(id.clone()))?;
                w.root(*end_ms, "worker", "restart", 0, Some(id.clone()))?
            }
            Fault::NodeOutage {
                actor,
                start_ms,
                end_ms,
                id,
            } => {
                w.root(*start_ms, actor, "crash", 0, Some(id.clone()))?;
                w.root(*end_ms, actor, "restart", 0, Some(id.clone()))?
            }
            Fault::Partition { from, to, .. }
                if !w.hosts.contains_key(from) || !w.hosts.contains_key(to) =>
            {
                return Err("unknown partition endpoint".into());
            }
            _ => (),
        }
    }
    let (actor, kind) = m.start();
    w.root(0, actor, kind, 1, None)?;
    let pre = w.hash();
    Ok(Checkpoint {
        w,
        index: 0,
        pre,
        bytes: 0,
        cfg: Arc::new(s.clone()),
    })
}
impl Trace {
    pub fn activity(&self, s: &Scenario) -> BTreeMap<String, usize> {
        let mut counts: BTreeMap<_, _> = s.faults.iter().map(|f| (f.id().to_owned(), 0)).collect();
        for id in self.events.iter().flat_map(|e| &e.activated) {
            *counts.entry(id.clone()).or_default() += 1
        }
        counts
    }
    pub fn ancestors(&self, index: usize) -> Vec<u64> {
        let map: BTreeMap<_, _> = self.events.iter().map(|r| (r.input.id, r)).collect();
        let mut pending = vec![];
        let mut seen = std::collections::BTreeSet::new();
        if let Some(e) = self.events.get(index) {
            pending.push(e.input.id)
        }
        while let Some(id) = pending.pop() {
            if seen.insert(id) {
                if let Some(e) = map.get(&id) {
                    pending.extend(e.input.parent);
                    pending.extend(e.prior_writer)
                }
            }
        }
        self.events
            .iter()
            .filter_map(|r| seen.contains(&r.input.id).then_some(r.input.id))
            .collect()
    }
}
impl Checkpoint {
    pub fn pending(&self) -> Vec<&Input> {
        self.w.q.values().collect()
    }
    pub fn fingerprint(&self) -> String {
        self.w.hash()
    }
    pub fn state(&self) -> &Hosts {
        &self.w.hosts
    }
    pub fn time(&self) -> u64 {
        self.w.now
    }
    pub fn index(&self) -> usize {
        self.index
    }
    pub fn bytes(&self) -> usize {
        self.bytes
    }
    pub fn pre_digest(&self) -> &str {
        &self.pre
    }
    /// Compute a compact delta of changed hosts/queue entries from an ancestor checkpoint.
    pub fn diff_summary(&self, other: &Checkpoint) -> serde_json::Value {
        let mut changed_hosts = Vec::new();
        for (name, h) in self.w.hosts.iter() {
            let prev = other.w.hosts.get(name);
            if prev.is_none_or(|p| {
                p.down != h.down || p.epoch != h.epoch || p.memory != h.memory || p.disk != h.disk
            }) {
                changed_hosts.push(name.clone());
            }
        }
        serde_json::json!({
            "from_index": other.index,
            "to_index": self.index,
            "from_ms": other.w.now,
            "to_ms": self.w.now,
            "changed_hosts": changed_hosts,
            "pending_before": other.w.q.len(),
            "pending_after": self.w.q.len(),
            "parent_fingerprint": other.fingerprint(),
            "child_fingerprint": self.fingerprint()
        })
    }
    pub fn delay(&mut self, id: u64, d: u64) -> Result<()> {
        let key = self
            .w
            .q
            .keys()
            .find(|(_, n)| *n == id)
            .copied()
            .ok_or("event not pending")?;
        let old = &self.w.q[&key];
        if old.from == "root" {
            return Err("cannot move a lifecycle root".into());
        }
        let ms = key
            .0
            .checked_add(d)
            .filter(|t| *t <= self.cfg.horizon_ms)
            .ok_or("invalid new deadline")?;
        let mut item = Arc::make_mut(&mut self.w.q).remove(&key).unwrap();
        item.ms = ms;
        Arc::make_mut(&mut self.w.q).insert((ms, id), item);
        if d > 0 {
            self.pre = digest(canonical(&(&self.pre, "delay", id, d)).as_bytes())
        }
        Ok(())
    }
    // Consume the checkpoint on failure so no partially applied transition escapes.
    fn advance(
        mut self,
        m: &dyn Model,
        stop_at: usize,
        bounded: bool,
        mut emit: impl FnMut(Record) -> Result<()>,
    ) -> Result<(Self, String, String)> {
        let s = &self.cfg;
        if m.id() != s.model {
            return Err("wrong model".into());
        }
        let w = &mut self.w;
        let (status, reason) = loop {
            if self.index == stop_at {
                break ("paused", "checkpoint".into());
            }
            let Some((&(ms, _), _)) = w.q.first_key_value() else {
                break if m.complete(s, &w.hosts) {
                    ("pass", "confirmed".into())
                } else {
                    ("inconclusive", "unconfirmed".into())
                };
            };
            if self.index >= s.max_events || ms > s.horizon_ms {
                break (
                    "inconclusive",
                    if ms > s.horizon_ms {
                        "horizon"
                    } else {
                        "event limit"
                    }
                    .into(),
                );
            }
            let (_, mut input) = Arc::make_mut(&mut w.q).pop_first().unwrap();
            w.now = ms;
            let prior_writer = w.hosts[&input.actor].last_writer;
            let step = w.dispatch(s, m, &mut input)?;
            if let Some(id) = step.fault {
                w.activated.push(id.clone());
                input.fault = Some(id)
            }
            if step.effects.len() > 64 {
                return Err("effect limit".into());
            }
            for e in &step.effects {
                w.apply(s, &input, e)?
            }
            let failure = m.violation(s, &w.hosts);
            let mut rec = Record {
                index: self.index,
                input,
                outcome: step.outcome,
                effects: step.effects,
                prior_writer,
                pre: std::mem::take(&mut self.pre),
                post: String::new(),
                state: m.project(s, &w.hosts),
                failure: failure.clone(),
                activated: std::mem::take(&mut w.activated),
            };
            // Commit the transition transcript incrementally. Use fingerprint() for full state identity.
            let encoded = serde_json::to_vec(&rec).map_err(|e| e.to_string())?;
            rec.post = digest(&encoded);
            self.pre = rec.post.clone();
            let bytes = encoded.len() + 65;
            self.bytes += bytes;
            if bytes > 1048576 || bounded && self.bytes > 64 * 1024 * 1024 {
                return Err("evidence capacity exceeded".into());
            }
            self.index += 1;
            emit(rec)?;
            if let Some(reason) = failure {
                break ("violation", reason);
            }
        };
        Ok((self, status.into(), reason))
    }
    pub fn resume(self, m: &dyn Model) -> Result<Trace> {
        let mut events = vec![];
        let (_, status, reason) = self.advance(m, usize::MAX, true, |r| {
            events.push(r);
            Ok(())
        })?;
        Ok(Trace {
            status,
            reason,
            events,
        })
    }
    pub fn seek(self, m: &dyn Model, index: usize) -> Result<Self> {
        if index < self.index {
            return Err("seek must begin at an earlier snapshot".into());
        }
        let (next, status, _) = self.advance(m, index, true, |_| Ok(()))?;
        if status != "paused" {
            return Err("checkpoint beyond termination".into());
        }
        Ok(next)
    }
}
pub fn stream(
    s: &Scenario,
    m: &dyn Model,
    emit: impl FnMut(Record) -> Result<()>,
) -> Result<(String, String)> {
    let (_, status, reason) = initial(s, m)?.advance(m, usize::MAX, false, emit)?;
    Ok((status, reason))
}
pub fn run(s: &Scenario, m: &dyn Model) -> Result<Trace> {
    initial(s, m)?.resume(m)
}
pub fn branch(s: &Scenario, m: &dyn Model, edit: &Intervention) -> Result<serde_json::Value> {
    let checkpoint = initial(s, m)?.seek(m, edit.after)?;
    let mut child = checkpoint.clone();
    child.delay(edit.event, edit.delay_ms)?;
    let original = checkpoint.clone().resume(m)?;
    let changed = child.resume(m)?;
    Ok(
        serde_json::json!({"checkpoint":checkpoint.fingerprint(),"hosts":checkpoint.state(),"pending":checkpoint.pending(),"edit":edit,"baseline":original,"branch":changed}),
    )
}
#[cfg(test)]
mod tests {
    use super::*;
    fn world() -> World {
        let mut w = World::default();
        Arc::make_mut(&mut w.hosts).insert("worker".into(), Host::default());
        w
    }
    #[test]
    fn sorted_queue_control() {
        let mut w = world();
        let mut expected = vec![];
        for n in 1..=1000u64 {
            let t = n * 137 % 31;
            w.root(t, "worker", "tick", 1, None).unwrap();
            expected.push((t, n))
        }
        expected.sort_unstable();
        for key in expected {
            assert_eq!(Arc::make_mut(&mut w.q).pop_first().unwrap().0, key)
        }
    }
    #[test]
    fn past_and_overflow_rejected() {
        let mut w = world();
        w.now = 5;
        assert!(w.root(4, "worker", "bad", 1, None).is_err());
        w.next = u64::MAX;
        assert!(w.root(6, "worker", "bad", 1, None).is_err());
        assert!(w.q.is_empty())
    }
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Image {
    format: String,
    scenario: Scenario,
    hosts: Hosts,
    pending: Vec<Input>,
    time: u64,
    serial: u64,
    index: usize,
    bytes: usize,
    pre: String,
}
impl Checkpoint {
    pub fn encode(&self) -> Result<Vec<u8>> {
        let data = Image {
            format: "checkpoint/1".into(),
            scenario: (*self.cfg).clone(),
            hosts: (*self.w.hosts).clone(),
            pending: self.pending().into_iter().cloned().collect(),
            time: self.w.now,
            serial: self.w.next,
            index: self.index,
            bytes: self.bytes,
            pre: self.pre.clone(),
        };
        serde_json::to_vec(&data).map_err(|e| e.to_string())
    }
    /// Only use an independently trusted digest for fast resume. A hash is not a signature.
    pub fn restore(raw: &[u8], expected: &str, m: &dyn Model) -> Result<Self> {
        if raw.len() > 64 << 20 || digest(raw) != expected {
            return Err("checkpoint digest or size".into());
        }
        let i: Image = serde_json::from_slice(raw).map_err(|e| e.to_string())?;
        let base = initial(&i.scenario, m)?;
        if i.format != "checkpoint/1"
            || i.index > i.scenario.max_events
            || i.bytes > 64 << 20
            || i.time > i.scenario.horizon_ms
            || i.pending.len() > 4096
            || !base.w.hosts.keys().eq(i.hosts.keys())
        {
            return Err("invalid snapshot".into());
        }
        let mut q = BTreeMap::new();
        let mut ids = std::collections::BTreeSet::new();
        for e in i.pending {
            if e.id == 0
                || e.id > i.serial
                || !ids.insert(e.id)
                || e.ms < i.time
                || !i.hosts.contains_key(&e.actor)
            {
                return Err("invalid pending record".into());
            }
            q.insert((e.ms, e.id), e);
        }
        Ok(Self {
            cfg: base.cfg,
            pre: i.pre,
            index: i.index,
            bytes: i.bytes,
            w: World {
                now: i.time,
                next: i.serial,
                hosts: Arc::new(i.hosts),
                q: Arc::new(q),
                activated: vec![],
            },
        })
    }
}
