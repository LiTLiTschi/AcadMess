use crate::docker::{
    clear_optional_warning, complete_initial_setup as save_initial_setup, fetch_logs,
    get_desktop_settings, get_system_status, launch_docker_desktop, open_data_folder,
    open_docker_desktop_settings, open_logs_dir, open_os_security_settings, reclaim_disk_space,
    repair_and_update_images, reset_database, reset_setup_wizard as mark_setup_incomplete,
    restart_stack, set_deep_extraction, set_reranker_enabled, set_slide_rendering,
    set_workers_mode, start_cloudflare_tunnel, stop_stack, stop_tunnels,
    sync_postgres_and_start, DesktopSettings, InitialSetupInput, SystemStatus,
};
use crate::env::app_data_dir;
use crate::errors::{classify_error, log_desktop_error, AppError};
use tauri::{AppHandle, Manager, WebviewUrl};
use tauri_plugin_opener::OpenerExt;

fn wrap_err(context: &str, raw: String) -> AppError {
    if let Ok(dir) = app_data_dir() {
        log_desktop_error(&dir, context, &raw);
    }
    classify_error(&raw)
}

#[tauri::command]
pub fn open_external_url(app: AppHandle, url: String) -> Result<(), AppError> {
    if !url.starts_with("http://") && !url.starts_with("https://") {
        return Err(wrap_err(
            "open_external_url",
            "Only http/https URLs are allowed.".to_string(),
        ));
    }
    app.opener()
        .open_url(&url, None::<&str>)
        .map_err(|e| wrap_err("open_external_url", format!("Failed to open browser: {e}")))
}

#[tauri::command]
pub async fn get_status() -> Result<SystemStatus, AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("get_status", e))?;
        Ok(get_system_status(&dir))
    })
    .await
    .map_err(|e| wrap_err("get_status", format!("Task join error: {e}")))?
}

#[tauri::command]
pub fn start_docker_desktop() -> Result<(), AppError> {
    launch_docker_desktop().map_err(|e| wrap_err("start_docker_desktop", e))
}

#[tauri::command]
pub async fn start_services() -> Result<(), AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("start_services", e))?;
        sync_postgres_and_start(&dir).map_err(|e| wrap_err("start_services", e))
    })
    .await
    .map_err(|e| wrap_err("start_services", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn stop_services() -> Result<(), AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("stop_services", e))?;
        stop_stack(&dir).map_err(|e| wrap_err("stop_services", e))
    })
    .await
    .map_err(|e| wrap_err("stop_services", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn restart_services() -> Result<(), AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("restart_services", e))?;
        restart_stack(&dir).map_err(|e| wrap_err("restart_services", e))
    })
    .await
    .map_err(|e| wrap_err("restart_services", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn reset_database_volume() -> Result<(), AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("reset_database_volume", e))?;
        reset_database(&dir).map_err(|e| wrap_err("reset_database_volume", e))
    })
    .await
    .map_err(|e| wrap_err("reset_database_volume", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn get_service_logs(service: String, tail: Option<u32>) -> Result<String, AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        let dir = app_data_dir().map_err(|e| wrap_err("get_service_logs", e))?;
        fetch_logs(&dir, &service, tail.unwrap_or(200))
            .map_err(|e| wrap_err("get_service_logs", e))
    })
    .await
    .map_err(|e| wrap_err("get_service_logs", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn enable_cloudflare_tunnel() -> Result<String, AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("enable_cloudflare_tunnel", e))?;
        start_cloudflare_tunnel(&dir).map_err(|e| wrap_err("enable_cloudflare_tunnel", e))
    })
    .await
    .map_err(|e| wrap_err("enable_cloudflare_tunnel", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn disable_tunnels() -> Result<(), AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("disable_tunnels", e))?;
        stop_tunnels(&dir).map_err(|e| wrap_err("disable_tunnels", e))
    })
    .await
    .map_err(|e| wrap_err("disable_tunnels", format!("Task join error: {e}")))?
}

