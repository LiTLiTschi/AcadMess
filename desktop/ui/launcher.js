const { invoke } = window.__TAURI__.core;
const { openUrl } = window.__TAURI__.opener;
const Errors = window.AcadMessErrors;

const splashRoot = document.getElementById('splash-root');
const setupView = document.getElementById('setup-view');
const bootView = document.getElementById('boot-view');
const logoStage = document.getElementById('logo-stage');
const alertBox = document.getElementById('alert-box');
const setupAlert = document.getElementById('setup-alert');
const heading = document.getElementById('boot-heading');
const sub = document.getElementById('boot-sub');
const progressBar = document.getElementById('progress-bar');
const svcList = document.getElementById('svc-list');
const btnPrimary = document.getElementById('btn-primary-action');
const btnRetry = document.getElementById('btn-retry');
const btnOpenWeb = document.getElementById('btn-open-web');
const btnToggleDetails = document.getElementById('btn-toggle-details');
const detailsPanel = document.getElementById('details-panel');
const metaLine = document.getElementById('meta-line');

// Setup Wizard elements
const setupDockerCard = document.getElementById('setup-docker-card');
const setupDockerTitle = document.getElementById('setup-docker-title');
const setupDockerSub = document.getElementById('setup-docker-sub');
const btnSetupDockerAction = document.getElementById('btn-setup-docker-action');
const btnSetupDockerRecheck = document.getElementById('btn-setup-docker-recheck');
const setupDeep = document.getElementById('setup-deep');
const setupRender = document.getElementById('setup-render');
const setupReranker = document.getElementById('setup-reranker');
const setupWorkers = document.getElementById('setup-workers');
const setupEstimate = document.getElementById('setup-estimate');
const btnSetupStart = document.getElementById('btn-setup-start');
const presetButtons = Array.from(document.querySelectorAll('#setup-presets .preset-card'));

let dockerLaunchSent = false;
let servicesStartSent = false;
let startInFlight = false;
let lastStartError = null;
let navigated = false;
let lastRamGb = 0;

function fmtRam(gb) {
  const num = Number(gb);
  if (!Number.isFinite(num) || num <= 0) return '';
  return `${num.toFixed(2)} GB`;
}

function showBootError(err) {
  Errors.render(alertBox, err, {
    invoke,
    openUrl,
    onRetry: () => {
      dockerLaunchSent = false;
      servicesStartSent = false;
      lastStartError = null;
      Errors.render(alertBox, null);
      tick();
    },
  });
}

function showBootNotice(kind, msg) {
  alertBox.replaceChildren();
  if (!msg) return;
  const div = document.createElement('div');
  div.className = `notice-card ${kind}`;
  div.textContent = msg;
  alertBox.appendChild(div);
}

function updateSetupEstimate() {
  let gb = 2.6;
  if (setupDeep.checked) gb += 1.8;
  if (setupRender.checked) gb += 1.1;
  const ramRec = setupReranker.checked || setupDeep.checked ? '8 GB+ RAM recommended' : 'Great for 4 GB+ RAM';
  setupEstimate.textContent = `Estimated first download: ~${gb.toFixed(1)} GB · ${ramRec}`;
  const isLight = !setupDeep.checked && !setupRender.checked && !setupReranker.checked;
  const isFull = setupDeep.checked && setupRender.checked;
  presetButtons.forEach((btn) => {
    const p = btn.dataset.preset;
    btn.classList.toggle('is-selected', (p === 'lightweight' && isLight) || (p === 'full' && isFull));
  });
}

presetButtons.forEach((btn) => {
  btn.addEventListener('click', () => {
    const preset = btn.dataset.preset;
    if (preset === 'lightweight') {
      setupDeep.checked = false;
      setupRender.checked = false;
      setupReranker.checked = false;
      setupWorkers.value = 'auto';
    } else if (preset === 'full') {
      setupDeep.checked = true;
      setupRender.checked = true;
      setupReranker.checked = lastRamGb >= 7.8;
      setupWorkers.value = 'auto';
    }
    updateSetupEstimate();
  });
});

[setupDeep, setupRender, setupReranker].forEach((el) => {
  el.addEventListener('change', updateSetupEstimate);
});

btnSetupDockerRecheck.addEventListener('click', () => tick());

