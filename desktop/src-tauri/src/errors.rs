use serde::Serialize;
use std::fs::OpenOptions;
use std::io::Write;
use std::path::Path;

#[derive(Debug, Clone, Serialize)]
pub struct AppError {
    pub code: String,
    pub title: String,
    pub message: String,
    pub hint: String,
    pub action: Option<String>,
    pub details: Option<String>,
}

impl AppError {
    pub fn new(
        code: impl Into<String>,
        title: impl Into<String>,
        message: impl Into<String>,
        hint: impl Into<String>,
        action: Option<&str>,
        details: Option<String>,
    ) -> Self {
        Self {
            code: code.into(),
            title: title.into(),
            message: message.into(),
            hint: hint.into(),
            action: action.map(|s| s.to_string()),
            details: details.and_then(|d| {
                let t = d.trim().to_string();
                if t.is_empty() {
                    None
                } else {
                    Some(t)
                }
            }),
        }
    }
}

pub fn log_desktop_error(data_dir: &Path, context: &str, raw: &str) {
    let logs_dir = data_dir.join("logs");
    let _ = std::fs::create_dir_all(&logs_dir);
    let log_path = logs_dir.join("desktop.log");
    let ts = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(log_path) {
        let _ = writeln!(file, "[{ts}] {context}: {raw}");
    }
}

