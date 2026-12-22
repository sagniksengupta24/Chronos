//! Exhaustive interleaving of finite, concurrent guarded-command programs.
//! Registers are indexed by name in the JSON specification. A transition is atomic.
use chronos_core::Result;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet, VecDeque};
type Map = BTreeMap<String, i64>;
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields, untagged)]
pub enum Expr {
    Const(i64),
    Read(String),
}
#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Action {
    pub name: String,
    #[serde(default)]
    pub wait: Map,
    #[serde(default)]
    pub when: Map,
    #[serde(default)]
    pub set: BTreeMap<String, Expr>,
    #[serde(default)]
    pub add: Map,
}
#[derive(Deserialize, Serialize, Clone, Debug)]
#[serde(deny_unknown_fields)]
pub struct Plan {
    pub name: String,
    pub initial: Map,
    pub processes: BTreeMap<String, Vec<Action>>,
    pub forbidden: Vec<Map>,
    #[serde(default)]
    pub finish: Map,
}
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
struct State {
    regs: Map,
    pc: Vec<usize>,
}
fn matches(r: &Map, guard: &Map) -> bool {
    guard.iter().all(|(k, v)| r.get(k) == Some(v))
}
impl Action {
    fn writes(&self) -> BTreeSet<String> {
        self.set.keys().chain(self.add.keys()).cloned().collect()
    }
    fn reads(&self) -> BTreeSet<String> {
        let mut keys: BTreeSet<_> = self
            .wait
            .keys()
            .chain(self.when.keys())
            .chain(self.add.keys())
            .cloned()
            .collect();
        for v in self.set.values() {
            if let Expr::Read(k) = v {
                keys.insert(k.clone());
            }
        }
        keys
    }
    fn apply(&self, r: &Map) -> Result<Map> {
        let mut next = r.clone();
        if matches(r, &self.when) {
            for (k, v) in &self.set {
                next.insert(
                    k.clone(),
                    match v {
                        Expr::Const(x) => *x,
                        Expr::Read(x) => r[x],
                    },
                );
            }
            for (k, n) in &self.add {
                next.insert(k.clone(), r[k].checked_add(*n).ok_or("register overflow")?);
            }
        }
        Ok(next)
    }
}
fn validate(p: &Plan, budget: usize) -> Result<BTreeSet<String>> {
    let names = p.processes.keys().collect::<Vec<_>>();
    let procs = p.processes.values().collect::<Vec<_>>();
    if !(1..=32).contains(&names.len())
        || !(1..=128).contains(&p.initial.len())
        || !(1..=100000).contains(&budget)
        || procs.iter().map(|a| a.len()).sum::<usize>() > 256
        || p.forbidden.iter().any(Map::is_empty)
        || p.finish.is_empty() && p.forbidden.is_empty()
    {
        return Err("invalid program size or empty property".into());
    }
    let visible = p
        .forbidden
        .iter()
        .flat_map(|g| g.keys())
        .chain(p.finish.keys())
        .cloned()
        .collect::<BTreeSet<_>>();
    let known = p.initial.keys().cloned().collect::<BTreeSet<_>>();
    if !visible.is_subset(&known) || known.iter().any(|k| k.len() > 64) {
        return Err("invalid property register".into());
    }
    for a in procs.iter().flat_map(|v| v.iter()) {
        if !a.reads().is_subset(&known)
            || !a.writes().is_subset(&known)
            || a.set.keys().any(|k| a.add.contains_key(k))
        {
            return Err(format!("invalid register in {}", a.name));
        }
    }
    Ok(visible)
}
pub fn explore(p: &Plan, budget: usize, por: bool, dfs: bool) -> Result<Value> {
    let names = p.processes.keys().collect::<Vec<_>>();
    let procs = p.processes.values().collect::<Vec<_>>();
    let visible = validate(p, budget)?;
    // An invisible, enabled step may commute to the front only if it cannot conflict
    // with ANY remaining instruction in another process. PCs increase monotonically.
    let independent = |i: usize, a: &Action, s: &State| {
        let w = a.writes();
        let r = a.reads();
        w.is_disjoint(&visible)
            && procs.iter().enumerate().all(|(j, v)| {
                i == j
                    || v[s.pc[j]..].iter().all(|b| {
                        let bw = b.writes();
                        w.is_disjoint(&bw) && w.is_disjoint(&b.reads()) && r.is_disjoint(&bw)
                    })
            })
    };
    let start = State {
        regs: p.initial.clone(),
        pc: vec![0; names.len()],
    };
    let mut queue = VecDeque::from([(start.clone(), 0usize)]);
    let mut visited = BTreeSet::from([start]);
    let mut parent = vec![(0usize, 0usize, 0usize)];
    let (mut edges, mut merged, mut pruned, mut terminal) = (0, 0, 0, 0);
    let mut verdict = "safe";
    let mut why = "finite state space exhausted".to_string();
    let mut witness = vec![];
    'walk: while let Some((s, mut at)) = if dfs {
        queue.pop_back()
    } else {
        queue.pop_front()
    } {
        let mut choices = vec![];
        let mut complete = true;
        for (i, v) in procs.iter().enumerate() {
            if let Some(a) = v.get(s.pc[i]) {
                complete = false;
                if matches(&s.regs, &a.wait) {
                    choices.push((i, a))
                }
            }
        }
        if complete {
            terminal += 1
        }
        let bad = p.forbidden.iter().position(|g| matches(&s.regs, g));
        if bad.is_some() || choices.is_empty() && (!complete || !matches(&s.regs, &p.finish)) {
            verdict = "violation";
            why = if let Some(n) = bad {
                format!("forbidden[{n}]")
            } else if complete {
                "postcondition".into()
            } else {
                "deadlock".into()
            };
            while at != 0 {
                let (prev, i, pc) = parent[at];
                witness.push(json!({"actor":names[i],"pc":pc,"event":procs[i][pc].name}));
                at = prev
            }
            witness.reverse();
            break;
        }
        if por && choices.len() > 1 {
            if let Some(one) = choices
                .iter()
                .find(|(i, a)| independent(*i, a, &s))
                .copied()
            {
                pruned += choices.len() - 1;
                choices = vec![one]
            }
        }
        for (i, a) in choices {
            edges += 1;
            let mut t = State {
                regs: a.apply(&s.regs)?,
                pc: s.pc.clone(),
            };
            t.pc[i] += 1;
            if visited.contains(&t) {
                merged += 1;
                continue;
            }
            if visited.len() >= budget || visited.len() * (p.initial.len() + names.len()) >= 1500000
            {
                verdict = "inconclusive";
                why = "state budget".into();
                break 'walk;
            }
            visited.insert(t.clone());
            parent.push((at, i, s.pc[i]));
            queue.push_back((t, parent.len() - 1));
        }
    }
    Ok(
        json!({"program":p.name,"strategy":if dfs{"dfs"}else{"bfs"},"por":por,"status":verdict,"reason":why,"states":visited.len(),"transitions":edges,"merged":merged,"pruned":pruned,"terminals":terminal,"witness":witness}),
    )
}

