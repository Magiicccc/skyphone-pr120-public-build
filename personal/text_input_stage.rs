// Safe to retry a read-only preflight, never a clipboard write or a key.
async fn stage_text(adapter: &mut tcp::handle::AdapterHandle, handshake: &mut RsdHandshake,
                    id: u64, text: &str) -> Result<(), ()> {
    use idevice::core_device::{DataInclusionPolicy, PasteboardServiceClient, GENERAL_PASTEBOARD};
    use tokio::time::{sleep, timeout};
    let active = || quick_launch::skydive_launch_poll(id, false) == 0;
    let reject = |code| {
        quick_launch::finish(id, code);
        Err(())
    };
    let mut retried = false;
    let (mut board, mut old) = loop {
        if !active() { return Err(()); }
        let ready = timeout(Duration::from_millis(1350), async {
            let mut board = PasteboardServiceClient::connect_rsd(adapter, handshake).await.ok()?;
            let snapshot = board.get_with_policy(GENERAL_PASTEBOARD,
                DataInclusionPolicy::Threshold(4 * 1024 * 1024)).await.ok()?;
            Some((board, snapshot))
        }).await;
        match ready {
            Ok(Some(pair)) => break pair,
            _ if !retried => {
                retried = true;
                sleep(Duration::from_millis(80)).await;
            }
            _ => return reject(-2),
        }
    };
    let Some(revision) = old.change_count else { return reject(-6); };
    if !active() { return Err(()); }
    if !old.can_restore() && !board.complete_snapshot(&mut old).await {
        return reject(-6);
    }
    // The user may copy elsewhere at any time. Fail closed on a changed board.
    let head = board.get_with_policy(GENERAL_PASTEBOARD, DataInclusionPolicy::AllPromised)
        .await.map_err(|_| ())?;
    if head.change_count != Some(revision) { return reject(-7); }
    if !active() { return Err(()); }
    board.set_text(text, GENERAL_PASTEBOARD).await.map_err(|_| ())?;
    // Give the system time to publish the new UTIs. Only re-read a stale
    // snapshot or reconnect for a failed read. Do not write the text twice.
    let mut verified = false;
    for delay in [40, 90, 160] {
        sleep(Duration::from_millis(delay)).await;
        match board.get_with_policy(GENERAL_PASTEBOARD, DataInclusionPolicy::Threshold(8192)).await {
            Ok(current) if current.owns_paste(revision, text) => {
                verified = true;
                break;
            }
            Ok(current) if current.change_count == Some(revision) => continue,
            Ok(_) => return reject(-8),
            Err(_) => {
                let Ok(fresh) = PasteboardServiceClient::connect_rsd(adapter, handshake).await
                    else { return reject(-8); };
                board = fresh;
            }
        }
    }
    if !verified { return reject(-8); }

    // Swift owns the single paste gesture. Even a cancelled request may
    // need its original clipboard back. Keep cleanup serialized with writes.
    if active() {
        quick_launch::finish(id, 1);
        let _ = timeout(Duration::from_secs(2), async {
            while quick_launch::skydive_launch_poll(id, false) == 1 {
                sleep(Duration::from_millis(20)).await;
            }
        }).await;
        sleep(Duration::from_millis(750)).await;
    }
    let latest = board.get_with_policy(GENERAL_PASTEBOARD, DataInclusionPolicy::Threshold(8192))
        .await.map_err(|_| ())?;
    if latest.owns_paste(revision, text) {
        board.restore_items(&old).await.map_err(|_| ())?;
    }
    Ok(())
}
