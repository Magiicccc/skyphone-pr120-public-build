// Test doubles for the pinned pasteboard service and timer. No clipboard I/O.
#![allow(dead_code)]
use std::sync::Mutex;
use std::time::Duration;

static STATE: Mutex<State> = Mutex::new(State::new(""));
struct State {
    scenario: &'static str, attempts: usize, reads: usize, writes: usize, status: i32, restored: bool,
}
impl State {
    const fn new(scenario: &'static str) -> Self {
        Self { scenario, attempts: 0, reads: 0, writes: 0, status: 0, restored: false }
    }
}
struct RsdHandshake;
mod tcp { pub mod handle { pub struct AdapterHandle; } }
mod tokio { pub mod time {
    pub async fn sleep(_: std::time::Duration) {}
    pub async fn timeout<F: std::future::Future>(_: std::time::Duration, f: F) -> Result<F::Output, ()> { Ok(f.await) }
} }
mod quick_launch {
    pub fn finish(_: u64, code: i32) { super::STATE.lock().unwrap().status = code; }
    pub fn skydive_launch_poll(_: u64, _: bool) -> i32 {
        let s = super::STATE.lock().unwrap();
        if s.status == 1 || (s.scenario == "cancel" && s.writes > 0) { -1 } else { s.status }
    }
}
mod idevice { pub mod core_device {
    use super::super::{STATE,tcp,RsdHandshake};
    pub const GENERAL_PASTEBOARD: &str = "test";
    pub trait ReadWrite {}
    impl ReadWrite for () {}
    pub struct PasteboardServiceClient<R>(R);
    pub enum PasteboardPayload { Inline(Vec<u8>), Promised { size: Option<i64> }, Error(String) }
    pub struct Entry { pub payload: PasteboardPayload, pub uti: String }
    pub struct Item { pub index: usize, pub data: Vec<Entry>, pub types: Vec<String> }
    pub struct PasteboardSnapshot { pub change_count: Option<i64>, pub items: Vec<Item> }
    pub enum DataInclusionPolicy { Threshold(i64), AllPromised }
    impl PasteboardSnapshot {
        pub fn text(&self) -> Option<String> {
            if let PasteboardPayload::Inline(b) = &self.items[0].data[0].payload {
                String::from_utf8(b.clone()).ok()
            } else { None }
        }
    }
    impl PasteboardServiceClient<()> {
        pub async fn connect_rsd(_: &mut tcp::handle::AdapterHandle, _: &mut RsdHandshake) -> Result<Self,()> {
            let mut s = STATE.lock().unwrap();
            s.attempts += 1;
            if s.scenario == "flaky" && s.attempts == 1 { return Err(()); }
            Ok(Self(()))
        }
    }
    impl<R: ReadWrite> PasteboardServiceClient<R> {
        pub async fn resolve(&mut self, _: &str, _: i64, _: &str) -> Result<Option<Vec<u8>>,()> {
            Ok(Some(b"old".to_vec()))
        }
        pub async fn get_with_policy(&mut self, _: &str, _: DataInclusionPolicy) -> Result<PasteboardSnapshot,()> {
            let mut s = STATE.lock().unwrap();
            s.reads += 1;
            let stale = s.scenario == "stale" && s.reads == 3;
            let old = s.writes == 0 || stale;
            let count = match s.scenario {
                "changed" if s.reads == 2 => 101,
                "copied" if s.reads > 3 => 102,
                _ if old => 100,
                _ => 101,
            };
            let payload = match s.scenario {
                "promised" if old => PasteboardPayload::Promised { size: Some(3) },
                "unknown" if old => PasteboardPayload::Promised { size: None },
                "huge" if old => PasteboardPayload::Promised { size: Some(4194305) },
                "wrongSize" if old => PasteboardPayload::Promised { size: Some(2) },
                _ if old => PasteboardPayload::Inline(b"old".to_vec()),
                "wrong" => PasteboardPayload::Inline(b"new".to_vec()),
                _ => PasteboardPayload::Inline("天气".as_bytes().to_vec()),
            };
            Ok(PasteboardSnapshot { change_count: Some(count), items: vec![Item { index: 0,
                types: vec!["text".into()], data: vec![Entry { payload, uti: "text".into() }] }] })
        }
        pub async fn set_text(&mut self, text: &str, _: &str) -> Result<(),()> {
            assert_eq!(text, "天气");
            STATE.lock().unwrap().writes += 1;
            Ok(())
        }
        pub async fn restore_items(&mut self, old: &PasteboardSnapshot) -> Result<(),()> {
            assert_eq!(old.text().as_deref(), Some("old"));
            STATE.lock().unwrap().restored = true;
            Ok(())
        }
    }
    // SNIPPET_BOARD
} }
// SNIPPET_STAGE

fn run(scenario: &'static str, status: i32, writes: usize, restored: bool) {
    *STATE.lock().unwrap() = State::new(scenario);
    let mut adapter = tcp::handle::AdapterHandle;
    let mut handshake = RsdHandshake;
    let mut task = std::pin::pin!(stage_text(&mut adapter, &mut handshake, 9, "天气"));
    let mut cx = std::task::Context::from_waker(std::task::Waker::noop());
    assert!(std::future::Future::poll(task.as_mut(), &mut cx).is_ready());
    let s = STATE.lock().unwrap();
    assert_eq!((s.status,s.writes,s.restored), (status,writes,restored), "{scenario}");
}
#[test] fn chinese_stages_once() {
    for name in ["plain","flaky","promised","stale"] { run(name, 1, 1, true); }
}
#[test] fn preserve_unrecoverable_or_changed_clipboard() {
    for name in ["huge","unknown","wrongSize"] { run(name, -6, 0, false); }
    run("changed", -7, 0, false);
}
#[test] fn never_overwrite_another_copy_or_accept_wrong_text() {
    run("copied", 1, 1, false);
    run("wrong", -8, 1, false);
    run("cancel", 0, 1, true);
}
