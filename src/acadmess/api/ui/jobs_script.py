"""Browser script that shows background job progress and lets users cancel jobs."""

JOBS_JS = r"""
const BG_POLL_MS = 2500;
const BG_MAX_ROWS = 6;
const JOB_PHASES = {
  starting: ['Starting', ''],
  converting: ['Converting to PDF', ''],
  reading: ['Reading pages', 'pages'],
  rendering: ['Creating page images', 'pages'],
  layout: ['Analysing layout and scanned text', ''],
  saving: ['Saving pages', 'pages'],
  loading_model: ['Loading the search model', ''],
  embedding: ['Preparing for search', 'passages'],
};

function isActiveJob(j) {
  return j.status === 'queued' || j.status === 'running';
}

function formatDuration(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  if (s < 60) return s + ' s';
  const min = Math.floor(s / 60);
  if (min < 60) return min + ' min';
  const h = Math.floor(min / 60);
  if (h < 24) return h + ' h' + (min % 60 ? ' ' + (min % 60) + ' min' : '');
  return Math.floor(h / 24) + ' d' + (h % 24 ? ' ' + (h % 24) + ' h' : '');
}

function jobStatusText(j) {
  if (j.status === 'completed') return 'Ready';
  if (j.status === 'cancelled') return 'Cancelled';
  if (j.status === 'failed') return j.error_message || 'Could not finish processing.';
  if (j.status === 'queued') return j.attempt > 0 ? 'Waiting to restart' : 'Waiting to start';
  const phase = JOB_PHASES[j.phase];
  if (!phase) return 'Working on it';
  const [label, unit] = phase;
  if (!unit || !j.progress_total) return label;
  return label + ' · ' + Number(j.progress_done).toLocaleString() + ' of '
    + Number(j.progress_total).toLocaleString() + ' ' + unit;
}

function jobDetailText(j) {
  if (j.status === 'cancelled') return 'The file is kept. You can reprocess or delete it.';
  if (!isActiveJob(j)) return '';
  const parts = [];
  if (j.elapsed_seconds !== null) {
    const verb = j.status === 'queued' ? 'Waiting for ' : 'Running for ';
    parts.push(verb + formatDuration(j.elapsed_seconds));
  }
  if (j.eta_seconds !== null) {
    // Embedding is the last step, so only there the estimate covers the whole job.
    const scope = j.phase === 'embedding' ? ' left' : ' left in this step';
    parts.push('about ' + formatDuration(j.eta_seconds) + scope);
  }
  if (j.attempt > 1) parts.push('attempt ' + j.attempt + ' of ' + j.max_attempts);
  if (j.status === 'running' && j.idle_seconds !== null && !j.worker_lost) {
    const ago = j.idle_seconds < 5 ? 'just now' : formatDuration(j.idle_seconds) + ' ago';
    parts.push('last progress ' + ago);
  }
  return parts.join(' · ');
}

function jobWarningText(j) {
  if (!isActiveJob(j)) return '';
  if (j.worker_lost) {
    return 'The worker stopped responding. If processing does not restart within a few minutes, '
      + 'cancel it and reprocess the document.';
  }
  if (j.status === 'running' && j.phase === 'layout') {
    return 'This step reports no page count and can take hours for scanned books.';
  }
  if (j.status === 'running' && j.idle_seconds >= 600) {
    return 'No progress for ' + formatDuration(j.idle_seconds)
      + '. The worker is alive, but this step is very slow.';
  }
  if (j.status === 'queued' && j.elapsed_seconds >= 120) {
    return 'Another file may still be in progress, or the worker is not running.';
  }
  return '';
}

async function cancelJob(jobId, title, btn) {
  const ok = await acadmessConfirm(
    'Cancel processing of "' + title + '"? Progress on this run is discarded.',
    { title: 'Cancel processing', confirmLabel: 'Stop processing' }
  );
  if (!ok) return;
  const path = internalUuidPath('/api/jobs/', jobId);
  if (!path) return;
  if (btn) { btn.disabled = true; btn.textContent = 'Cancelling...'; }
  try {
    const res = await fetch(path + '/cancel', { method: 'POST' });
    if (!res.ok) {
      acadmessAlert(await friendlyHttpError(res, 'Could not cancel this job.'), 'Cancel failed');
    }
  } catch (err) {
    acadmessAlert('Could not reach AcadMess. The job was not cancelled.', 'Cancel failed');
  }
  if (btn) { btn.disabled = false; btn.textContent = 'Cancel'; }
  await refreshBackgroundJobsBanner();
}

function makeCancelButton(j) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'btn btn-outline btn-sm btn-quiet-danger';
  btn.textContent = 'Cancel';
  btn.setAttribute('aria-label', 'Cancel processing of ' + (j.title || 'file'));
  btn.addEventListener('click', () => cancelJob(j.job_id, j.title || 'File', btn));
  return btn;
}

let _bgJobsTimer = null;
// Jobs seen active on this page, so that their outcome can be shown once they end.
const _bgJobs = new Map();
const _bgRows = new Map();

function makeJobRow(j) {
  const el = (tag, cls) => Object.assign(document.createElement(tag), { className: cls });
  const row = {
    root: el('div', 'bg-job'), title: el('span', 'bg-job-title'), pct: el('span', 'bg-job-pct'),
    status: el('div', 'bg-jobs-meta'), detail: el('div', 'bg-jobs-meta'),
    warning: el('div', 'bg-job-warning'), track: el('div', 'bg-jobs-track'),
    fill: el('div', 'bg-jobs-fill'), cancel: makeCancelButton(j),
  };
  const top = el('div', 'bg-jobs-top');
  const right = el('span', 'bg-job-actions');
  right.append(row.pct, row.cancel);
  top.append(row.title, right);
  row.track.append(row.fill);
  row.root.append(top, row.status, row.detail, row.warning, row.track);
  return row;
}

function updateJobRow(row, j) {
  const active = isActiveJob(j);
  const setText = (node, text) => { node.textContent = text; node.hidden = !text; };
  setText(row.title, j.title || 'File');
  setText(row.status, jobStatusText(j));
  setText(row.detail, jobDetailText(j));
  setText(row.warning, jobWarningText(j));
  const unknownAmount = j.status === 'running' && j.phase === 'layout';
  setText(row.pct, j.status === 'running' && !unknownAmount ? j.progress_pct + '%' : '');
  row.root.classList.toggle('is-failed', j.status === 'failed');
  row.track.hidden = j.status !== 'running';
  row.fill.style.width = Math.max(1, Number(j.progress_pct || 0)) + '%';
  row.fill.classList.toggle('is-indeterminate', unknownAmount);
  row.cancel.hidden = !(active && j.can_cancel);
}

function backgroundJobsTitle(jobs) {
  const count = (status) => jobs.filter((j) => j.status === status).length;
  const active = jobs.filter(isActiveJob).length;
  if (active) return active === 1 ? 'Preparing your file...' : 'Preparing ' + active + ' files...';
  const failed = count('failed');
  const cancelled = count('cancelled');
  if (!failed && !cancelled) return 'Ready! Your files have finished processing.';
  const parts = [];
  if (count('completed')) parts.push(count('completed') + ' ready');
  if (failed) parts.push(failed + ' failed');
  if (cancelled) parts.push(cancelled + ' cancelled');
  return 'Finished: ' + parts.join(', ');
}

function setBannerTitle(text) {
  const titleEl = document.getElementById('bg-jobs-title');
  // The title is a live region: only touch it when it really changes.
  if (titleEl && titleEl.textContent !== text) titleEl.textContent = text;
}

async function refreshBackgroundJobsBanner() {
  const banner = document.getElementById('bg-jobs-banner');
  const list = document.getElementById('bg-jobs-list');
  if (!banner || !list) return;
  let latest;
  try {
    const res = await fetch('/api/jobs?limit=100');
    if (!res.ok) throw new Error('HTTP ' + res.status);
    latest = await res.json();
  } catch (err) {
    if (!banner.hidden && _bgJobsTimer) setBannerTitle('Cannot reach AcadMess. Retrying...');
    return;
  }
  latest.forEach((j) => { if (isActiveJob(j) || _bgJobs.has(j.job_id)) _bgJobs.set(j.job_id, j); });
  const known = new Set(latest.map((j) => j.job_id));
  // A job that vanished was deleted together with its document.
  for (const id of _bgJobs.keys()) {
    if (!known.has(id)) { _bgJobs.delete(id); _bgRows.get(id)?.root.remove(); _bgRows.delete(id); }
  }

  const order = ['running', 'queued', 'failed', 'cancelled', 'completed'];
  const jobs = Array.from(_bgJobs.values()).sort((a, b) =>
    order.indexOf(a.status) - order.indexOf(b.status)
    || String(a.created_at).localeCompare(String(b.created_at)));
  const activeCount = jobs.filter(isActiveJob).length;

  banner.hidden = jobs.length === 0;
  setBannerTitle(backgroundJobsTitle(jobs));
  const allReady = jobs.length > 0 && jobs.every((j) => j.status === 'completed');
  banner.classList.toggle('is-done', allReady);
  const refreshBtn = document.getElementById('bg-jobs-refresh');
  if (refreshBtn) refreshBtn.style.display = activeCount < jobs.length ? 'inline-flex' : 'none';

  jobs.forEach((j, idx) => {
    if (!_bgRows.has(j.job_id)) _bgRows.set(j.job_id, makeJobRow(j));
    const row = _bgRows.get(j.job_id);
    updateJobRow(row, j);
    row.root.hidden = idx >= BG_MAX_ROWS;
    // Moving a node drops keyboard focus, so only do it when the order changed.
    if (list.children[idx] !== row.root) list.insertBefore(row.root, list.children[idx] || null);
  });
  const more = document.getElementById('bg-jobs-more');
  if (more) {
    more.hidden = jobs.length <= BG_MAX_ROWS;
    more.textContent = 'and ' + (jobs.length - BG_MAX_ROWS) + ' more';
  }

  if (activeCount && !_bgJobsTimer) {
    _bgJobsTimer = window.setInterval(refreshBackgroundJobsBanner, BG_POLL_MS);
  } else if (!activeCount && _bgJobsTimer) {
    window.clearInterval(_bgJobsTimer);
    _bgJobsTimer = null;
  }
}
document.addEventListener('DOMContentLoaded', () => { refreshBackgroundJobsBanner(); });

// Follows one job for up to five minutes. ``onDone(null)`` means it is still running.
async function pollIngestionJob(jobId, statusEl, onDone, onFail) {
  for (let i = 0; i < 300; i++) {
    if (_modalUploadCancelled) return;
    const r = await fetch('/api/jobs/' + jobId);
    if (!r.ok) {
      statusEl.classList.add('err');
      statusEl.textContent = await friendlyHttpError(r, 'Could not check this file.');
      if (onFail) onFail();
      return;
    }
    const j = await r.json();
    statusEl.classList.remove('err');
    statusEl.textContent = jobStatusText(j);
    if (j.status === 'completed') { onDone(j); return; }
    if (j.status === 'failed' || j.status === 'cancelled') {
      statusEl.classList.add('err');
      if (onFail) onFail(j);
      return;
    }
    await new Promise(res => setTimeout(res, 1000));
  }
  statusEl.textContent = 'Still processing. Progress is shown at the top of the page.';
  if (onDone) onDone(null);
}
"""
