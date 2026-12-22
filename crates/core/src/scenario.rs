use crate::Result;
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Serialize, Deserialize, Clone, Copy, Debug, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Policy {
    Volatile,
    Durable,
}

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq, Eq)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Fault {
    Outage {
        id: String,
        start_ms: u64,
        end_ms: u64,
    },
    NodeOutage {
        id: String,
        actor: String,
        start_ms: u64,
        end_ms: u64,
    },
    DropAck {
        id: String,
        attempt: u8,
    },
    Partition {
        id: String,
        from: String,
        to: String,
        start_ms: u64,
        end_ms: u64,
    },
    Delay {
        id: String,
        kind_of_message: String,
        attempt: u8,
        extra_ms: u64,
    },
    Duplicate {
        id: String,
        kind_of_message: String,
        attempt: u8,
        after_ms: u64,
    },
}
impl Fault {
    pub fn id(&self) -> &str {
        match self {
            Self::Outage { id, .. }
            | Self::NodeOutage { id, .. }
            | Self::DropAck { id, .. }
            | Self::Partition { id, .. }
            | Self::Delay { id, .. }
            | Self::Duplicate { id, .. } => id,
        }
    }
}
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Scenario {
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub routes: Vec<Vec<String>>,
    pub schema: String,
    pub model: String,
    pub policy: Policy,
    pub request_id: String,
    pub amount: u64,
    pub max_events: usize,
    pub horizon_ms: u64,
    pub faults: Vec<Fault>,
}
fn name(s: &str) -> bool {
    (1..=64).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
}
impl Scenario {
    pub fn parse(raw: &[u8]) -> Result<Self> {
        if raw.len() > 1048576 {
            return Err("oversize scenario".into());
        }
        let s: Self = serde_json::from_slice(raw).map_err(|e| e.to_string())?;
        s.validate()?;
        Ok(s)
    }
    pub fn validate(&self) -> Result<()> {
        if self.schema != "chronos.scenario/1"
            || self.model.is_empty()
            || self.model.len() > 64
            || !name(&self.request_id)
            || !(1..=1_000_000_000).contains(&self.amount)
            || !(1..=1_000_000).contains(&self.max_events)
            || !(1..=86_400_000).contains(&self.horizon_ms)
            || self.faults.len() > 256
        {
            return Err("invalid scenario header, identifier or limit".into());
        }
        if self.model == "routes/1" {
            if !(1..=63).contains(&self.routes.len())
                || self.routes.iter().any(|r| {
                    !(1..=32).contains(&r.len())
                        || r.iter()
                            .any(|n| !name(n) || matches!(n.as_str(), "root" | "dispatch"))
                })
            {
                return Err("invalid route".into());
            }
        } else if !self.routes.is_empty() {
            return Err("unexpected routes".into());
        }
        let mut ids = BTreeSet::new();
        let mut intervals = Vec::new();
        let mut selectors = BTreeSet::new();
        for f in &self.faults {
            if !name(f.id()) || !ids.insert(f.id()) {
                return Err("invalid or repeated fault id".into());
            }
            if let Fault::Delay {
                kind_of_message: k, ..
            }
            | Fault::Duplicate {
                kind_of_message: k, ..
            } = f
            {
                let known = match self.model.as_str() {
                    "checkout/1" | "checkout/2" => matches!(k.as_str(), "receive" | "ack"),
                    "routes/1" => k
                        .strip_prefix("hop")
                        .and_then(|x| x.parse::<usize>().ok())
                        .is_some_and(|n| {
                            self.routes.iter().any(|r| n < r.len()) && k == &format!("hop{n}")
                        }),
                    "queue/1" => matches!(k.as_str(), "enqueue" | "deliver" | "ack"),
                    _ => true,
                };
                if !known {
                    return Err(format!("unknown message selector {k} for {}", self.model));
                }
            }
            let attempts = if self.model == "routes/1" {
                self.routes.len() as u8
            } else if self.model == "checkout/2" {
                4
            } else {
                3
            };
            let valid = match f {
                Fault::Outage {
                    start_ms: a,
                    end_ms: b,
                    ..
                }
                | Fault::NodeOutage {
                    start_ms: a,
                    end_ms: b,
                    ..
                }
                | Fault::Partition {
                    start_ms: a,
                    end_ms: b,
                    ..
                } => {
                    let key = if let Fault::Partition { from, to, .. } = f {
                        if !name(from) || !name(to) || from == to {
                            return Err("invalid endpoints".into());
                        }
                        format!("{from}>{to}")
                    } else if let Fault::NodeOutage { actor, .. } = f {
                        if !name(actor) {
                            return Err("invalid actor".into());
                        }
                        actor.clone()
                    } else {
                        "worker".to_owned()
                    };
                    let separate = intervals
                        .iter()
                        .all(|(k, l, r)| k != &key || a > r || b < l);
                    intervals.push((key, *a, *b));
                    separate && a < b && *b <= self.horizon_ms
                }
                Fault::DropAck { attempt, .. } => {
                    self.model != "routes/1"
                        && (1..=attempts).contains(attempt)
                        && selectors.insert((0, "ack", *attempt))
                }
                Fault::Delay {
                    kind_of_message: k,
                    attempt,
                    extra_ms: d,
                    ..
                }
                | Fault::Duplicate {
                    kind_of_message: k,
                    attempt,
                    after_ms: d,
                    ..
                } => {
                    (1..=attempts).contains(attempt)
                        && name(k)
                        && *d <= self.horizon_ms
                        && selectors.insert((
                            if matches!(f, Fault::Delay { .. }) {
                                1
                            } else {
                                2
                            },
                            k.as_str(),
                            *attempt,
                        ))
                }
            };
            if self.model == "routes/1" {
                if let Fault::Delay {
                    attempt,
                    kind_of_message,
                    ..
                }
                | Fault::Duplicate {
                    attempt,
                    kind_of_message,
                    ..
                } = f
                {
                    if !valid
                        || kind_of_message[3..].parse::<usize>().unwrap()
                            >= self.routes[*attempt as usize - 1].len()
                    {
                        return Err("hop absent for request".into());
                    }
                }
            }
            if !valid {
                return Err(format!("invalid interval or selector for {}", f.id()));
            }
        }
        Ok(())
    }
}
