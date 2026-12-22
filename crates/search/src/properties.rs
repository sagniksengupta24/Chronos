//! Bounded register linearizability and finite-trace monitors.
use chronos_core::{Result, Trace};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeSet;

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Op {
    Read,
    Write,
    Cas,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Call {
    start: u64,
    /// Optional return timestamp. `None` marks an incomplete (in-flight) operation.
    #[serde(default)]
    end: Option<u64>,
    op: Op,
    value: i64,
    /// Expected prior value for `cas` operations.
    #[serde(default)]
    expected: Option<i64>,
    /// Observed success flag for `cas` operations.
    #[serde(default)]
    ok: Option<bool>,
    /// Optional logical client identifier.
    #[serde(default)]
    client: Option<String>,
    /// Optional register key for multi-key histories.
    #[serde(default)]
    key: Option<String>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct History {
    initial: i64,
    calls: Vec<Call>,
    /// When true, equal `end == start` enforces strict precedence; default false allows overlap.
    #[serde(default)]
    strict_ties: bool,
}
struct Checker<'a> {
    calls: &'a [Call],
    pre: Vec<u64>,
    required_mask: u64,
    seen: BTreeSet<(u64, Vec<i64>)>,
    order: Vec<usize>,
    limit: usize,
    key_indices: Vec<usize>,
}
impl Checker<'_> {
    fn linearize(&mut self, mask: u64, values: &mut [i64]) -> Option<bool> {
        if (mask & self.required_mask) == self.required_mask {
            return Some(true);
        }
        if self.seen.contains(&(mask, values.to_vec())) {
            return Some(false);
        }
        if self.seen.len() >= self.limit {
            return None;
        }
        self.seen.insert((mask, values.to_vec()));
        for (i, c) in self.calls.iter().enumerate() {
            if mask & (1 << i) != 0 || self.pre[i] & !mask != 0 {
                continue;
            }
            let ki = self.key_indices[i];
            let cur = values[ki];
            let next = match c.op {
                Op::Read if cur != c.value => continue,
                Op::Read => cur,
                Op::Write => c.value,
                Op::Cas => {
                    let exp = c.expected?;
                    let succeeded = c.ok?;
                    if succeeded {
                        if cur != exp {
                            continue;
                        }
                        c.value
                    } else {
                        if cur == exp {
                            continue;
                        }
                        cur
                    }
                }
            };
            values[ki] = next;
            self.order.push(i);
            let res = self.linearize(mask | (1 << i), values);
            self.order.pop();
            values[ki] = cur;
            if res? {
                return Some(true);
            }
        }
        Some(false)
    }
}
pub fn history(h: &History, budget: usize) -> Result<Value> {
    if !(1..=63).contains(&h.calls.len())
        || !(1..=1_000_000).contains(&budget)
        || h.calls.iter().any(|a| a.end.is_some_and(|e| a.start > e))
    {
        return Err("invalid history or limit".into());
    }
    for c in &h.calls {
        if c.client
            .as_deref()
            .is_some_and(|s| s.is_empty() || s.len() > 64)
        {
            return Err("invalid client identifier".into());
        }
        if c.key
            .as_deref()
            .is_some_and(|s| s.is_empty() || s.len() > 64)
        {
            return Err("invalid key identifier".into());
        }
        if matches!(c.op, Op::Cas) && (c.expected.is_none() || c.ok.is_none()) {
            return Err("cas operation requires expected and ok fields".into());
        }
    }
    let mut keys: Vec<String> = Vec::new();
    let mut key_indices = Vec::with_capacity(h.calls.len());
    for c in &h.calls {
        let k = c.key.as_deref().unwrap_or("default");
        let idx = match keys.iter().position(|x| x == k) {
            Some(pos) => pos,
            None => {
                keys.push(k.to_owned());
                keys.len() - 1
            }
        };
        key_indices.push(idx);
    }
    let pre = h
        .calls
        .iter()
        .map(|c| {
            h.calls
                .iter()
                .enumerate()
                .filter(|(_, p)| {
                    p.end.is_some_and(|pe| {
                        if h.strict_ties {
                            pe <= c.start
                        } else {
                            pe < c.start
                        }
                    })
                })
                .fold(0u64, |m, (i, _)| m | 1 << i)
        })
        .collect();
    let required_mask = h
        .calls
        .iter()
        .enumerate()
        .filter(|(_, c)| c.end.is_some())
        .fold(0u64, |m, (i, _)| m | 1 << i);
    let mut checker = Checker {
        calls: &h.calls,
        pre,
        required_mask,
        seen: BTreeSet::new(),
        order: Vec::new(),
        limit: budget,
        key_indices,
    };
    let mut init_values = vec![h.initial; keys.len()];
    let status = match checker.linearize(0, &mut init_values) {
        None => "inconclusive",
        Some(true) => "linearizable",
        Some(false) => "violation",
    };
    Ok(
        json!({"status":status,"order":if status=="linearizable"{Some(checker.order)}else{None},"states":checker.seen.len()}),
    )
}
#[derive(Deserialize)]
#[serde(tag = "rule", rename_all = "snake_case", deny_unknown_fields)]
pub enum Rule {
    AlwaysAtMost {
        field: String,
        limit: u64,
    },
    Eventually {
        field: String,
        value: u64,
    },
    Response {
        trigger: String,
        reply: String,
        within_ms: u64,
    },
    CorrelatedResponse {
        trigger: String,
        reply: String,
        within_ms: u64,
    },
}
pub fn monitor(t: &Trace, rule: Rule) -> Result<Value> {
    let mut status = "satisfied";
    let mut at = None;
    let end = t.events.last().ok_or("empty trace")?.input.ms;
    match rule {
        Rule::AlwaysAtMost { field, limit } => {
            for e in &t.events {
                if *e.state.get(&field).ok_or("unknown state key")? > limit {
                    status = "violation";
                    at = Some(e.input.id);
                    break;
                }
            }
            if at.is_none() && t.status != "pass" {
                status = "inconclusive"
            }
        }
        Rule::Eventually { field, value } => {
            for e in &t.events {
                if *e.state.get(&field).ok_or("unknown state key")? == value {
                    at = Some(e.input.id);
                    break;
                }
            }
            if at.is_none() {
                status = if t.status == "pass" {
                    "violation"
                } else {
                    "inconclusive"
                }
            }
        }
        Rule::Response {
            trigger,
            reply,
            within_ms,
        } => {
            // Match the next strictly later event in execution order. A reply can cover several triggers.
            let mut next = None;
            let mut fired = false;
            for e in t.events.iter().rev() {
                if e.input.event == trigger {
                    fired = true;
                    let deadline = e
                        .input
                        .ms
                        .checked_add(within_ms)
                        .ok_or("deadline overflow")?;
                    if next.is_none_or(|v| v > deadline) {
                        if end > deadline || t.status == "pass" {
                            status = "violation";
                            at = Some(e.input.id)
                        } else if status != "violation" {
                            status = "inconclusive";
                            at = Some(e.input.id)
                        }
                    }
                }
                if e.input.event == reply {
                    next = Some(e.input.ms)
                }
            }
            if !fired || status == "satisfied" && t.status != "pass" {
                status = "inconclusive"
            }
        }
        Rule::CorrelatedResponse {
            trigger,
            reply,
            within_ms,
        } => {
            // Correlate triggers and replies strictly by attempt key.
            // Late, duplicate, and unrelated replies are flagged explicitly.
            let mut next_by_key: std::collections::BTreeMap<u8, u64> =
                std::collections::BTreeMap::new();
            let mut fired = false;
            for e in t.events.iter().rev() {
                let key = e.input.attempt;
                if e.input.event == trigger {
                    fired = true;
                    let deadline = e
                        .input
                        .ms
                        .checked_add(within_ms)
                        .ok_or("deadline overflow")?;
                    if next_by_key.get(&key).is_none_or(|&v| v > deadline) {
                        if end > deadline || t.status == "pass" {
                            status = "violation";
                            at = Some(e.input.id);
                        } else if status != "violation" {
                            status = "inconclusive";
                            at = Some(e.input.id);
                        }
                    }
                }
                if e.input.event == reply {
                    next_by_key.insert(key, e.input.ms);
                }
            }
            if !fired || status == "satisfied" && t.status != "pass" {
                status = "inconclusive";
            }
        }
    }
    Ok(json!({"status":status,"event":at}))
}
