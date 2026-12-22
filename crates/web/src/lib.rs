//! Fixed numeric ABI for the self-contained Studio lab. Never accepts model code.
use chronos_core::*;
use serde_json::json;
use std::cell::RefCell;
thread_local! {static OUTPUT:RefCell<Vec<u8>>=const{RefCell::new(Vec::new())};}
fn experiment(
    mode: u32,
    start: u32,
    duration: u32,
    amount: u32,
    loss: u32,
    delay: u32,
    duplicate: u32,
) -> Result<serde_json::Value> {
    let mut s = Scenario::parse(if mode & 1 != 0 {
        include_bytes!("../../../examples/queue.json")
    } else {
        include_bytes!("../../../examples/retry.json")
    })?;
    s.faults.clear();
    s.amount = amount as u64;
    let kind = if mode & 1 != 0 { "deliver" } else { "receive" };
    if duration > 0 {
        s.faults.push(Fault::Outage {
            id: "restart".into(),
            start_ms: start as u64,
            end_ms: start as u64 + duration as u64,
        })
    }
    if loss > 0 {
        s.faults.push(Fault::DropAck {
            id: "loss".into(),
            attempt: 1,
        })
    }
    if delay > 0 {
        s.faults.push(Fault::Delay {
            id: "lag".into(),
            kind_of_message: kind.into(),
            attempt: 1,
            extra_ms: delay.into(),
        })
    }
    if duplicate > 0 {
        s.faults.push(Fault::Duplicate {
            id: "duplicate".into(),
            kind_of_message: kind.into(),
            attempt: 1,
            after_ms: duplicate.into(),
        })
    }
    let m = chronos_models::get(&s.model)?;
    let mut report = None;
    if mode & 2 != 0 {
        let r = chronos_search::reduce(&s, m, 200)?;
        report = Some(
            json!({"before":s.faults.len(),"after":r.candidate.faults.len(),"trials":r.history}),
        );
        s = r.candidate;
    }
    let a = run(&s, m)?;
    ACTIVE.with(|v| *v.borrow_mut() = Some(s.clone()));
    BOOKMARKS.with(|b| b.borrow_mut().clear());
    let mut f = s.clone();
    f.policy = Policy::Durable;
    let b = run(&f, m)?;
    let mut data = json!({"scenario":s,"left":a,"right":b});
    if let Some(report) = report {
        data["reduction"] = report
    }
    Ok(data)
}
#[unsafe(no_mangle)]
pub extern "C" fn simulate(
    queue: u32,
    start: u32,
    duration: u32,
    amount: u32,
    loss: u32,
    delay: u32,
    duplicate: u32,
) -> *const u8 {
    let obj = experiment(queue, start, duration, amount, loss, delay, duplicate)
        .unwrap_or_else(|e| json!({"error":e}));
    OUTPUT.with(|o| {
        *o.borrow_mut() = canonical(&obj).into_bytes();
        o.borrow().as_ptr()
    })
}
#[unsafe(no_mangle)]
pub extern "C" fn output_size() -> usize {
    OUTPUT.with(|o| o.borrow().len())
}

// Cache complete snapshots at four-event boundaries. Keep a separate timeline per policy.
thread_local! {
 static ACTIVE:RefCell<Option<Scenario>>=const{RefCell::new(None)};
 static BOOKMARKS:RefCell<std::collections::BTreeMap<(bool,usize),Checkpoint>>=const{RefCell::new(std::collections::BTreeMap::new())};
}
fn restore(durable: bool, after: usize, event: u64, delay: u64) -> Result<serde_json::Value> {
    let mut s = ACTIVE
        .with(|v| v.borrow().clone())
        .ok_or("run a scenario first")?;
    if durable {
        s.policy = Policy::Durable
    }
    let m = chronos_models::get(&s.model)?;
    let key = (durable, after / 4 * 4);
    let cached = BOOKMARKS.with(|b| b.borrow().get(&key).cloned());
    let snapshot = if let Some(c) = cached {
        c
    } else {
        let prior = BOOKMARKS.with(|b| {
            b.borrow()
                .range((durable, 0)..key)
                .next_back()
                .map(|(_, c)| c.clone())
        });
        let c = match prior {
            Some(v) => v,
            None => initial(&s, m)?,
        }
        .seek(m, key.1)?;
        BOOKMARKS.with(|b| b.borrow_mut().insert(key, c.clone()));
        c
    };
    let cp = snapshot.seek(m, after)?;
    let anchor = cp.fingerprint();
    if event == 0 {
        return Ok(json!({"pending":cp.pending(),"checkpoint":anchor,"hosts":cp.state()}));
    }
    let mut child = cp.clone();
    child.delay(event, delay)?;
    let baseline = cp.clone().resume(m)?;
    let changed = child.resume(m)?;
    let original = run(&s, m)?;
    Ok(
        json!({"checkpoint":anchor,"hosts":cp.state(),"pending":cp.pending(),
      "edit":Intervention{after,event,delay_ms:delay},"branch":changed,"baseline":baseline,
      "parent":trace_digest(&original),"scenario":s,"ancestors":original.ancestors(original.events.len()-1)}),
    )
}
#[unsafe(no_mangle)]
pub extern "C" fn rewind(durable: u32, after: u32, event: u32, delay: u32) -> *const u8 {
    let obj = restore(durable != 0, after as usize, event.into(), delay.into())
        .unwrap_or_else(|e| json!({"error":e}));
    OUTPUT.with(|o| {
        *o.borrow_mut() = canonical(&obj).into_bytes();
        o.borrow().as_ptr()
    })
}