// Conservative dynamic backtracking for finite guarded commands. We consider
// every earlier conflict, including races for which another race is closer.
// Register masks use u128 because validate() bounds initial registers to 1..=128.
#[derive(Clone, Copy)]
struct ActionMask {
    reads: u128,
    writes: u128,
    touches_visible: bool,
}
impl ActionMask {
    fn from_action(a: &Action, reg_index: &BTreeMap<String, usize>, visible_mask: u128) -> Self {
        let mut reads = 0u128;
        let mut writes = 0u128;
        for k in a.reads() {
            reads |= 1u128 << reg_index[&k];
        }
        for k in a.writes() {
            writes |= 1u128 << reg_index[&k];
        }
        Self {
            reads,
            writes,
            touches_visible: (writes & visible_mask) != 0,
        }
    }
    #[inline]
    fn conflicts(self, other: Self) -> bool {
        (self.writes & other.writes) != 0
            || (self.writes & other.reads) != 0
            || (other.writes & self.reads) != 0
            || (self.touches_visible && other.touches_visible)
    }
}
struct Frame {
    actor: usize,
    pc: usize,
    enabled: u32,
    backtrack: u32,
    clock: Vec<usize>,
}
struct Traversal<'a> {
    plan: &'a Plan,
    code: Vec<&'a Vec<Action>>,
    masks: Vec<Vec<ActionMask>>,
    stack: Vec<Frame>,
    limit: usize,
    visits: usize,
    leaves: usize,
    pruned: u64,
    why: String,
}
impl Traversal<'_> {
    fn visit(&mut self, s: State) -> Result<bool> {
        if self.visits == self.limit {
            self.why = "budget".into();
            return Ok(true);
        }
        self.visits += 1;
        let mut enabled = 0u32;
        let mut finished = true;
        for (i, program) in self.code.iter().enumerate() {
            let Some(a) = program.get(s.pc[i]) else {
                continue;
            };
            finished = false;
            if matches(&s.regs, &a.wait) {
                enabled |= 1 << i
            }
            let am = self.masks[i][s.pc[i]];
            // Include blocked heads: a prior write may have disabled this thread.
            for f in &mut self.stack {
                if f.actor != i && am.conflicts(self.masks[f.actor][f.pc]) {
                    f.backtrack |= if f.enabled & (1 << i) != 0 {
                        1 << i
                    } else {
                        f.enabled
                    }
                }
            }
        }
        if self.plan.forbidden.iter().any(|g| matches(&s.regs, g)) {
            self.why = "forbidden".into();
            return Ok(true);
        }
        if enabled == 0 {
            self.leaves += 1;
            if !finished {
                self.why = "deadlock".into();
                return Ok(true);
            }
            if !matches(&s.regs, &self.plan.finish) {
                self.why = "postcondition".into();
                return Ok(true);
            }
            return Ok(false);
        }
        let mut backtrack = enabled & enabled.wrapping_neg();
        let mut done = 0u32;
        while backtrack & !done != 0 {
            let i = (backtrack & !done).trailing_zeros() as usize;
            done |= 1 << i;
            let pc = s.pc[i];
            let a = &self.code[i][pc];
            let am = self.masks[i][pc];
            let mut clock = vec![0; self.code.len()];
            for f in &self.stack {
                if i == f.actor || am.conflicts(self.masks[f.actor][f.pc]) {
                    for (x, y) in clock.iter_mut().zip(&f.clock) {
                        *x = (*x).max(*y)
                    }
                }
            }
            clock[i] += 1;
            self.stack.push(Frame {
                actor: i,
                pc,
                enabled,
                backtrack,
                clock,
            });
            let mut t = State {
                regs: a.apply(&s.regs)?,
                pc: s.pc.clone(),
            };
            t.pc[i] += 1;
            if self.visit(t)? {
                return Ok(true);
            }
            backtrack = self.stack.pop().unwrap().backtrack;
        }
        self.pruned += u64::from((enabled & !done).count_ones());
        Ok(false)
    }
}
pub fn dynamic_legacy(p: &Plan, budget: usize) -> Result<Value> {
    let visible = validate(p, budget)?;
    let reg_index: BTreeMap<String, usize> = p
        .initial
        .keys()
        .enumerate()
        .map(|(idx, k)| (k.clone(), idx))
        .collect();
    let visible_mask = visible
        .iter()
        .fold(0u128, |m, k| m | (1u128 << reg_index[k]));
    let code: Vec<&Vec<Action>> = p.processes.values().collect();
    let masks: Vec<Vec<ActionMask>> = code
        .iter()
        .map(|prog| {
            prog.iter()
                .map(|a| ActionMask::from_action(a, &reg_index, visible_mask))
                .collect()
        })
        .collect();
    let mut t = Traversal {
        plan: p,
        code,
        masks,
        stack: vec![],
        limit: budget,
        visits: 0,
        leaves: 0,
        pruned: 0,
        why: String::new(),
    };
    let stopped = t.visit(State {
        regs: p.initial.clone(),
        pc: vec![0; p.processes.len()],
    })?;
    let names: Vec<_> = p.processes.keys().collect();
    let witness:Vec<_>=t.stack.iter().map(|f|json!({"actor":names[f.actor],"event":t.code[f.actor][f.pc].name,"pc":f.pc,"clock":f.clock})).collect();
    let verdict = if !stopped {
        "safe"
    } else if t.why == "budget" {
        "inconclusive"
    } else {
        "violation"
    };
    Ok(
        json!({"program":p.name,"status":verdict,"strategy":"dpor","witness":witness,"clock_order":names,"prefixes":t.visits,"terminals":t.leaves,"reason":t.why,"pruned":t.pruned}),
    )
}