#[tauri::command]
pub fn open_web_app(app: AppHandle) -> Result<(), AppError> {
    if let Some(win) = app.get_webview_window("main") {
        let url: tauri::Url = "http://localhost:8000/app"
            .parse()
            .map_err(|e| wrap_err("open_web_app", format!("Invalid URL: {e}")))?;
        let _ = win.navigate(url);
        let _ = win.show();
        let _ = win.set_focus();
    }
    Ok(())
}

#[tauri::command]
pub fn open_launcher_window(app: AppHandle) -> Result<(), AppError> {
    if let Some(win) = app.get_webview_window("main") {
        let url: tauri::Url = if cfg!(windows) {
            "http://tauri.localhost/index.html"
        } else {
            "tauri://localhost/index.html"
        }
        .parse()
        .map_err(|e| wrap_err("open_launcher_window", format!("Invalid URL: {e}")))?;
        let _ = win.navigate(url);
        let _ = win.show();
        let _ = win.set_focus();
    }
    Ok(())
}

#[tauri::command]
pub fn open_control_window(app: AppHandle) -> Result<(), AppError> {
    if let Some(win) = app.get_webview_window("control") {
        let _ = win.show();
        let _ = win.set_focus();
        return Ok(());
    }
    let nav_handle = app.clone();
    let nw_handle = app.clone();
    tauri::WebviewWindowBuilder::new(&app, "control", WebviewUrl::App("control.html".into()))
        .title("AcadMess Controls & Logs")
        .inner_size(760.0, 560.0)
        .min_inner_size(600.0, 440.0)
        .center()
        .on_navigation(move |url| crate::allow_or_open_external(&nav_handle, url))
        .on_new_window(move |url, _features| {
            if crate::allow_or_open_external(&nw_handle, &url) {
                tauri::webview::NewWindowResponse::Allow
            } else {
                tauri::webview::NewWindowResponse::Deny
            }
        })
        .build()
        .map_err(|e| wrap_err("open_control_window", format!("Failed to open control window: {e}")))?;
    Ok(())
}

#[tauri::command]
pub fn open_settings_window(app: AppHandle) -> Result<(), AppError> {
    if let Some(win) = app.get_webview_window("settings") {
        let _ = win.show();
        let _ = win.set_focus();
        return Ok(());
    }
    let nav_handle = app.clone();
    let nw_handle = app.clone();
    tauri::WebviewWindowBuilder::new(&app, "settings", WebviewUrl::App("settings.html".into()))
        .title("AcadMess Settings")
        .inner_size(720.0, 740.0)
        .min_inner_size(580.0, 520.0)
        .center()
        .on_navigation(move |url| crate::allow_or_open_external(&nav_handle, url))
        .on_new_window(move |url, _features| {
            if crate::allow_or_open_external(&nw_handle, &url) {
                tauri::webview::NewWindowResponse::Allow
            } else {
                tauri::webview::NewWindowResponse::Deny
            }
        })
        .build()
        .map_err(|e| wrap_err("open_settings_window", format!("Failed to open settings window: {e}")))?;
    Ok(())
}

