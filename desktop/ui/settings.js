const { invoke } = window.__TAURI__.core;
const { openUrl } = window.__TAURI__.opener;
const Errors = window.AcadMessErrors;

const alertEl = document.getElementById('settings-alert');
const optWarnBanner = document.getElementById('optional-warning-banner');
const optWarnText = document.getElementById('optional-warning-text');
const toggleDeep = document.getElementById('toggle-deep');
const toggleRender = document.getElementById('toggle-render');
const toggleReranker = document.getElementById('toggle-reranker');
const pillDeep = document.getElementById('pill-deep');
const pillRender = document.getElementById('pill-render');
const pillReranker = document.getElementById('pill-reranker');
const selectWorkers = document.getElementById('select-workers');
const workersHint = document.getElementById('workers-hint');
const dataDirText = document.getElementById('data-dir-text');
const btnReclaim = document.getElementById('btn-reclaim');
const restartBanner = document.getElementById('restart-banner');
const btnRestartNow = document.getElementById('btn-restart-now');

function fmtRam(gb) {
  const num = Number(gb);
  if (!Number.isFinite(num) || num <= 0) return '';
  return `${num.toFixed(2)} GB`;
}

function showError(err, onRetry) {
  Errors.render(alertEl, err, { invoke, openUrl, onRetry });
}

function setAlert(kind, msg) {
  alertEl.replaceChildren();
  if (!msg) return;
  const d = document.createElement('div');
  d.className = `alert alert-${kind}`;
  d.textContent = msg;
  alertEl.appendChild(d);
}

const btnEngineToggle = document.getElementById('btn-engine-toggle');
let engineRunning = false;

function updateEngineButton(running) {
  engineRunning = Boolean(running);
  if (!btnEngineToggle) return;
  btnEngineToggle.disabled = false;
  if (engineRunning) {
    btnEngineToggle.textContent = 'Stop Engine';
    btnEngineToggle.className = 'btn btn-danger btn-sm';
    btnEngineToggle.title = 'Stop the local server (disconnects ChatGPT & Claude until started again)';
  } else {
    btnEngineToggle.textContent = 'Start Engine';
    btnEngineToggle.className = 'btn btn-primary btn-sm';
    btnEngineToggle.title = 'Start the local server so ChatGPT & Claude can connect';
  }
}

async function refreshEngineState() {
  try {
    const fast = await invoke('is_engine_running');
    updateEngineButton(Boolean(fast));
  } catch (_) {}
  try {
    const st = await invoke('get_status');
    const appSvc = (st.services || []).find((x) => x.container === 'acadmess-local-app');
    const isLive = Boolean(st.app_ready || (appSvc && appSvc.status === 'running'));
    updateEngineButton(isLive);
  } catch (_) {}
}

function setBusy(busy) {
  toggleDeep.disabled = busy;
  toggleRender.disabled = busy;
  toggleReranker.disabled = busy;
  selectWorkers.disabled = busy;
  btnReclaim.disabled = busy;
  btnRestartNow.disabled = busy;
  if (btnEngineToggle) btnEngineToggle.disabled = busy;
}

function showRestartBanner() {
  restartBanner.style.display = 'flex';
}

function updatePill(el, enabled, downloaded) {
  if (enabled) {
    el.className = 'pill pill-ok';
    el.textContent = 'On';
  } else if (downloaded) {
    el.className = 'pill pill-warn';
    el.textContent = 'Downloaded';
  } else {
    el.className = 'pill pill-off';
    el.textContent = 'Off';
  }
}

function applySettings(s) {
  toggleDeep.checked = Boolean(s.deep_extraction);
  toggleRender.checked = Boolean(s.slide_rendering);
  toggleReranker.checked = Boolean(s.reranker_enabled);
  selectWorkers.value = s.workers_mode || 'auto';

  updatePill(pillDeep, s.deep_extraction, s.deep_image_pulled);
  updatePill(pillRender, s.slide_rendering, s.libreoffice_image_pulled);
  updatePill(pillReranker, s.reranker_enabled, false);

  workersHint.textContent =
    s.effective_workers === 2
      ? 'Processing up to 2 files at once.'
      : 'Processing 1 file at a time (light on memory).';
  dataDirText.textContent = s.data_dir;
  if (optWarnBanner && optWarnText) {
    if (s.optional_warning) {
      optWarnText.textContent = s.optional_warning;
      optWarnBanner.style.display = 'flex';
    } else {
      optWarnBanner.style.display = 'none';
    }
  }
}