// Stateful dynamic sleep-set POR for finite, acyclic guarded-command programs.
// At each state, all enabled heads are considered. A sleep entry is propagated
// only across independent, commuting heads; a conflicting step wakes it.
// Each completed context (state, sleep set) subsumes later contexts with the
// same state and a superset of its sleep set. We never cache an incomplete
// context. Monotone program counters rule out cycles/active ancestors.
struct Stateful<'a> {
    plan: &'a Plan,
    code: Vec<&'a Vec<Action>>,
    masks: Vec<Vec<ActionMask>>,
    // Antichain of completely searched sleep masks for each concrete state.
    completed: BTreeMap<State, Vec<u32>>,
    stack: Vec<Frame>,
    budget: usize,
    expanded: usize,
    visits: usize,
    merged: usize,
    pruned: u64,
    leaves: usize,
    reason: String,
}
impl Stateful<'_> {
    fn visit(&mut self, s: State, mut sleep: u32) -> Result<bool> {
        self.visits += 1;
        let mut enabled = 0u32;
        let mut finished = true;
        for (i, program) in self.code.iter().enumerate() {
            if let Some(a) = program.get(s.pc[i]) {
                finished = false;
                if matches(&s.regs, &a.wait) {
                    enabled |= 1 << i;
                }
            }
        }
        // A sleeping transition must still be enabled at this exact state.
        sleep &= enabled;
        if self
            .completed
            .get(&s)
            .is_some_and(|masks| masks.iter().any(|old| old & sleep == *old))
        {
            self.merged += 1;
            return Ok(false);
        }
        if self.expanded >= self.budget
            || self.expanded * (self.plan.initial.len() + self.code.len()) >= 1_500_000
        {
            self.reason = "budget".into();
            return Ok(true);
        }
        self.expanded += 1;
        // Check properties before considering sleep-set blocking. A blocked
        // sleep set is never evidence of a real deadlock.
        if self.plan.forbidden.iter().any(|g| matches(&s.regs, g)) {
            self.reason = "forbidden".into();
            return Ok(true);
        }
        if enabled == 0 {
            self.leaves += 1;
            if !finished {
                self.reason = "deadlock".into();
                return Ok(true);
            }
            if !matches(&s.regs, &self.plan.finish) {
                self.reason = "postcondition".into();
                return Ok(true);
            }
        }
        let original = sleep;
        let mut remaining = enabled;
        while remaining != 0 {
            let i = remaining.trailing_zeros() as usize;
            let bit = 1u32 << i;
            remaining &= !bit;
            if sleep & bit != 0 {
                self.pruned += 1;
                continue;
            }
            let pc = s.pc[i];
            let a = &self.code[i][pc];
            let am = self.masks[i][pc];
            let mut next_sleep = 0u32;
            for j in 0..self.code.len() {
                let b = 1u32 << j;
                if j != i && sleep & b != 0 && !am.conflicts(self.masks[j][s.pc[j]]) {
                    next_sleep |= b;
                }
            }
            let mut clock = vec![0; self.code.len()];
            for f in &self.stack {
                if f.actor == i || am.conflicts(self.masks[f.actor][f.pc]) {
                    for (c, previous) in clock.iter_mut().zip(&f.clock) {
                        *c = (*c).max(*previous);
                    }
                }
            }
            clock[i] += 1;
            self.stack.push(Frame {
                actor: i,
                pc,
                enabled,
                backtrack: 0,
                clock,
            });
            let mut t = State {
                regs: a.apply(&s.regs)?,
                pc: s.pc.clone(),
            };
            t.pc[i] += 1;
            if self.visit(t, next_sleep)? {
                return Ok(true);
            }
            self.stack.pop();
            sleep |= bit;
        }
        // Retain only minimal masks. A context with fewer sleeping options
        // proved at least as many suffixes; the registers and PCs are exact.
        let entry = self.completed.entry(s).or_default();
        entry.retain(|old| original & *old != original);
        entry.push(original);
        Ok(false)
    }
}

