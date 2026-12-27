window.AcadMessErrors = (() => {
  function normalize(err) {
    if (err && typeof err === 'object' && err.title && err.message) {
      return err;
    }
    const raw = typeof err === 'string' ? err : (err && err.message) || String(err || '');
    const lower = raw.toLowerCase();
    if (lower.includes('not installed') || lower.includes('cli not found')) {
      return {
        code: 'DOCKER_NOT_INSTALLED',
        title: "Docker Desktop isn't installed",
        message: 'AcadMess needs Docker Desktop to run privately on your computer.',
        hint: 'Install Docker Desktop, open it once, then click Retry.',
        action: 'download_docker',
        details: raw,
      };
    }
    if (lower.includes('not running') || lower.includes('docker.sock') || lower.includes('pipe/docker_engine')) {
      return {
        code: 'DOCKER_NOT_RUNNING',
        title: "Docker Desktop isn't running",
        message: "AcadMess couldn't connect to Docker Desktop.",
        hint: 'Open Docker Desktop, wait until it says Engine running, then try again.',
        action: 'start_docker',
        details: raw,
      };
    }
    return {
      code: 'UNEXPECTED_ERROR',
      title: 'Something went wrong',
      message: "AcadMess couldn't complete that action.",
      hint: 'Click Retry or open Logs to see what happened.',
      action: 'open_logs',
      details: raw || null,
    };
  }

  function actionLabel(code) {
    switch (code) {
      case 'download_docker': return 'Download Docker Desktop';
      case 'start_docker': return 'Open Docker Desktop';
      case 'open_docker': return 'Open Docker Desktop';
      case 'open_logs': return 'Open Logs';
      case 'open_security': return 'Open Security Settings';
      case 'reset_db': return 'Reset Database';
      case 'retry': return 'Retry';
      default: return null;
    }
  }

  function runDefaultAction(action, invoke, openUrl, onRetry) {
    if (action === 'download_docker') {
      if (openUrl) openUrl('https://www.docker.com/products/docker-desktop/').catch(() => {});
      return;
    }
    if (action === 'start_docker' || action === 'open_docker') {
      invoke('start_docker_desktop').catch(() => {});
      return;
    }
    if (action === 'open_logs') {
      invoke('open_logs_folder').catch(() => {});
      return;
    }
    if (action === 'open_security') {
      invoke('open_security_settings').catch(() => {});
      return;
    }
    if (action === 'reset_db') {
      invoke('reset_database_volume').catch(() => {});
      return;
    }
    if (action === 'retry' && typeof onRetry === 'function') {
      onRetry();
    }
  }

  function render(container, err, options = {}) {
    if (!container) return;
    container.replaceChildren();
    if (!err) return;

    const info = normalize(err);
    const card = document.createElement('div');
    card.className = 'err-card';
    card.setAttribute('role', 'alert');

    const title = document.createElement('div');
    title.className = 'err-card-title';
    title.textContent = info.title;
    card.appendChild(title);

    const body = document.createElement('p');
    body.className = 'err-card-msg';
    body.textContent = info.hint ? `${info.message} ${info.hint}` : info.message;
    card.appendChild(body);

    const actions = document.createElement('div');
    actions.className = 'err-card-actions';

    const label = actionLabel(info.action);
    if (label && options.invoke) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-primary btn-sm';
      btn.textContent = label;
      btn.addEventListener('click', () => {
        if (options.onAction && options.onAction(info.action) === true) return;
        runDefaultAction(info.action, options.invoke, options.openUrl, options.onRetry);
      });
      actions.appendChild(btn);
    }

    if (options.onRetry && info.action !== 'retry') {
      const retryBtn = document.createElement('button');
      retryBtn.type = 'button';
      retryBtn.className = 'btn btn-outline btn-sm';
      retryBtn.textContent = 'Retry';
      retryBtn.addEventListener('click', options.onRetry);
      actions.appendChild(retryBtn);
    }

    if (info.details) {
      const detailsWrap = document.createElement('details');
      detailsWrap.className = 'err-details';
      const summary = document.createElement('summary');
      summary.textContent = 'Technical details';
      detailsWrap.appendChild(summary);

      const pre = document.createElement('pre');
      pre.textContent = info.details;
      detailsWrap.appendChild(pre);

      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'btn btn-outline btn-sm';
      copyBtn.textContent = 'Copy details';
      copyBtn.addEventListener('click', () => {
        navigator.clipboard?.writeText(info.details || '').then(() => {
          copyBtn.textContent = 'Copied!';
          setTimeout(() => { copyBtn.textContent = 'Copy details'; }, 1500);
        }).catch(() => {});
      });
      detailsWrap.appendChild(copyBtn);

      if (actions.childNodes.length > 0) card.appendChild(actions);
      card.appendChild(detailsWrap);
    } else if (actions.childNodes.length > 0) {
      card.appendChild(actions);
    }

    container.appendChild(card);
  }

  return { normalize, render };
})();