btnSetupStart.addEventListener('click', async () => {
  btnSetupStart.disabled = true;
  btnSetupStart.textContent = 'Saving…';
  Errors.render(setupAlert, null);
  try {
    await invoke('complete_initial_setup', {
      config: {
        deep_extraction: setupDeep.checked,
        slide_rendering: setupRender.checked,
        reranker_enabled: setupReranker.checked,
        workers_mode: setupWorkers.value || 'auto',
      },
    });
    setupView.hidden = true;
    bootView.hidden = false;
    servicesStartSent = false;
    lastStartError = null;
    tick();
  } catch (err) {
    Errors.render(setupAlert, err, { invoke, openUrl });
  } finally {
    btnSetupStart.disabled = false;
    btnSetupStart.textContent = 'Set Up & Start AcadMess';
  }
});

document.getElementById('btn-open-settings').addEventListener('click', () => {
  invoke('open_settings_window').catch(() => {});
});
document.getElementById('btn-open-ctrl').addEventListener('click', () => {
  invoke('open_control_window').catch(() => {});
});
btnOpenWeb.addEventListener('click', () => {
  invoke('open_web_app').catch(() => {});
});
btnToggleDetails.addEventListener('click', () => {
  const open = detailsPanel.hidden;
  detailsPanel.hidden = !open;
  btnToggleDetails.innerHTML = open
    ? 'Hide container details &#9652;'
    : 'Show container details &#9662;';
});

async function runServicesNow() {
  if (startInFlight) return;
  lastStartError = null;
  servicesStartSent = true;
  startInFlight = true;
  btnRetry.style.display = 'none';
  showBootNotice(null, '');
  heading.textContent = 'Starting your workspace…';
  sub.textContent = 'Checking required images and starting services.';
  try {
    await invoke('start_services');
  } catch (e) {
    lastStartError = e;
    showBootError(e);
    btnRetry.style.display = 'none';
  } finally {
    startInFlight = false;
  }
}

btnRetry.addEventListener('click', () => {
  dockerLaunchSent = false;
  servicesStartSent = false;
  lastStartError = null;
  showBootNotice(null, '');
  tick();
});

function setStep(id, mode, stateLabel) {
  const el = document.getElementById(id);
  if (!el) return;
  el.classList.remove('is-active', 'is-done', 'is-error');
  if (mode) el.classList.add(mode);
  const lbl = el.querySelector('.step-state');
  if (lbl) lbl.textContent = stateLabel;
}

function renderServices(services, isBooting) {
  svcList.replaceChildren();
  if (!services || !services.length) {
    btnToggleDetails.hidden = true;
    detailsPanel.hidden = true;
    return;
  }
  btnToggleDetails.hidden = false;
  for (const s of services) {
    const row = document.createElement('div');
    row.className = 'svc-row';
    const name = document.createElement('span');
    name.textContent = s.name;
    const pill = document.createElement('span');

    const isOk = s.status === 'running' && (s.health === 'healthy' || s.health === 'none');
    const isStarting = s.status === 'running' && s.health === 'starting';
    const isWaitingDuringBoot =
      isBooting &&
      s.status !== 'running' &&
      (s.container === 'acadmess-local-worker' || s.container === 'acadmess-local-mcp-gateway');

    if (isOk) {
      pill.className = 'pill pill-ok';
      pill.textContent = 'Ready';
    } else if (isStarting) {
      pill.className = 'pill pill-warn';
      pill.textContent = 'Starting';
    } else if (isWaitingDuringBoot) {
      pill.className = 'pill pill-idle';
      pill.textContent = 'Waiting';
    } else {
      pill.className = 'pill pill-err';
      pill.textContent = s.health !== 'none' ? `${s.status} (${s.health})` : s.status;
    }
    row.append(name, pill);
    svcList.appendChild(row);
  }
}

function findService(services, container) {
  return (services || []).find((s) => s.container === container);
}