/// Current stateful partial-order mode. The original stateless dynamic
/// backtracking implementation remains available for historical comparisons.
pub fn dynamic(p: &Plan, budget: usize) -> Result<Value> {
    let visible = validate(p, budget)?;
    let reg_index: BTreeMap<String, usize> = p
        .initial
        .keys()
        .enumerate()
        .map(|(i, k)| (k.clone(), i))
        .collect();
    let visible_mask = visible
        .iter()
        .fold(0u128, |m, k| m | (1u128 << reg_index[k]));
    let code: Vec<&Vec<Action>> = p.processes.values().collect();
    let masks = code
        .iter()
        .map(|prog| {
            prog.iter()
                .map(|a| ActionMask::from_action(a, &reg_index, visible_mask))
                .collect()
        })
        .collect();
    let mut t = Stateful {
        plan: p,
        code,
        masks,
        completed: BTreeMap::new(),
        stack: vec![],
        budget,
        expanded: 0,
        visits: 0,
        merged: 0,
        pruned: 0,
        leaves: 0,
        reason: String::new(),
    };
    let stopped = t.visit(
        State {
            regs: p.initial.clone(),
            pc: vec![0; p.processes.len()],
        },
        0,
    )?;
    let names: Vec<_> = p.processes.keys().collect();
    let witness: Vec<_> = t
        .stack
        .iter()
        .map(|f| {
            json!({"actor":names[f.actor],
        "event":t.code[f.actor][f.pc].name,"pc":f.pc,"clock":f.clock})
        })
        .collect();
    let verdict = if !stopped {
        "safe"
    } else if t.reason == "budget" {
        "inconclusive"
    } else {
        "violation"
    };
    Ok(
        json!({"program":p.name,"strategy":"dpor","algorithm":"stateful-sleep-set-por/1",
        "status":verdict,"witness":witness,"clock_order":names,
        "prefixes":t.visits,"contexts":t.expanded,"completed_states":t.completed.len(),"merged":t.merged,
        "terminals":t.leaves,"reason":t.reason,"pruned":t.pruned,"budget_unit":"expanded_contexts"}),
    )
}

