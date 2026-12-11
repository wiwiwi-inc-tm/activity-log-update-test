use std::{io::Write, path::PathBuf, time::Duration};

use tauri::{Manager, Runtime};

pub fn start<R: Runtime>(app: &tauri::AppHandle<R>) {
    let Some(directory) = std::env::var_os("S6_TEST_DIR").map(PathBuf::from) else {
        return;
    };
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        loop {
            let path = directory.join("control");
            if let Ok(command) = std::fs::read_to_string(&path)
                && std::fs::remove_file(&path).is_ok()
                && let Some(window) = app.get_webview_window("main")
            {
                let script = format!(
                    "({})({})",
                    include_str!("s6_probe.js"),
                    serde_json::to_string(command.trim()).unwrap()
                );
                let _ = window.eval(script);
            }
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
    });
}

#[tauri::command]
pub fn s6_observe(observation: serde_json::Value) {
    let Some(directory) = std::env::var_os("S6_TEST_DIR").map(PathBuf::from) else {
        return;
    };
    let record = serde_json::json!({
        "observation": observation,
        "pid": std::process::id(),
        "timestamp": chrono::Utc::now().to_rfc3339(),
        "binaryVersion": env!("CARGO_PKG_VERSION")
    });
    if let Ok(mut log) = std::fs::OpenOptions::new()
        .append(true)
        .create(true)
        .open(directory.join("observations.jsonl"))
    {
        let _ = writeln!(log, "{record}");
    }
}