function renderSetupDockerGate(st) {
  if (!st.docker_installed) {
    setupDockerCard.hidden = false;
    setupDockerTitle.textContent = "Docker Desktop isn't installed yet";
    setupDockerSub.textContent = 'Install Docker Desktop to run AcadMess privately on your computer.';
    btnSetupDockerAction.hidden = false;
    btnSetupDockerAction.textContent = 'Download Docker Desktop';
    btnSetupDockerAction.onclick = () => openUrl('https://www.docker.com/products/docker-desktop/').catch(() => {});
    btnSetupStart.disabled = true;
    return;
  }
  if (!st.docker_running) {
    setupDockerCard.hidden = false;
    setupDockerTitle.textContent = "Docker Desktop isn't running";
    setupDockerSub.textContent = 'Start Docker Desktop before beginning setup so we can check your available memory.';
    btnSetupDockerAction.hidden = false;
    btnSetupDockerAction.textContent = 'Open Docker Desktop';
    btnSetupDockerAction.onclick = () => invoke('start_docker_desktop').catch((e) => Errors.render(setupAlert, e, { invoke, openUrl }));
    btnSetupStart.disabled = true;
    return;
  }
  if (st.docker_ram_gb > 0 && st.docker_ram_gb < 3.8) {
    setupDockerCard.hidden = false;
    setupDockerTitle.textContent = `Docker has ${fmtRam(st.docker_ram_gb)} RAM allocated`;
    setupDockerSub.textContent = 'At least 4 GB RAM is recommended. Keep Lightweight selected or increase RAM in Docker Desktop.';
    btnSetupDockerAction.hidden = false;
    btnSetupDockerAction.textContent = 'Open Docker Desktop';
    btnSetupDockerAction.onclick = () => invoke('start_docker_desktop').catch(() => {});
    btnSetupStart.disabled = false;
    return;
  }
  setupDockerCard.hidden = true;
  btnSetupStart.disabled = false;
}