#[cfg(test)]
mod stateful_tests {
    use super::*;
    fn plan(v: Value) -> Plan {
        serde_json::from_value(v).unwrap()
    }
    #[test]
    fn sleep_blocked_is_not_deadlock() {
        let p = plan(json!({"name":"sleep","initial":{"x":0,"y":0},
          "processes":{"a":[{"name":"x","set":{"x":1}}],"b":[{"name":"y","set":{"y":1}}]},
          "forbidden":[{"x":2}]}));
        let r = dynamic(&p, 100).unwrap();
        assert_eq!(r["status"], "safe");
        assert!(r["pruned"].as_u64().unwrap() > 0);
        assert_eq!(dynamic(&p, 1).unwrap()["status"], "inconclusive");
    }
    #[test]
    fn visible_intermediate_violation_cannot_sleep() {
        let p = plan(json!({"name":"visible","initial":{"x":0,"y":0},
          "processes":{"a":[{"name":"x","set":{"x":1}}],"b":[{"name":"y","set":{"y":1}}]},
          "forbidden":[{"x":0,"y":1}]}));
        let r = dynamic(&p, 100).unwrap();
        assert_eq!(r["status"], "violation");
        assert_eq!(r["witness"][0]["actor"], "b");
    }
    #[test]
    fn conflicting_action_wakes_sleeping_guard() {
        let p = plan(json!({"name":"wake","initial":{"x":0,"y":0,"z":0},
          "processes":{"a":[{"name":"a","set":{"x":1}},{"name":"change","set":{"y":1}}],
            "b":[{"name":"read","when":{"y":0},"set":{"z":1}}]},
          "forbidden":[{"z":1,"y":0}]}));
        let r = dynamic(&p, 100).unwrap();
        assert_eq!(r["status"], "violation");
        assert_eq!(r, dynamic(&p, 100).unwrap());
    }
    #[test]
    fn completed_contexts_merge_exact_state() {
        let p = plan(json!({"name":"merge","initial":{"x":0},
            "processes":{"a":[{"name":"a","set":{"x":0}},{"name":"a2","set":{"x":0}}],
                         "b":[{"name":"b","set":{"x":0}},{"name":"b2","set":{"x":0}}]},
            "forbidden":[{"x":1}]}));
        let r = dynamic(&p, 100).unwrap();
        assert_eq!(r["status"], "safe");
        assert!(r["merged"].as_u64().unwrap() > 0);
        assert!(r["contexts"].as_u64().unwrap() <= 9);
    }
    #[test]
    fn max_process_mask_and_initial_violation() {
        let code: BTreeMap<_, _> = (0..32)
            .map(|i| (format!("p{i:02}"), json!([{"name":"set","set":{"x":1}}])))
            .collect();
        let p =
            plan(json!({"name":"max32","initial":{"x":0},"processes":code,"forbidden":[{"x":0}]}));
        let r = dynamic(&p, 1).unwrap();
        assert_eq!(r["status"], "violation");
        assert_eq!(r["witness"], json!([]));
    }
}