#[tauri::command]
pub async fn get_settings() -> Result<DesktopSettings, AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("get_settings", e))?;
        Ok(get_desktop_settings(&dir))
    })
    .await
    .map_err(|e| wrap_err("get_settings", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn toggle_deep_extraction(enabled: bool) -> Result<DesktopSettings, AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        let dir = app_data_dir().map_err(|e| wrap_err("toggle_deep_extraction", e))?;
        set_deep_extraction(&dir, enabled).map_err(|e| wrap_err("toggle_deep_extraction", e))
    })
    .await
    .map_err(|e| wrap_err("toggle_deep_extraction", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn toggle_slide_rendering(enabled: bool) -> Result<DesktopSettings, AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        let dir = app_data_dir().map_err(|e| wrap_err("toggle_slide_rendering", e))?;
        set_slide_rendering(&dir, enabled).map_err(|e| wrap_err("toggle_slide_rendering", e))
    })
    .await
    .map_err(|e| wrap_err("toggle_slide_rendering", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn toggle_reranker(enabled: bool) -> Result<DesktopSettings, AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        let dir = app_data_dir().map_err(|e| wrap_err("toggle_reranker", e))?;
        set_reranker_enabled(&dir, enabled).map_err(|e| wrap_err("toggle_reranker", e))
    })
    .await
    .map_err(|e| wrap_err("toggle_reranker", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn update_workers_mode(mode: String) -> Result<DesktopSettings, AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        let dir = app_data_dir().map_err(|e| wrap_err("update_workers_mode", e))?;
        set_workers_mode(&dir, &mode).map_err(|e| wrap_err("update_workers_mode", e))
    })
    .await
    .map_err(|e| wrap_err("update_workers_mode", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn complete_initial_setup(config: InitialSetupInput) -> Result<(), AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        let dir = app_data_dir().map_err(|e| wrap_err("complete_initial_setup", e))?;
        save_initial_setup(&dir, config).map_err(|e| wrap_err("complete_initial_setup", e))
    })
    .await
    .map_err(|e| wrap_err("complete_initial_setup", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn reset_setup_wizard() -> Result<(), AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("reset_setup_wizard", e))?;
        mark_setup_incomplete(&dir).map_err(|e| wrap_err("reset_setup_wizard", e))
    })
    .await
    .map_err(|e| wrap_err("reset_setup_wizard", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn dismiss_optional_warning() -> Result<(), AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("dismiss_optional_warning", e))?;
        clear_optional_warning(&dir).map_err(|e| wrap_err("dismiss_optional_warning", e))
    })
    .await
    .map_err(|e| wrap_err("dismiss_optional_warning", format!("Task join error: {e}")))?
}

#[tauri::command]
pub fn open_app_data_folder() -> Result<(), AppError> {
    let dir = app_data_dir().map_err(|e| wrap_err("open_app_data_folder", e))?;
    open_data_folder(&dir).map_err(|e| wrap_err("open_app_data_folder", e))
}

#[tauri::command]
pub async fn reclaim_space() -> Result<String, AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("reclaim_space", e))?;
        reclaim_disk_space(&dir).map_err(|e| wrap_err("reclaim_space", e))
    })
    .await
    .map_err(|e| wrap_err("reclaim_space", format!("Task join error: {e}")))?
}

#[tauri::command]
pub async fn repair_images() -> Result<String, AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        let dir = app_data_dir().map_err(|e| wrap_err("repair_images", e))?;
        repair_and_update_images(&dir).map_err(|e| wrap_err("repair_images", e))
    })
    .await
    .map_err(|e| wrap_err("repair_images", format!("Task join error: {e}")))?
}

#[tauri::command]
pub fn open_logs_folder() -> Result<(), AppError> {
    let dir = app_data_dir().map_err(|e| wrap_err("open_logs_folder", e))?;
    open_logs_dir(&dir).map_err(|e| wrap_err("open_logs_folder", e))
}

#[tauri::command]
pub fn open_security_settings() -> Result<(), AppError> {
    open_os_security_settings().map_err(|e| wrap_err("open_security_settings", e))
}

#[tauri::command]
pub fn is_engine_running() -> bool {
    use std::net::{SocketAddr, TcpStream};
    use std::time::Duration;
    let addr: SocketAddr = "127.0.0.1:8000".parse().unwrap();
    TcpStream::connect_timeout(&addr, Duration::from_millis(120)).is_ok()
}

#[tauri::command]
pub fn open_docker_settings() -> Result<(), AppError> {
    open_docker_desktop_settings().map_err(|e| wrap_err("open_docker_settings", e))
}