async function tick() {
  try {
    const st = await invoke('get_status');
    lastRamGb = Number(st.docker_ram_gb || 0);
    const ram = fmtRam(st.docker_ram_gb);
    metaLine.textContent = st.docker_running && ram
      ? `Docker ${ram} RAM · ${st.ingestion_workers} worker${st.ingestion_workers > 1 ? 's' : ''}`
      : 'Waiting for Docker Desktop…';
    metaLine.title = st.data_dir || '';

    // First-Time Setup Wizard: never pull images or start containers until confirmed!
    if (st.setup_complete === false) {
      setupView.hidden = false;
      bootView.hidden = true;
      renderSetupDockerGate(st);
      updateSetupEstimate();
      return;
    }

    setupView.hidden = true;
    bootView.hidden = false;

    const pg = findService(st.services, 'acadmess-local-postgres');
    const app = findService(st.services, 'acadmess-local-app');
    const worker = findService(st.services, 'acadmess-local-worker');
    const gw = findService(st.services, 'acadmess-local-mcp-gateway');
    const isBooting = !st.app_ready && !st.schema_mismatch && !lastStartError;

    renderServices(st.services, isBooting);

    if (!st.docker_installed) {
      setStep('step-docker', 'is-error', 'Not found');
      setStep('step-db', '', 'Waiting');
      setStep('step-app', '', 'Waiting');
      setStep('step-mcp', '', 'Waiting');
      progressBar.style.width = '10%';
      heading.textContent = 'Docker Desktop is required';
      sub.textContent = 'Install Docker Desktop to run AcadMess privately on your computer.';
      btnPrimary.style.display = 'inline-flex';
      btnPrimary.textContent = 'Download Docker Desktop';
      btnPrimary.onclick = () => openUrl('https://www.docker.com/products/docker-desktop/');
      btnRetry.style.display = 'inline-flex';
      return;
    }

    if (!st.docker_running) {
      setStep('step-docker', 'is-active', 'Starting');
      setStep('step-db', '', 'Waiting');
      setStep('step-app', '', 'Waiting');
      setStep('step-mcp', '', 'Waiting');
      progressBar.style.width = '18%';
      heading.textContent = 'Waking up Docker Desktop…';
      sub.textContent = 'Waiting for the local Docker engine to become ready.';
      btnPrimary.style.display = 'inline-flex';
      btnPrimary.textContent = 'Open Docker Desktop';
      btnPrimary.onclick = async () => {
        btnPrimary.disabled = true;
        await invoke('start_docker_desktop').catch((e) => showBootError(e));
        btnPrimary.disabled = false;
      };
      if (!dockerLaunchSent) {
        dockerLaunchSent = true;
        invoke('start_docker_desktop').catch(() => {});
      }
      return;
    }

    setStep('step-docker', 'is-done', 'Ready');
    btnPrimary.style.display = 'none';
    btnPrimary.onclick = null;

    if (st.docker_ram_gb > 0 && st.docker_ram_gb < 3.8) {
      showBootNotice(
        'warn',
        `Docker has ${ram} RAM allocated. At least 4 GB is recommended for smooth processing.`
      );
    } else if (!st.port_8000_free && !st.app_ready) {
      setStep('step-app', 'is-error', 'Port busy');
      heading.textContent = 'Another app is using port 8000';
      sub.textContent = 'Close the other app or older AcadMess container, then click Retry.';
      showBootError({
        code: 'PORT_BUSY',
        title: 'Port 8000 is already in use',
        message: 'AcadMess needs local port 8000 to run.',
        hint: 'Stop any other app using port 8000 and click Retry.',
        action: 'retry',
      });
      return;
    } else if (st.schema_mismatch) {
      setStep('step-app', 'is-error', 'Needs reset');
      heading.textContent = 'Database needs a quick reset';
      sub.textContent = 'Your local database uses an older incompatible version.';
      showBootError({
        code: 'DB_SCHEMA_MISMATCH',
        title: 'Your local database needs a reset',
        message: "The saved database doesn't match this version of AcadMess.",
        hint: 'Click Reset Database to reinitialize it cleanly (this clears previously uploaded items).',
        action: 'reset_db',
      });
      return;
    } else if (!lastStartError) {
      showBootNotice(null, '');
    }

    const pgReady = pg && pg.status === 'running' && pg.health === 'healthy';
    const appStarting = app && app.status === 'running' && !st.app_ready;
    const mcpReady = worker?.status === 'running' && gw?.status === 'running';

    if (lastStartError) {
      setStep('step-db', pgReady ? 'is-done' : 'is-error', pgReady ? 'Ready' : 'Error');
      if (pgReady) setStep('step-app', 'is-error', 'Error');
      heading.textContent = "Couldn't start AcadMess";
      sub.textContent = 'See the suggested fix below.';
      return;
    }

    if (pgReady) setStep('step-db', 'is-done', 'Ready');
    else setStep('step-db', 'is-active', st.pull_status ? 'Downloading' : 'Starting');

    if (st.app_ready) setStep('step-app', 'is-done', 'Ready');
    else if (pgReady || appStarting) setStep('step-app', 'is-active', 'Starting');
    else setStep('step-app', '', 'Waiting');

    if (mcpReady && st.app_ready) setStep('step-mcp', 'is-done', 'Ready');
    else if (st.app_ready) setStep('step-mcp', 'is-active', 'Starting');
    else setStep('step-mcp', '', 'Waiting');

    if (st.app_ready) {
      progressBar.style.width = '100%';
      progressBar.classList.add('is-ready');
      logoStage.classList.add('is-ready');
      heading.textContent = "You're all set.";
      sub.textContent = 'Opening your local AcadMess library…';
      btnRetry.style.display = 'none';
      btnOpenWeb.style.display = 'inline-flex';
      if (!navigated) {
        navigated = true;
        setTimeout(() => {
          splashRoot.classList.add('is-leaving');
          setTimeout(() => {
            invoke('open_web_app').catch(() => {});
          }, 320);
        }, 550);
      }
      return;
    }

    let pct = 28;
    if (st.pull_status) pct = 38;
    if (pgReady) pct = 56;
    if (appStarting) pct = 78;
    progressBar.style.width = `${pct}%`;

    if (!servicesStartSent) {
      runServicesNow();
    } else if (st.pull_status) {
      heading.textContent = st.pull_status;
      sub.textContent = 'First-time setup downloads Docker images once. Please keep this window open.';
    } else if (pgReady) {
      heading.textContent = 'Warming up AcadMess…';
      sub.textContent = 'Running database checks and starting your local library.';
    } else {
      heading.textContent = 'Starting your workspace…';
      sub.textContent = 'Usually takes 10–20 seconds after images are downloaded.';
    }
  } catch (err) {
    showBootError(err);
  }
}

async function pollLoop() {
  await tick();
  if (!navigated) {
    setTimeout(pollLoop, 2000);
  }
}

pollLoop();