async function loadSettings() {
  try {
    const s = await invoke('get_settings');
    applySettings(s);
  } catch (e) {
    showError(e, loadSettings);
  }
}

async function handleToggle(command, enabled, label) {
  setBusy(true);
  setAlert('warn', enabled ? `Turning on ${label}...` : `Turning off ${label}...`);
  try {
    const s = await invoke(command, { enabled });
    applySettings(s);
    setAlert('', '');
    showRestartBanner();
  } catch (e) {
    showError(e);
    await loadSettings();
  } finally {
    setBusy(false);
  }
}

toggleDeep.addEventListener('change', (e) => {
  handleToggle('toggle_deep_extraction', e.target.checked, 'Deep Extraction');
});
toggleRender.addEventListener('change', (e) => {
  handleToggle('toggle_slide_rendering', e.target.checked, 'Slide & Document Images');
});
toggleReranker.addEventListener('change', (e) => {
  handleToggle('toggle_reranker', e.target.checked, 'Smarter Search');
});

selectWorkers.addEventListener('change', async (e) => {
  setBusy(true);
  setAlert('warn', 'Saving processing speed...');
  try {
    const s = await invoke('update_workers_mode', { mode: e.target.value });
    applySettings(s);
    setAlert('', '');
    showRestartBanner();
  } catch (err) {
    showError(err);
    await loadSettings();
  } finally {
    setBusy(false);
  }
});

btnRestartNow.addEventListener('click', async () => {
  setBusy(true);
  setAlert('warn', 'Restarting AcadMess to apply your changes...');
  try {
    await invoke('restart_services');
    restartBanner.style.display = 'none';
    setAlert('ok', 'All set! Your changes are now active.');
    await invoke('open_web_app');
  } catch (err) {
    showError(err);
  } finally {
    setBusy(false);
  }
});

document.getElementById('btn-open-folder').addEventListener('click', () => {
  invoke('open_app_data_folder').catch((e) => showError(e));
});

btnReclaim.addEventListener('click', async () => {
  setBusy(true);
  setAlert('warn', 'Clearing unused files...');
  try {
    const msg = await invoke('reclaim_space');
    setAlert('ok', msg);
    await loadSettings();
  } catch (e) {
    showError(e);
  } finally {
    setBusy(false);
  }
});

document.getElementById('btn-open-ctrl').addEventListener('click', () => {
  invoke('open_control_window').catch(() => {});
});

btnEngineToggle?.addEventListener('click', async () => {
  setBusy(true);
  if (engineRunning) {
    setAlert('warn', 'Stopping AcadMess engine...');
    try {
      await invoke('stop_services');
      updateEngineButton(false);
      setAlert('ok', 'Engine stopped. Your data is safely preserved.');
      await loadSettings();
    } catch (e) {
      showError(e);
    } finally {
      setBusy(false);
    }
  } else {
    setAlert('warn', 'Starting AcadMess engine...');
    try {
      await invoke('start_services');
      restartBanner.style.display = 'none';
      updateEngineButton(true);
      setAlert('ok', 'Engine is live — ChatGPT & Claude can now connect.');
      await loadSettings();
    } catch (e) {
      showError(e);
    } finally {
      setBusy(false);
    }
  }
});

const btnRepair = document.getElementById('btn-repair-images');
btnRepair?.addEventListener('click', async () => {
  setBusy(true);
  btnRepair.disabled = true;
  setAlert('warn', 'Updating Docker images and restarting AcadMess (your data is kept)...');
  try {
    const msg = await invoke('repair_images');
    setAlert('ok', msg);
    await loadSettings();
  } catch (e) {
    showError(e);
  } finally {
    setBusy(false);
    btnRepair.disabled = false;
  }
});

document.getElementById('btn-open-security')?.addEventListener('click', () => {
  invoke('open_security_settings').catch((e) => showError(e));
});

document.getElementById('btn-open-docker')?.addEventListener('click', () => {
  invoke('open_docker_settings').catch((e) => showError(e));
});

document.getElementById('btn-open-logs')?.addEventListener('click', () => {
  invoke('open_logs_folder').catch((e) => showError(e));
});

document.getElementById('btn-dismiss-opt-warn')?.addEventListener('click', async () => {
  await invoke('dismiss_optional_warning').catch(() => {});
  if (optWarnBanner) optWarnBanner.style.display = 'none';
});

document.getElementById('btn-rerun-setup')?.addEventListener('click', async () => {
  try {
    await invoke('reset_setup_wizard');
    await invoke('open_launcher_window');
  } catch (e) {
    showError(e);
  }
});

loadSettings();
refreshEngineState();