pub fn classify_error(raw: &str) -> AppError {
    let lower = raw.to_lowercase();
    let details = Some(raw.trim().to_string());

    if lower.contains("docker desktop is not installed")
        || lower.contains("docker cli not found")
        || (lower.contains("docker") && lower.contains("not installed"))
    {
        return AppError::new(
            "DOCKER_NOT_INSTALLED",
            "Docker Desktop isn't installed",
            "AcadMess needs Docker Desktop to run privately on your computer.",
            "Install Docker Desktop, open it once, then click Retry.",
            Some("download_docker"),
            details,
        );
    }

    if lower.contains("docker desktop is not running")
        || lower.contains("cannot connect to the docker daemon")
        || lower.contains("pipe/docker_engine")
        || lower.contains("docker.sock")
        || lower.contains("is the docker daemon running")
    {
        return AppError::new(
            "DOCKER_NOT_RUNNING",
            "Docker Desktop isn't running",
            "AcadMess couldn't connect to Docker Desktop on your computer.",
            "Open Docker Desktop, wait until it says Engine running, then try again.",
            Some("start_docker"),
            details,
        );
    }

    if lower.contains("no space left on device")
        || lower.contains("read-only file system")
        || lower.contains("input/output error")
        || lower.contains("disk full")
    {
        return AppError::new(
            "DISK_FULL",
            "Not enough disk space",
            "Your computer or Docker Desktop ran out of free storage space.",
            "Free up a few GB of disk space, restart Docker Desktop, and try again.",
            Some("open_docker"),
            details,
        );
    }

    if lower.contains("docker-credential") || lower.contains("error getting credentials") {
        return AppError::new(
            "DOCKER_CREDENTIALS",
            "Couldn't run Docker's sign-in helper",
            "Docker Desktop couldn't verify its credential helper while downloading public images.",
            "Click Retry to download anonymously, or open Docker Desktop once to refresh it.",
            Some("retry"),
            details,
        );
    }

    if lower.contains("no such host")
        || lower.contains("tls handshake timeout")
        || lower.contains("i/o timeout")
        || lower.contains("connection reset")
        || lower.contains("network is unreachable")
        || lower.contains("could not resolve")
        || lower.contains("temporary failure in name resolution")
    {
        return AppError::new(
            "NETWORK_ERROR",
            "Couldn't reach the internet",
            "AcadMess couldn't download required files from Docker Hub.",
            "Check your internet connection (or VPN/firewall) and click Retry.",
            Some("retry"),
            details,
        );
    }

    if lower.contains("port is already allocated")
        || lower.contains("address already in use")
        || lower.contains("port 8000")
    {
        return AppError::new(
            "PORT_BUSY",
            "Another app is using port 8000",
            "AcadMess needs local port 8000 to run on your computer.",
            "Close any other app or older AcadMess container using port 8000, then click Retry.",
            Some("retry"),
            details,
        );
    }

    if lower.contains("can't locate revision")
        || lower.contains("password authentication failed")
        || lower.contains("synchronize postgresql credentials")
    {
        return AppError::new(
            "DB_SCHEMA_MISMATCH",
            "Your local database needs a reset",
            "The saved database doesn't match this version of AcadMess.",
            "Reset the local database to start fresh (this clears previously uploaded items).",
            Some("reset_db"),
            details,
        );
    }

    if lower.contains("did not become healthy in time") || lower.contains("timed out") {
        return AppError::new(
            "STARTUP_TIMEOUT",
            "AcadMess took too long to start",
            "One of the local services didn't respond in time.",
            "Check the logs for details or click Retry (first startup can take a couple of minutes).",
            Some("open_logs"),
            details,
        );
    }

    if lower.contains("permission denied")
        || lower.contains("access is denied")
        || lower.contains("sharing violation")
        || lower.contains("operation not permitted")
    {
        return AppError::new(
            "PERMISSION_DENIED",
            "Couldn't access AcadMess's folder",
            "Your operating system blocked AcadMess from reading or writing local files.",
            "Check your security permissions or open Logs for more details.",
            Some("open_security"),
            details,
        );
    }

    if lower.contains("acadmess-deep") {
        if lower.contains("not found") || lower.contains("manifest unknown") {
            return AppError::new(
                "DEEP_IMAGE_NOT_PUBLISHED",
                "Deep Extraction isn't available yet",
                "The optional Deep Extraction image hasn't been published to Docker Hub yet.",
                "Keep using Lightweight mode for now and check back after the next release.",
                Some("retry"),
                details,
            );
        }
        return AppError::new(
            "DEEP_IMAGE_DOWNLOAD_FAILED",
            "Couldn't download Deep Extraction",
            "AcadMess couldn't download the optional Deep Extraction feature.",
            "Check your internet connection and disk space, then try again. Basic mode still works.",
            Some("retry"),
            details,
        );
    }

    if lower.contains("cloudflare") && lower.contains("not detected") {
        return AppError::new(
            "TUNNEL_TIMEOUT",
            "Tunnel is still starting up",
            "Cloudflare Quick Tunnel started, but the public URL hasn't appeared yet.",
            "Wait a few seconds and refresh Controls & Logs.",
            Some("open_logs"),
            details,
        );
    }

    AppError::new(
        "UNEXPECTED_ERROR",
        "Something went wrong",
        "AcadMess ran into an unexpected problem while completing that action.",
        "Click Retry or open Logs to see what happened.",
        Some("open_logs"),
        details,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn classifies_docker_not_installed() {
        let err = classify_error("Docker CLI not found.");
        assert_eq!(err.code, "DOCKER_NOT_INSTALLED");
        assert_eq!(err.action.as_deref(), Some("download_docker"));
    }

    #[test]
    fn classifies_docker_not_running() {
        let err = classify_error("Cannot connect to the Docker daemon at unix:///var/run/docker.sock");
        assert_eq!(err.code, "DOCKER_NOT_RUNNING");
        assert_eq!(err.action.as_deref(), Some("start_docker"));
    }

    #[test]
    fn classifies_credential_helper() {
        let err = classify_error(
            r#"error getting credentials - err: exec: "docker-credential-desktop": executable file not found"#,
        );
        assert_eq!(err.code, "DOCKER_CREDENTIALS");
        assert_eq!(err.action.as_deref(), Some("retry"));
    }

    #[test]
    fn classifies_disk_full() {
        let err = classify_error("write /var/lib/docker/metadata_v2.db: read-only file system");
        assert_eq!(err.code, "DISK_FULL");
        assert_eq!(err.action.as_deref(), Some("open_docker"));
    }

    #[test]
    fn classifies_network_error() {
        let err = classify_error("dial tcp: lookup registry-1.docker.io: no such host");
        assert_eq!(err.code, "NETWORK_ERROR");
    }

    #[test]
    fn classifies_port_busy() {
        let err = classify_error("Bind for 127.0.0.1:8000 failed: port is already allocated");
        assert_eq!(err.code, "PORT_BUSY");
    }

    #[test]
    fn classifies_schema_mismatch() {
        let err = classify_error("FAILED: Can't locate revision identified by '0009_resource_protection'");
        assert_eq!(err.code, "DB_SCHEMA_MISMATCH");
        assert_eq!(err.action.as_deref(), Some("reset_db"));
    }

    #[test]
    fn classifies_unreleased_deep_image() {
        let err = classify_error(
            r#"Failed to pull vi5ha1/acadmess-deep:latest: not found"#,
        );
        assert_eq!(err.code, "DEEP_IMAGE_NOT_PUBLISHED");
    }

    #[test]
    fn falls_back_cleanly_for_unknown_errors() {
        let err = classify_error("obscure panic 0xdeadbeef");
        assert_eq!(err.code, "UNEXPECTED_ERROR");
        assert_eq!(err.title, "Something went wrong");
        assert_eq!(err.details.as_deref(), Some("obscure panic 0xdeadbeef"));
    }
}
