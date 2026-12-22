//! Cooperative native threads. One step runs at a time, with explicit yield boundaries.
use chronos_core::Result;
use std::sync::mpsc::{SyncSender, sync_channel};
pub type Task<'a> = Box<dyn FnMut() -> Result<String> + Send + 'a>;
pub fn schedule(tasks: Vec<Task<'_>>, order: &[usize]) -> Result<Vec<String>> {
    if tasks.is_empty()
        || tasks.len() > 64
        || order.len() > 1000000
        || order.iter().any(|i| *i >= tasks.len())
    {
        return Err("invalid thread schedule".into());
    }
    std::thread::scope(|scope| {
        let (send, done) = sync_channel(0);
        let mut workers: Vec<SyncSender<()>> = vec![];
        for mut task in tasks {
            let (start, permit) = sync_channel(0);
            workers.push(start);
            let notify = send.clone();
            scope.spawn(move || {
                while permit.recv().is_ok() {
                    let value = std::panic::catch_unwind(std::panic::AssertUnwindSafe(&mut task))
                        .unwrap_or_else(|_| Err("thread step panicked".into()));
                    if notify.send(value).is_err() {
                        break;
                    }
                }
            });
        }
        drop(send);
        let mut trace = Vec::new();
        for i in order {
            workers[*i].send(()).map_err(|_| "worker exited")?;
            trace.push(done.recv().map_err(|_| "worker dropped")??);
        }
        Ok(trace)
    })
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering::SeqCst};
    fn increment(order: &[usize]) -> (usize, Vec<String>) {
        let counter = AtomicUsize::new(0);
        let tasks: Vec<Task<'_>> = (0..2)
            .map(|_| {
                let c = &counter;
                let mut register = None;
                Box::new(move || {
                    if let Some(v) = register.take() {
                        c.store(v + 1, SeqCst);
                        Ok(format!("write {}", v + 1))
                    } else {
                        let v = c.load(SeqCst);
                        register = Some(v);
                        Ok(format!("read {v}"))
                    }
                }) as Task<'_>
            })
            .collect();
        let trace = schedule(tasks, order).unwrap();
        (counter.load(SeqCst), trace)
    }
    #[test]
    fn lost_update() {
        let bad = increment(&[0, 1, 0, 1]);
        assert_eq!(bad.0, 1);
        for _ in 0..20 {
            assert_eq!(increment(&[0, 1, 0, 1]), bad)
        }
        assert_eq!(increment(&[0, 0, 1, 1]).0, 2);
    }
    #[test]
    fn failure_closes_workers() {
        assert_eq!(
            schedule(vec![Box::new(|| Err("failed".into()))], &[0]).unwrap_err(),
            "failed"
        );
        assert!(schedule(vec![Box::new(|| Ok("ok".into()))], &[1]).is_err());
    }
}
