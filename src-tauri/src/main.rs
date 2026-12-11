#![cfg_attr(all(not(debug_assertions), windows), windows_subsystem = "windows")]

use std::{
    fs::{self, OpenOptions},
    io::Write,
    path::{Path, PathBuf},
    time::Duration,
};
use tauri::{utils::platform::bundle_type, AppHandle, Manager};
use tauri_plugin_updater::UpdaterExt;

const ENDPOINT: &str =
    "https://github.com/wiwiwi-inc-tm/activity-log-update-test/releases/latest/download/latest.json";
const CONFIRM: &str = "Update and restart";
const VERSION: &str = env!("CARGO_PKG_VERSION");

fn report(dir: &Path, event: &str) {
    let mut log = OpenOptions::new()
        .append(true)
        .create(true)
        .open(dir.join("events.log"))
        .unwrap();
    writeln!(log, "{VERSION} pid={} {event}", std::process::id()).unwrap();
}

async fn attempt(
    app: &AppHandle,
    dir: &Path,
    mode: &str,
) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let endpoint = ENDPOINT.parse()?;
    let target = format!("{:?}", bundle_type().ok_or("missing bundle type")?).to_lowercase();
    let client = reqwest::Client::builder()
        .user_agent("activity-log-update-test")
        .timeout(Duration::from_secs(60))
        .build()?;
    let raw = client.get(ENDPOINT).send().await?.error_for_status()?.json().await?;
    let update = app
        .updater_builder()
        .endpoints(vec![endpoint])?
        .target(target)
        .on_before_exit(|| {})
        .build()?
        .restore_update(raw)?
        .ok_or("no newer version")?;
    report(dir, &format!("offered={} target={}", update.version, update.target));

    if mode == "dialog" {
        use rfd::{AsyncMessageDialog, MessageButtons, MessageDialogResult};
        let window = app.get_webview_window("main").ok_or("missing main window")?;
        let decision = AsyncMessageDialog::new()
            .set_parent(&window)
            .set_title("Update Activity Log")
            .set_description("Your settings, sources and cached activity stay.")
            .set_buttons(MessageButtons::OkCancelCustom(CONFIRM.into(), "Not now".into()))
            .show()
            .await;
        report(dir, &format!("dialog={decision:?}"));
        let approved = decision == MessageDialogResult::Ok
            || decision == MessageDialogResult::Custom(CONFIRM.into());
        if !approved {
            report(dir, "declined");
            return Ok(());
        }
    }

    let mut bytes = client
        .get(update.download_url.clone())
        .send()
        .await?
        .error_for_status()?
        .bytes()
        .await?
        .to_vec();
    if mode == "bad" {
        bytes[0] ^= 1;
    }
    report(dir, &format!("installing {} bytes", bytes.len()));
    tauri::async_runtime::spawn_blocking(move || update.install(bytes)).await??;
    report(dir, "installed; requesting restart");
    app.request_restart();
    Ok(())
}

fn main() {
    env_logger::init();
    let dir = option_env!("S0_STATE_DIR").map_or_else(
        || std::env::temp_dir().join("activity-updater-s0"),
        PathBuf::from,
    );
    fs::create_dir_all(&dir).unwrap();
    let fixture = fs::read_to_string(dir.join("fixture")).unwrap_or_default();
    report(&dir, &format!("started bundle={:?} fixture={fixture:?} exe={:?}",
        bundle_type(), std::env::current_exe().unwrap()));
    tauri::Builder::default()
        .plugin(tauri_plugin_updater::Builder::new().build())
        .setup(move |app| {
            let app = app.handle().clone();
            tauri::async_runtime::spawn(async move {
                loop {
                    std::thread::sleep(Duration::from_millis(150));
                    let Ok(mode) = fs::read_to_string(dir.join("command")) else {
                        continue;
                    };
                    if fs::remove_file(dir.join("command")).is_ok() {
                        if let Err(error) = attempt(&app, &dir, mode.trim()).await {
                            report(&dir, &format!("failed {error:?}"));
                        }
                    }
                }
            });
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("run update fixture");
}
