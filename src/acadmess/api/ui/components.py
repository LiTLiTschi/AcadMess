"""Reusable Minimalist App Shell components: Frosted Topbar, Modals, and shared UI scripts."""

# HTML and JavaScript templates are intentionally kept as readable markup.
# ruff: noqa: E501

import html

from acadmess.api.deps import PortalContext
from acadmess.api.ui.icons import (
    brand_logo_data_uri,
    icon_book,
    icon_database,
    icon_link,
    icon_refresh,
    icon_search,
    icon_settings,
    icon_sparkles,
    icon_upload,
)
from acadmess.api.ui.security import json_for_html_script
from acadmess.api.ui.styles import UI_CSS
from acadmess.services.workspaces import QuotaUsage


def esc(val: object) -> str:
    return html.escape("" if val is None else str(val))


def _nav_link(href: str, icon_svg: str, label: str, key: str, active_nav: str) -> str:
    is_active = active_nav == key
    cls = "nav-link active" if is_active else "nav-link"
    current = ' aria-current="page"' if is_active else ""
    return f'<a class="{cls}" href="{esc(href)}"{current}>{icon_svg}<span>{esc(label)}</span></a>'


def render_topbar(
    ctx: PortalContext,
    *,
    active_nav: str = "library",
    search_query: str = "",
) -> str:
    library_active = (
        "library"
        if active_nav in {"library", "dashboard", "subjects", "materials"}
        else active_nav
    )
    nav_html = "".join(
        [
            _nav_link("/app", icon_book(16), "Library", "library", library_active),
            _nav_link("/ui/quick", icon_sparkles(16), "Quick Upload", "quick", library_active),
            _nav_link("/ui/connect", icon_link(16), "Connect AI", "connect", library_active),
        ]
    )
    return f"""
<header class="app-topbar">
  <div class="app-topbar-inner">
    <div class="topbar-brand-group">
      <a class="brand-row" href="/app">
        <img class="brand-logo-img" src="{brand_logo_data_uri()}" alt="Acadmess logo" />
        <span>Acadmess</span>
      </a>
    </div>
    <nav class="app-nav" aria-label="Main Navigation">{nav_html}</nav>
    <div class="topbar-right">
      <div class="search-shell">
        <span class="search-ico">{icon_search(15)}</span>
        <input id="global-search-input" type="search" value="{esc(search_query)}"
          placeholder="Search library..." aria-label="Search library" />
        <span class="kbd-hint">&#8984;K</span>
      </div>
      <button type="button" class="icon-btn" id="global-refresh-btn" title="Refresh (⌘R / Ctrl+R)" aria-label="Refresh page" onclick="refreshAppPage(this)">
        {icon_refresh(16)}
      </button>
      <a class="icon-btn" href="/ui/settings" title="Settings" aria-label="Settings">
        {icon_settings(17)}
      </a>
    </div>
  </div>
</header>"""


def render_modals(
    ctx: PortalContext,
    *,
    subject_options_html: str,
    default_uni: str,
    uni_readonly: bool,
) -> str:
    no_subj_banner = (
        ""
        if subject_options_html
        else (
            '<div class="hint-banner">No subjects yet. '
            '<button type="button" class="text-action" onclick="openModal(\'subject-modal\')">'
            "Create your first subject</button> before uploading.</div>"
        )
    )
    upload_modal = f"""
<div class="modal-backdrop" id="upload-modal" role="dialog" aria-modal="true" aria-label="Upload Course Material">
  <div class="modal-card" style="max-width:560px;">
    <div class="modal-hdr">
      <h2 class="modal-title">Upload Material</h2>
      <button type="button" class="icon-btn" aria-label="Close" onclick="closeModal('upload-modal')">&times;</button>
    </div>
    {no_subj_banner}
    <form id="modal-upload-form">
      <div class="dropzone" id="upload-dropzone" style="padding:22px 16px;">
        <input type="file" id="modal-upload-file" name="file" accept=".pdf,.pptx,.docx,.ipynb,.png,.jpg,.jpeg,.webp" multiple />
        <div style="color:var(--accent);margin-bottom:6px;">{icon_upload(22)}</div>
        <div style="font-weight:700;font-size:0.93rem;" id="dropzone-file-label">
          Drop files here, or click to browse
        </div>
        <div style="font-size:0.79rem;color:var(--muted);margin-top:3px;" id="dropzone-file-sub">
          PDF, PPTX, DOCX, .ipynb, or images
        </div>
      </div>
      <div id="modal-upload-queue" style="display:none;margin-top:10px;border:1px solid var(--border);border-radius:var(--radius-sm);padding:8px 10px;max-height:140px;overflow:auto;font-size:0.82rem;"></div>

      <div style="margin-top:12px;">
        <input type="hidden" name="doc_order" value="1" />
        <label class="form-label">Subject
          <button type="button" class="text-action" style="font-size:0.78rem;margin-left:6px;"
            onclick="openModal('subject-modal')">+ New</button>
        </label>
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:nowrap;">
          <select class="form-select" id="modal-upload-subject" name="subject_code" required style="flex:1;min-width:0;">
            {subject_options_html}
          </select>
          <button type="submit" class="btn btn-primary" id="modal-upload-submit" style="flex-shrink:0;white-space:nowrap;">Upload &amp; Process</button>
          <button type="button" class="btn btn-outline btn-quiet-danger" id="modal-upload-abort" style="display:none;flex-shrink:0;white-space:nowrap;" onclick="cancelActiveUpload()">Cancel</button>
        </div>
      </div>

      <div class="upload-options-row" style="margin-top:12px;">
        <label class="opt-pill">
          <input class="opt-pill-input" type="checkbox" name="is_published" id="modal-upload-publish" checked />
          <span class="opt-pill-btn">Publish</span>
          <span class="opt-pill-tip">Make this document searchable by connected AI assistants right away.</span>
        </label>
        <label class="opt-pill">
          <input class="opt-pill-input" type="checkbox" name="text_only" id="modal-upload-text-only" checked />
          <span class="opt-pill-btn">Text only</span>
          <span class="opt-pill-tip">Fastest extraction for text-heavy PDFs. Slides and figures won&apos;t be rendered.</span>
        </label>
        <label class="opt-pill">
          <input class="opt-pill-input" type="checkbox" name="deep_extraction" id="modal-upload-deep" />
          <span class="opt-pill-btn">Deep extraction</span>
          <span class="opt-pill-tip">Extracts complex layouts, tables, diagrams, and equations (slower).</span>
        </label>
        <label class="opt-pill" id="modal-include-outputs-wrap" style="display:none;">
          <input class="opt-pill-input" type="checkbox" name="include_outputs" id="modal-upload-include-outputs" checked />
          <span class="opt-pill-btn">Include outputs</span>
          <span class="opt-pill-tip">For .ipynb notebooks: extract cell outputs, tables, and plots.</span>
        </label>
      </div>
      <div id="modal-deep-warning" class="hint-banner" style="display:none;margin-top:10px;border-color:#fde68a;background:#fffbeb;color:#92400e;">
        Deep extraction is not downloaded yet. Turn it on in <strong>Settings</strong> (gear icon at top right) to download it first.
      </div>

      <details id="modal-more-options" style="margin-top:12px;border-top:1px solid var(--border);padding-top:10px;">
        <summary style="cursor:pointer;font-size:0.82rem;font-weight:600;color:var(--muted);user-select:none;">
          More options <span id="modal-detected-type-badge" style="font-weight:500;margin-left:6px;opacity:0.8;"></span>
        </summary>
        <div class="grid-2" style="margin-top:10px;">
          <div>
            <label class="form-label" style="margin-top:0;">Document Type</label>
            <select class="form-select" id="modal-upload-doc-type" name="doc_type">
              <option value="slides">Slides</option>
              <option value="notes">Notes</option>
              <option value="syllabus">Syllabus</option>
              <option value="assignment">Assignment</option>
              <option value="exam_paper">Exam Paper</option>
              <option value="textbook">Textbook</option>
            </select>
          </div>
          <div>
            <label class="form-label" style="margin-top:0;">Course Unit (optional)
              <button type="button" class="text-action" style="font-size:0.78rem;margin-left:6px;"
                onclick="toggleInlineNewUnit()">+ New</button>
            </label>
            <select class="form-select" id="modal-upload-unit" name="unit_order">
              <option value="">(No Unit)</option>
            </select>
          </div>
        </div>
        <div id="modal-new-unit-wrap" style="display:none;margin-top:8px;padding:10px;border:1px solid var(--border);border-radius:var(--radius-sm);background:var(--surface-subtle);">
          <div style="display:flex;gap:8px;align-items:center;">
            <input class="form-input" id="inline-unit-order" type="number" min="1" value="1" style="width:72px;" title="Unit number" />
            <input class="form-input" id="inline-unit-title" type="text" placeholder="Unit title (e.g. Neural Networks)" style="flex:1;" />
            <button type="button" class="btn btn-primary btn-sm" id="inline-unit-save-btn" onclick="createInlineUnit()">Add</button>
          </div>
          <div id="inline-unit-status" class="status-msg" style="margin:4px 0 0;font-size:0.76rem;"></div>
        </div>
        <div style="margin-top:10px;">
          <label class="opt-pill">
            <input class="opt-pill-input" type="checkbox" id="toggle-new-version" />
            <span class="opt-pill-btn">Upload as new version</span>
            <span class="opt-pill-tip">Upload as a new draft version of an existing document.</span>
          </label>
        </div>
        <div id="modal-parent-wrap" style="display:none;margin-top:8px;">
          <label class="form-label" style="margin-top:2px;">Parent Document</label>
          <select class="form-select" id="modal-upload-parent" name="parent_document_id">
            <option value="">Select existing document...</option>
          </select>
        </div>
      </details>

      <div style="margin-top:10px;display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        <button type="button" class="btn btn-outline" id="modal-upload-refresh" style="display:none;" onclick="location.reload()">Refresh Page</button>
        <span id="modal-upload-status" class="status-msg" style="margin:0;"></span>
      </div>
    </form>
  </div>
</div>"""

    ro_attr = "readonly" if uni_readonly else ""
    subject_modal = f"""
<div class="modal-backdrop" id="subject-modal" role="dialog" aria-modal="true" aria-label="Create Subject">
  <div class="modal-card" style="max-width:460px;">
    <div class="modal-hdr">
      <h2 class="modal-title">New Subject</h2>
      <button type="button" class="icon-btn" aria-label="Close" onclick="closeModal('subject-modal')">&times;</button>
    </div>
    <form id="modal-subject-form">
      <input type="hidden" name="university" value="{esc(default_uni)}" {ro_attr} />
      <label class="form-label">Subject Code</label>
      <input class="form-input" name="code" placeholder="CS101" required />
      <label class="form-label">Subject Name</label>
      <input class="form-input" name="name" placeholder="Computer Systems" required />
      <label class="form-label">Term / Semester (optional)</label>
      <input class="form-input" name="term" placeholder="Spring 2026" />
      <div style="margin-top:16px;display:flex;align-items:center;gap:10px;">
        <button type="submit" class="btn btn-primary">Create Subject</button>
        <button type="button" class="btn btn-outline" onclick="closeModal('subject-modal')">Cancel</button>
        <span id="modal-subject-status" class="status-msg"></span>
      </div>
    </form>
  </div>
</div>"""

    lightbox_modal = """
<div class="lightbox-backdrop" id="guide-lightbox" role="dialog" aria-modal="true" aria-label="Screenshot preview" onclick="closeGuideLightbox()">
  <img class="lightbox-img" id="guide-lightbox-img" src="" alt="Screenshot preview" />
</div>
<div class="modal-backdrop" id="confirm-modal" role="dialog" aria-modal="true" aria-label="Confirm action">
  <div class="modal-card" style="max-width:420px;">
    <div class="modal-hdr">
      <h2 class="modal-title" id="confirm-modal-title">Confirm</h2>
      <button type="button" class="icon-btn" aria-label="Close" id="confirm-modal-close">&times;</button>
    </div>
    <p id="confirm-modal-msg" style="margin:6px 0 18px;color:var(--muted);font-size:0.9rem;line-height:1.5;"></p>
    <div style="display:flex;justify-content:flex-end;gap:10px;">
      <button type="button" class="btn btn-outline" id="confirm-modal-cancel">Cancel</button>
      <button type="button" class="btn btn-primary" id="confirm-modal-ok">Confirm</button>
    </div>
  </div>
</div>
<div class="modal-backdrop" id="prompt-modal" role="dialog" aria-modal="true" aria-label="Enter value">
  <div class="modal-card" style="max-width:420px;">
    <div class="modal-hdr">
      <h2 class="modal-title" id="prompt-modal-title">Rename</h2>
      <button type="button" class="icon-btn" aria-label="Close" id="prompt-modal-close">&times;</button>
    </div>
    <input class="form-input" id="prompt-modal-input" type="text" style="margin:6px 0 16px;" />
    <div style="display:flex;justify-content:flex-end;gap:10px;">
      <button type="button" class="btn btn-outline" id="prompt-modal-cancel">Cancel</button>
      <button type="button" class="btn btn-primary" id="prompt-modal-ok">Save</button>
    </div>
  </div>
</div>
<div class="modal-backdrop" id="notice-modal" role="alertdialog" aria-modal="true" aria-label="Notice">
  <div class="modal-card" style="max-width:420px;">
    <div class="modal-hdr">
      <h2 class="modal-title" id="notice-modal-title">Something went wrong</h2>
      <button type="button" class="icon-btn" aria-label="Close" id="notice-modal-close">&times;</button>
    </div>
    <p id="notice-modal-msg" style="margin:6px 0 18px;color:var(--muted);font-size:0.9rem;line-height:1.5;"></p>
    <div style="display:flex;justify-content:flex-end;">
      <button type="button" class="btn btn-primary" id="notice-modal-ok">OK</button>
    </div>
  </div>
</div>"""

    return upload_modal + subject_modal + lightbox_modal


def render_app_shell(
    ctx: PortalContext,
    *,
    title: str,
    active_nav: str,
    body_html: str,
    quota: QuotaUsage | None = None,
    units_map: dict[str, list[dict[str, object]]] | None = None,
    doc_versions: list[dict[str, str]] | None = None,
    subject_options_html: str = "",
    default_uni: str = "Default",
    uni_readonly: bool = False,
    search_query: str = "",
    extra_script: str = "",
) -> str:
    topbar_html = render_topbar(ctx, active_nav=active_nav, search_query=search_query)
    modals_html = render_modals(
        ctx,
        subject_options_html=subject_options_html,
        default_uni=default_uni,
        uni_readonly=uni_readonly,
    )
    portal_json = json_for_html_script(
        {"units": units_map or {}, "documents": doc_versions or []}
    )
    ws_id_str = str(ctx.active_workspace_id) if ctx.active_workspace_id else ""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <link rel="icon" type="image/png" href="{brand_logo_data_uri()}" />
  <title>{esc(title)} — Acadmess</title>
  <style>{UI_CSS}</style>
</head>
<body>
  <div class="app-shell">
    {topbar_html}
    <main class="content-wrap">
      <div id="bg-jobs-banner" class="bg-jobs-banner" hidden aria-live="polite">
        <div class="bg-jobs-top">
          <span id="bg-jobs-title">Preparing your file...</span>
          <button type="button" class="btn btn-outline btn-sm" id="bg-jobs-refresh" style="display:none;" onclick="location.reload()">Refresh</button>
        </div>
        <div id="bg-jobs-meta" class="bg-jobs-meta"></div>
        <div class="bg-jobs-track"><div id="bg-jobs-fill" class="bg-jobs-fill" style="width:14%;"></div></div>
      </div>
      {body_html}
    </main>
  </div>
  {modals_html}
<script type="application/json" id="portal-ui-data">{portal_json}</script>
<script>
const PORTAL_UI_DATA = JSON.parse(document.getElementById('portal-ui-data')?.textContent || '{{}}');
const UNITS_BY_SUBJ = PORTAL_UI_DATA.units || {{}};
const DOC_VERSIONS = PORTAL_UI_DATA.documents || [];
const ACTIVE_WS_ID = {json_for_html_script(ws_id_str)};

function internalUuidPath(prefix, rawId) {{
  const id = String(rawId || '');
  if (!/^[0-9a-f]{{8}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{4}}-[0-9a-f]{{12}}$/i.test(id)) return null;
  return prefix + encodeURIComponent(id);
}}

function openModal(id) {{
  closeAllPopovers();
  const el = document.getElementById(id);
  if (el) el.classList.add('open');
}}

function closeModal(id) {{
  document.getElementById(id)?.classList.remove('open');
}}

function openGuideLightbox(src, alt) {{
  const box = document.getElementById('guide-lightbox');
  const img = document.getElementById('guide-lightbox-img');
  if (box && img && src) {{
    img.src = src;
    img.alt = alt || 'Screenshot preview';
    box.classList.add('open');
  }}
}}

function closeGuideLightbox() {{
  document.getElementById('guide-lightbox')?.classList.remove('open');
}}

function openUploadModalFromEl(el) {{
  if (!el) return;
  openUploadModal(
    el.dataset.subjectCode || '',
    el.dataset.university || '',
    el.dataset.parentDocId || ''
  );
}}

function openUploadModal(subjectCode, uni, parentDocId) {{
  openModal('upload-modal');
  const queueBox = document.getElementById('modal-upload-queue');
  const st = document.getElementById('modal-upload-status');
  const refreshBtn = document.getElementById('modal-upload-refresh');
  const submitBtn = document.getElementById('modal-upload-submit');
  const cancelBtn = document.getElementById('modal-upload-cancel');
  if (queueBox && (!submitBtn || !submitBtn.disabled)) {{
    queueBox.style.display = 'none';
    queueBox.replaceChildren();
    if (st) {{ st.textContent = ''; st.classList.remove('err'); }}
    if (refreshBtn) refreshBtn.style.display = 'none';
    if (cancelBtn) cancelBtn.textContent = 'Cancel';
  }}
  const sel = document.getElementById('modal-upload-subject');
  if (sel && subjectCode) {{
    for (const opt of sel.options) {{
      if (opt.value === subjectCode && (!uni || opt.dataset.uni === uni)) {{
        opt.selected = true;
        break;
      }}
    }}
    sel.dispatchEvent(new Event('change'));
  }}
  const toggleVer = document.getElementById('toggle-new-version');
  const parentSel = document.getElementById('modal-upload-parent');
  if (toggleVer && parentSel && parentDocId) {{
    toggleVer.checked = true;
    toggleVer.dispatchEvent(new Event('change'));
    parentSel.value = parentDocId;
  }} else if (toggleVer && toggleVer.checked) {{
    toggleVer.checked = false;
    toggleVer.dispatchEvent(new Event('change'));
  }}
}}

function closeAllPopovers() {{
  document.querySelectorAll('.popover.open, .row-menu-pop.open').forEach(p => {{
    p.classList.remove('open');
    p.setAttribute('aria-hidden', 'true');
  }});
  document.querySelectorAll('[aria-controls][aria-expanded="true"]').forEach(trigger => {{
    trigger.setAttribute('aria-expanded', 'false');
  }});
}}

function togglePopover(id) {{
  const target = document.getElementById(id);
  if (!target) return;
  const wasOpen = target.classList.contains('open');
  closeAllPopovers();
  if (!wasOpen) {{
    target.classList.add('open');
    target.setAttribute('aria-hidden', 'false');
    const trigger = document.querySelector('[aria-controls="' + id + '"]');
    if (trigger) trigger.setAttribute('aria-expanded', 'true');
    if (id === 'jobs-popover') loadRecentJobs();
  }}
}}

function toggleRowMenu(btn) {{
  const pop = btn.nextElementSibling;
  if (!pop) return;
  const wasOpen = pop.classList.contains('open');
  closeAllPopovers();
  if (!wasOpen) pop.classList.add('open');
}}

document.addEventListener('click', (e) => {{
  if (!e.target.closest('.topbar-right') && !e.target.closest('.row-menu-wrap')) {{
    closeAllPopovers();
  }}
  if (e.target.classList.contains('modal-backdrop')) {{
    e.target.classList.remove('open');
  }}
}});

document.addEventListener('keydown', (e) => {{
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {{
    e.preventDefault();
    const inp = document.getElementById('global-search-input');
    if (inp) {{ inp.focus(); inp.select(); }}
  }} else if (e.key === 'Escape') {{
    closeAllPopovers();
    closeGuideLightbox();
    document.querySelectorAll('.modal-backdrop.open').forEach(m => m.classList.remove('open'));
  }}
}});

const globalSearch = document.getElementById('global-search-input');
if (globalSearch) {{
  globalSearch.addEventListener('keydown', (e) => {{
    if (e.key === 'Enter') {{
      const q = globalSearch.value.trim();
      window.location.href = '/app' + (q ? '?q=' + encodeURIComponent(q) : '') + '#materials';
    }}
  }});
}}

let _bgJobsTimer = null;
let _bgHadActiveJobs = false;
function friendlyJobStage(stage, status) {{
  const s = String(stage || '').toLowerCase();
  const st = String(status || '').toLowerCase();
  if (st === 'done' || st === 'completed' || st === 'succeeded') return 'Ready';
  if (st === 'failed') return 'Could not finish';
  if (st === 'queued' || s.includes('queue')) return 'Waiting to start';
  if (s.includes('render') || s.includes('parse') || s.includes('extract') || s.includes('ocr')) return 'Reading pages';
  if (s.includes('chunk') || s.includes('embed') || s.includes('index') || s.includes('vector')) return 'Preparing for search';
  if (s.includes('save') || s.includes('persist') || s.includes('final')) return 'Almost done';
  return 'Working on it';
}}

async function refreshBackgroundJobsBanner() {{
  const banner = document.getElementById('bg-jobs-banner');
  const titleEl = document.getElementById('bg-jobs-title');
  const metaEl = document.getElementById('bg-jobs-meta');
  const fillEl = document.getElementById('bg-jobs-fill');
  const refreshBtn = document.getElementById('bg-jobs-refresh');
  const dot = document.getElementById('jobs-notif-dot');
  if (!banner) return;
  try {{
    const res = await fetch('/api/jobs?limit=100');
    if (!res.ok) return;
    const jobs = await res.json();
    const active = jobs.filter((j) => j.status === 'queued' || j.status === 'running');
    if (dot) dot.classList.toggle('on', active.length > 0);
    if (active.length > 0) {{
      _bgHadActiveJobs = true;
      banner.hidden = false;
      banner.classList.remove('is-done');
      if (refreshBtn) refreshBtn.style.display = 'none';
      const totalPct = active.reduce((sum, j) => sum + Math.max(12, Number(j.progress_pct || 0)), 0);
      const avgPct = Math.min(95, Math.round(totalPct / active.length));
      if (titleEl) titleEl.textContent = active.length === 1 ? 'Preparing your file...' : 'Preparing ' + active.length + ' files...';
      if (metaEl) {{
        const displayJobs = active.slice().sort((a, b) => (a.status === 'running' ? 0 : 1) - (b.status === 'running' ? 0 : 1));
        metaEl.textContent = displayJobs.slice(0, 2).map((j) => (j.title || 'File') + ' · ' + friendlyJobStage(j.stage, j.status)).join('  •  ');
      }}
      if (fillEl) fillEl.style.width = avgPct + '%';
      if (!_bgJobsTimer) {{
        _bgJobsTimer = window.setInterval(refreshBackgroundJobsBanner, 2500);
      }}
    }} else {{
      if (_bgJobsTimer) {{
        window.clearInterval(_bgJobsTimer);
        _bgJobsTimer = null;
      }}
      if (_bgHadActiveJobs) {{
        _bgHadActiveJobs = false;
        banner.hidden = false;
        banner.classList.add('is-done');
        if (titleEl) titleEl.textContent = 'Ready!';
        if (metaEl) metaEl.textContent = 'Your files have finished processing.';
        if (fillEl) fillEl.style.width = '100%';
        if (refreshBtn) refreshBtn.style.display = 'inline-flex';
      }} else {{
        banner.hidden = true;
      }}
    }}
  }} catch (err) {{}}
}}
document.addEventListener('DOMContentLoaded', () => {{ refreshBackgroundJobsBanner(); }});

async function loadRecentJobs() {{
  const body = document.getElementById('jobs-popover-body');
  const dot = document.getElementById('jobs-notif-dot');
  if (!body) return;
  const res = await fetch('/api/jobs?limit=6');
  if (!res.ok) {{ body.textContent = 'Could not load jobs.'; return; }}
  const jobs = await res.json();
  if (!jobs.length) {{
    body.textContent = 'No recent background jobs.';
    return;
  }}
  const hasRunning = jobs.some(j => j.status === 'queued' || j.status === 'running');
  if (dot) dot.classList.toggle('on', hasRunning);
  const fragment = document.createDocumentFragment();
  jobs.forEach(j => {{
    const row = document.createElement('div');
    row.style.cssText = 'padding:7px 2px;border-bottom:1px solid #f1f5f9;';
    const title = document.createElement('div');
    title.style.cssText = 'font-weight:600;color:var(--text);';
    const link = document.createElement('a');
    link.textContent = j.title || 'Document';
    const documentPath = internalUuidPath('/ui/documents/', j.document_id);
    if (documentPath) link.href = documentPath;
    else link.removeAttribute('href');
    title.append(link);
    const meta = document.createElement('div');
    meta.style.cssText = 'display:flex;justify-content:space-between;align-items:center;margin-top:3px;';
    const badge = document.createElement('span');
    const badgeCls = j.status === 'completed' ? 'pub' : (j.status === 'failed' ? 'draft' : 'type');
    badge.className = 'badge ' + badgeCls;
    badge.textContent = String(j.status || 'unknown') + ' (' + String(j.stage || '') + ')';
    const pages = document.createElement('span');
    pages.textContent = String(Number(j.total_pages) || 0) + ' pages';
    meta.append(badge, pages);
    row.append(title, meta);
    fragment.append(row);
  }});
  body.replaceChildren(fragment);
}}

function toggleInlineNewUnit() {{
  const wrap = document.getElementById('modal-new-unit-wrap');
  if (!wrap) return;
  const open = wrap.style.display === 'none';
  wrap.style.display = open ? 'block' : 'none';
  if (open) {{
    const sel = document.getElementById('modal-upload-subject');
    const opt = sel?.selectedOptions[0];
    const key = opt ? (opt.dataset.uni + '::' + opt.value) : '';
    const existing = UNITS_BY_SUBJ[key] || [];
    const orderInp = document.getElementById('inline-unit-order');
    if (orderInp) orderInp.value = String(existing.length + 1);
    document.getElementById('inline-unit-title')?.focus();
  }}
}}

async function createInlineUnit() {{
  const sel = document.getElementById('modal-upload-subject');
  const opt = sel?.selectedOptions[0];
  const st = document.getElementById('inline-unit-status');
  const titleInp = document.getElementById('inline-unit-title');
  const orderInp = document.getElementById('inline-unit-order');
  const btn = document.getElementById('inline-unit-save-btn');
  if (!opt || !opt.value) {{
    if (st) {{ st.classList.add('err'); st.textContent = 'Select a subject first.'; }}
    return;
  }}
  const title = (titleInp?.value || '').trim();
  const unitOrder = Number(orderInp?.value || 1);
  if (!title) {{
    if (st) {{ st.classList.add('err'); st.textContent = 'Enter a unit title.'; }}
    return;
  }}
  if (btn) btn.disabled = true;
  if (st) {{ st.classList.remove('err'); st.textContent = 'Saving...'; }}
  try {{
    const url = '/api/subjects/' + encodeURIComponent(opt.value)
      + '/units?university=' + encodeURIComponent(opt.dataset.uni || 'Default');
    const res = await fetch(url, {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ unit_order: unitOrder, title }}),
    }});
    if (!res.ok) {{
      if (st) {{ st.classList.add('err'); st.textContent = await friendlyHttpError(res, 'Could not add unit.'); }}
      return;
    }}
    const created = await res.json();
    const key = (opt.dataset.uni || 'Default') + '::' + opt.value;
    UNITS_BY_SUBJ[key] = UNITS_BY_SUBJ[key] || [];
    UNITS_BY_SUBJ[key].push({{ unit_order: created.unit_order ?? unitOrder, title: created.title ?? title }});
    syncModalUploadPickers();
    const unitSel = document.getElementById('modal-upload-unit');
    if (unitSel) unitSel.value = String(created.unit_order ?? unitOrder);
    if (titleInp) titleInp.value = '';
    if (st) st.textContent = '';
    document.getElementById('modal-new-unit-wrap').style.display = 'none';
  }} catch (err) {{
    if (st) {{ st.classList.add('err'); st.textContent = 'Could not create unit.'; }}
  }} finally {{
    if (btn) btn.disabled = false;
  }}
}}

function syncModalUploadPickers() {{
  const sel = document.getElementById('modal-upload-subject');
  if (!sel) return;
  const opt = sel.selectedOptions[0];
  if (!opt) return;
  const key = opt.dataset.uni + '::' + opt.value;
  const unitSel = document.getElementById('modal-upload-unit');
  if (unitSel) {{
    const emptyUnit = document.createElement('option');
    emptyUnit.value = '';
    emptyUnit.textContent = '(No Unit)';
    unitSel.replaceChildren(emptyUnit);
    (UNITS_BY_SUBJ[key] || []).forEach(u => {{
      const o = document.createElement('option');
      o.value = String(u.unit_order);
      o.textContent = 'Unit ' + u.unit_order + ': ' + u.title;
      unitSel.appendChild(o);
    }});
  }}
  const parentSel = document.getElementById('modal-upload-parent');
  if (parentSel) {{
    const emptyParent = document.createElement('option');
    emptyParent.value = '';
    emptyParent.textContent = 'Select existing document...';
    parentSel.replaceChildren(emptyParent);
    DOC_VERSIONS.filter(
      d => d.subject_code === opt.value && d.university === opt.dataset.uni
    ).forEach(d => {{
      const o = document.createElement('option');
      o.value = d.id;
      o.textContent = d.label;
      parentSel.appendChild(o);
    }});
  }}
}}
const modalSubjSel = document.getElementById('modal-upload-subject');
if (modalSubjSel) {{
  modalSubjSel.addEventListener('change', syncModalUploadPickers);
  syncModalUploadPickers();
}}

const toggleVerChk = document.getElementById('toggle-new-version');
if (toggleVerChk) {{
  toggleVerChk.addEventListener('change', () => {{
    const wrap = document.getElementById('modal-parent-wrap');
    const pubChk = document.getElementById('modal-upload-publish');
    const parentSel = document.getElementById('modal-upload-parent');
    const on = toggleVerChk.checked;
    if (wrap) wrap.style.display = on ? 'block' : 'none';
    if (!on && parentSel) parentSel.value = '';
    if (pubChk) {{
      if (on) {{ pubChk.checked = false; pubChk.disabled = true; }}
      else {{ pubChk.disabled = false; }}
    }}
  }});
}}

const dropzone = document.getElementById('upload-dropzone');
const fileInput = document.getElementById('modal-upload-file');
function renderSelectedQueuePreview(files) {{
  const box = document.getElementById('modal-upload-queue');
  if (!box) return;
  if (!files || !files.length) {{
    box.style.display = 'none';
    box.replaceChildren();
    return;
  }}
  box.style.display = 'block';
  box.replaceChildren();
  Array.from(files).forEach((f, idx) => {{
    const row = document.createElement('div');
    row.id = 'upload-queue-row-' + idx;
    row.style.cssText = (
      'display:flex;justify-content:space-between;align-items:center;'
      + 'gap:10px;padding:4px 2px;'
      + (idx ? 'border-top:1px solid var(--border);' : '')
    );
    const nameEl = document.createElement('span');
    nameEl.style.cssText = 'font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;';
    nameEl.textContent = f.name;
    const statusEl = document.createElement('span');
    statusEl.className = 'status-msg';
    statusEl.style.cssText = 'white-space:nowrap;font-size:0.78rem;';
    statusEl.textContent = (f.size / (1024 * 1024)).toFixed(2) + ' MB · Ready';
    row.appendChild(nameEl);
    row.appendChild(statusEl);
    box.appendChild(row);
  }});
}}
function detectDocType(filename) {{
  const name = String(filename || '').toLowerCase();
  if (name.includes('syllabus')) return 'syllabus';
  if (name.includes('assign') || name.includes('homework') || /\\bhw\\d/.test(name) || /\\blab\\b/.test(name)) return 'assignment';
  if (name.includes('exam') || name.includes('midterm') || name.includes('quiz') || name.includes('pyq') || name.includes('final')) return 'exam_paper';
  if (name.includes('textbook') || name.includes('book')) return 'textbook';
  if (name.endsWith('.pptx')) return 'slides';
  if (name.endsWith('.docx') || name.endsWith('.ipynb')) return 'notes';
  if (name.includes('note') || name.includes('handout')) return 'notes';
  return 'slides';
}}

const DOC_TYPE_LABELS = {{
  slides: 'Slides',
  notes: 'Notes',
  syllabus: 'Syllabus',
  assignment: 'Assignment',
  exam_paper: 'Exam Paper',
  textbook: 'Textbook',
}};

if (dropzone && fileInput) {{
  dropzone.addEventListener('click', () => fileInput.click());
  const updateFileLabel = () => {{
    const lbl = document.getElementById('dropzone-file-label');
    const sub = document.getElementById('dropzone-file-sub');
    const typeSel = document.getElementById('modal-upload-doc-type');
    const badge = document.getElementById('modal-detected-type-badge');
    const nbWrap = document.getElementById('modal-include-outputs-wrap');
    const files = Array.from(fileInput.files || []);
    const hasNotebook = files.some((f) => /\\.ipynb$/i.test(f.name));
    if (nbWrap) nbWrap.style.display = hasNotebook ? 'inline-flex' : 'none';
    if (files.length > 0) {{
      const detected = detectDocType(files[0].name);
      if (typeSel) typeSel.value = detected;
      if (badge) badge.textContent = '(Detected: ' + (DOC_TYPE_LABELS[detected] || 'Slides') + ')';
      if (sub) sub.textContent = 'Detected type: ' + (DOC_TYPE_LABELS[detected] || 'Slides') + ' · Change in More options';
    }} else {{
      if (badge) badge.textContent = '';
      if (sub) sub.textContent = 'PDF, PPTX, DOCX, .ipynb, or images';
    }}
    if (lbl && files.length === 1) {{
      lbl.textContent = files[0].name;
    }} else if (lbl && files.length > 1) {{
      const totalMb = files.reduce((acc, f) => acc + f.size, 0) / (1024 * 1024);
      lbl.textContent = files.length + ' files selected (' + totalMb.toFixed(1) + ' MB)';
    }}
    renderSelectedQueuePreview(files);
  }};
  fileInput.addEventListener('change', updateFileLabel);
  dropzone.addEventListener('dragover', (e) => {{
    e.preventDefault();
    dropzone.classList.add('dragover');
  }});
  dropzone.addEventListener('dragleave', () => dropzone.classList.remove('dragover'));
  dropzone.addEventListener('drop', (e) => {{
    e.preventDefault();
    dropzone.classList.remove('dragover');
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length) {{
      const dt = new DataTransfer();
      let skipped = 0;
      for (const f of e.dataTransfer.files) {{
        if (/\\.(pdf|pptx|docx|ipynb|png|jpe?g|webp)$/i.test(f.name)) dt.items.add(f);
        else skipped += 1;
      }}
      if (dt.files.length) {{
        fileInput.files = dt.files;
        updateFileLabel();
        if (skipped) {{
          const lbl = document.getElementById('dropzone-file-label');
          if (lbl) lbl.textContent += ' (' + skipped + ' unsupported skipped)';
        }}
      }}
    }}
  }});
}}

let _capsDeepAvailable = null;
async function ensureCapabilitiesLoaded() {{
  if (_capsDeepAvailable !== null) return _capsDeepAvailable;
  try {{
    const r = await fetch('/api/capabilities');
    if (r.ok) {{
      const data = await r.json();
      _capsDeepAvailable = Boolean(data.deep_extraction);
      return _capsDeepAvailable;
    }}
  }} catch (_) {{}}
  return true;
}}

function bindExclusiveExtraction(textId, deepId, warnId) {{
  const textEl = document.getElementById(textId);
  const deepEl = document.getElementById(deepId);
  const warnEl = document.getElementById(warnId);
  if (!textEl || !deepEl) return;
  textEl.addEventListener('change', () => {{
    if (textEl.checked) {{
      deepEl.checked = false;
      if (warnEl) warnEl.style.display = 'none';
    }}
  }});
  deepEl.addEventListener('change', async () => {{
    if (!deepEl.checked) {{
      if (warnEl) warnEl.style.display = 'none';
      return;
    }}
    const available = await ensureCapabilitiesLoaded();
    if (!available) {{
      deepEl.checked = false;
      textEl.checked = true;
      if (warnEl) warnEl.style.display = 'block';
      return;
    }}
    if (warnEl) warnEl.style.display = 'none';
    textEl.checked = false;
  }});
}}
bindExclusiveExtraction('modal-upload-text-only', 'modal-upload-deep', 'modal-deep-warning');

let _modalUploadCtrl = null;
let _modalUploadCancelled = false;

function cancelActiveUpload() {{
  _modalUploadCancelled = true;
  if (_modalUploadCtrl) {{
    _modalUploadCtrl.abort();
    _modalUploadCtrl = null;
  }}
  const st = document.getElementById('modal-upload-status');
  const submitBtn = document.getElementById('modal-upload-submit');
  const abortBtn = document.getElementById('modal-upload-abort');
  const cancelBtn = document.getElementById('modal-upload-cancel');
  if (st) {{ st.classList.add('err'); st.textContent = 'Upload cancelled.'; }}
  if (submitBtn) submitBtn.disabled = false;
  if (abortBtn) abortBtn.style.display = 'none';
  if (cancelBtn) cancelBtn.textContent = 'Close';
}}

async function pollIngestionJob(jobId, statusEl, onDone, onFail) {{
  for (let i = 0; i < 300; i++) {{
    if (_modalUploadCancelled) return;
    const r = await fetch('/api/jobs/' + jobId);
    if (!r.ok) {{
      statusEl.classList.add('err');
      statusEl.textContent = 'Job check failed: ' + (await r.text());
      if (onFail) onFail();
      return;
    }}
    const j = await r.json();
    statusEl.classList.remove('err');
    statusEl.textContent = friendlyJobStage(j.stage, j.status) + '...';
    if (j.status === 'completed') {{ onDone(j); return; }}
    if (j.status === 'failed') {{
      statusEl.classList.add('err');
      statusEl.textContent = 'Failed: ' + (j.error_message || 'Unknown error');
      if (onFail) onFail(j);
      return;
    }}
    await new Promise(res => setTimeout(res, 1000));
  }}
  statusEl.textContent = 'Processing in background; check bell menu shortly.';
  if (onDone) onDone(null);
}}

const modalUploadForm = document.getElementById('modal-upload-form');
if (modalUploadForm) {{
  modalUploadForm.addEventListener('submit', async (e) => {{
    e.preventDefault();
    const st = document.getElementById('modal-upload-status');
    const submitBtn = document.getElementById('modal-upload-submit');
    const cancelBtn = document.getElementById('modal-upload-cancel');
    const refreshBtn = document.getElementById('modal-upload-refresh');
    const abortBtn = document.getElementById('modal-upload-abort');
    const files = Array.from(fileInput?.files || []);
    if (!files.length) {{
      st.classList.add('err');
      st.textContent = 'Select at least one file.';
      return;
    }}
    const isVer = document.getElementById('toggle-new-version')?.checked;
    if (isVer && files.length > 1) {{
      st.classList.add('err');
      st.textContent = 'New version upload accepts 1 file at a time.';
      return;
    }}
    _modalUploadCancelled = false;
    _modalUploadCtrl = new AbortController();
    st.classList.remove('err');
    if (refreshBtn) refreshBtn.style.display = 'none';
    if (submitBtn) submitBtn.disabled = true;
    if (abortBtn) abortBtn.style.display = 'inline-flex';
    if (cancelBtn) cancelBtn.textContent = 'Run in Background';
    renderSelectedQueuePreview(files);
    const dot = document.getElementById('jobs-notif-dot');
    if (dot) dot.classList.add('on');

    const baseFd = new FormData(e.target);
    const baseOrder = Number(baseFd.get('doc_order') || 1);
    const sel = document.getElementById('modal-upload-subject');
    const uniVal = sel?.selectedOptions[0]?.dataset.uni || '';
    const pollTasks = [];
    let completed = 0;
    let failed = 0;

    st.textContent = 'Queuing ' + files.length + ' file(s)...';
    for (let idx = 0; idx < files.length; idx++) {{
      const f = files[idx];
      const rowStatus = document.querySelector('#upload-queue-row-' + idx + ' .status-msg');
      if (rowStatus) rowStatus.textContent = 'Uploading...';
      const fd = new FormData();
      fd.set('file', f);
      fd.set('subject_code', baseFd.get('subject_code') || '');
      fd.set('doc_type', baseFd.get('doc_type') || 'slides');
      fd.set('doc_order', String(baseOrder + idx));
      fd.set('async_mode', 'true');
      const textOnly = baseFd.has('text_only');
      fd.set('parse_images', textOnly ? 'false' : 'true');
      fd.set('render_pages', textOnly ? 'false' : 'true');
      fd.set('deep_extraction', baseFd.has('deep_extraction') ? 'true' : 'false');
      fd.set('include_outputs', baseFd.has('include_outputs') ? 'true' : 'false');
      if (uniVal) fd.set('university', uniVal);
      if (baseFd.get('unit_order')) fd.set('unit_order', baseFd.get('unit_order'));
      if (isVer && baseFd.get('parent_document_id')) {{
        fd.set('parent_document_id', baseFd.get('parent_document_id'));
        fd.set('is_published', 'false');
      }} else {{
        fd.set('is_published', baseFd.has('is_published') ? 'true' : 'false');
      }}

      let res;
      try {{
        res = await fetch('/api/documents/upload', {{
          method: 'POST',
          body: fd,
          signal: _modalUploadCtrl?.signal,
        }});
      }} catch (err) {{
        if (err && err.name === 'AbortError') {{
          if (rowStatus) {{ rowStatus.classList.add('err'); rowStatus.textContent = 'Cancelled'; }}
          break;
        }}
        throw err;
      }}
      if (_modalUploadCancelled) break;
      if (res.status === 202) {{
        const job = await res.json();
        if (rowStatus) rowStatus.textContent = 'queued...';
        if (typeof refreshBackgroundJobsBanner === 'function') refreshBackgroundJobsBanner();
        pollTasks.push(new Promise((resolve) => {{
          pollIngestionJob(
            job.job_id,
            rowStatus || st,
            (done) => {{
              if (done && rowStatus) rowStatus.textContent = 'Done';
              completed += 1;
              resolve(done);
            }},
            () => {{
              failed += 1;
              resolve(null);
            }}
          );
        }}));
      }} else if (res.ok) {{
        const data = await res.json();
        if (rowStatus) rowStatus.textContent = 'Done';
        completed += 1;
        pollTasks.push(Promise.resolve(data));
      }} else {{
        failed += 1;
        if (rowStatus) {{
          rowStatus.classList.add('err');
          rowStatus.textContent = await friendlyHttpError(res, 'Could not upload this file.');
        }}
      }}
    }}

    if (_modalUploadCancelled) {{
      if (abortBtn) abortBtn.style.display = 'none';
      return;
    }}
    if (pollTasks.length) {{
      st.textContent = pollTasks.length === 1 ? 'Preparing your file...' : 'Preparing ' + pollTasks.length + ' files...';
      const results = await Promise.all(pollTasks);
      if (typeof loadRecentJobs === 'function') loadRecentJobs();
      if (files.length === 1 && results[0] && results[0].document_id) {{
        const documentPath = internalUuidPath('/ui/documents/', results[0].document_id);
        if (documentPath) {{
          window.location.assign(documentPath);
          return;
        }}
      }}
      st.textContent = 'Finished: ' + completed + ' completed, ' + failed + ' failed.';
      if (failed) st.classList.add('err');
      if (refreshBtn) refreshBtn.style.display = 'inline-flex';
    }} else {{
      st.classList.add('err');
      st.textContent = 'Upload failed.';
    }}
    if (submitBtn) submitBtn.disabled = false;
    if (abortBtn) abortBtn.style.display = 'none';
    if (cancelBtn) cancelBtn.textContent = 'Close';
  }});
}}

const modalSubjectForm = document.getElementById('modal-subject-form');
if (modalSubjectForm) {{
  modalSubjectForm.addEventListener('submit', async (e) => {{
    e.preventDefault();
    const st = document.getElementById('modal-subject-status');
    const fd = new FormData(e.target);
    const res = await fetch('/api/subjects', {{
      method: 'POST',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{
        university: fd.get('university'),
        code: fd.get('code'),
        name: fd.get('name'),
        term: fd.get('term') || null
      }})
    }});
    if (res.ok) {{
      const uploadModal = document.getElementById('upload-modal');
      if (uploadModal?.classList.contains('open')) {{
        const subject = await res.json();
        const uploadSubject = document.getElementById('modal-upload-subject');
        if (uploadSubject) {{
          const option = document.createElement('option');
          option.value = subject.code;
          option.dataset.uni = subject.university;
          option.textContent = subject.code + ' — ' + subject.name;
          uploadSubject.appendChild(option);
          uploadSubject.value = subject.code;
          uploadSubject.dispatchEvent(new Event('change'));
        }}
        closeModal('subject-modal');
        e.target.reset();
        st.classList.remove('err');
        st.textContent = '';
      }} else {{ location.reload(); }}
    }} else {{
      st.classList.add('err');
      st.textContent = await friendlyHttpError(res, 'Could not save subject.');
    }}
  }});
}}

async function friendlyHttpError(res, fallback) {{
  if (!res) return fallback || 'Could not reach AcadMess. Check that the engine is running in Settings.';
  try {{
    const raw = await res.text();
    if (raw) {{
      try {{
        const data = JSON.parse(raw);
        if (data && data.error && data.error.message) {{
          return data.error.hint ? data.error.message + ' ' + data.error.hint : data.error.message;
        }}
        if (data && typeof data.detail === 'string' && data.detail.trim()) {{
          return data.detail.trim();
        }}
      }} catch (_) {{}}
    }}
  }} catch (_) {{}}
  if (res.status === 401 || res.status === 403) return "You don't have permission for this action.";
  if (res.status === 404) return 'This item could not be found. It may have been deleted.';
  if (res.status === 413) return 'This file is too large to upload.';
  if (res.status === 429) return 'Too many requests right now. Wait a moment and try again.';
  if (res.status === 503) return 'AcadMess is still starting up. Wait a few seconds and retry.';
  if (res.status >= 500) return 'AcadMess ran into a problem. Try again in a moment.';
  return fallback || 'Something went wrong. Please try again.';
}}

function acadmessAlert(message, title) {{
  const modal = document.getElementById('notice-modal');
  const titleEl = document.getElementById('notice-modal-title');
  const msgEl = document.getElementById('notice-modal-msg');
  const okBtn = document.getElementById('notice-modal-ok');
  const closeBtn = document.getElementById('notice-modal-close');
  if (!modal || !msgEl) return;
  if (titleEl) titleEl.textContent = title || 'Something went wrong';
  msgEl.textContent = String(message || 'Please try again.');
  modal.classList.add('open');
  const close = () => modal.classList.remove('open');
  if (okBtn) okBtn.onclick = close;
  if (closeBtn) closeBtn.onclick = close;
}}

async function toggleDocPublish(docId, nextPub) {{
  const res = await fetch('/api/documents/' + docId, {{
    method: 'PATCH',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{ is_published: nextPub }})
  }});
  if (res.ok) location.reload();
  else acadmessAlert(await friendlyHttpError(res, 'Could not update document status.'), 'Update failed');
}}

function acadmessConfirm(message, opts) {{
  const options = opts || {{}};
  return new Promise((resolve) => {{
    const modal = document.getElementById('confirm-modal');
    const titleEl = document.getElementById('confirm-modal-title');
    const msgEl = document.getElementById('confirm-modal-msg');
    const okBtn = document.getElementById('confirm-modal-ok');
    const cancelBtn = document.getElementById('confirm-modal-cancel');
    const closeBtn = document.getElementById('confirm-modal-close');
    if (!modal || !okBtn || !cancelBtn) {{ resolve(false); return; }}
    if (titleEl) titleEl.textContent = options.title || 'Please confirm';
    if (msgEl) msgEl.textContent = String(message || '');
    okBtn.textContent = options.confirmLabel || 'Delete';
    okBtn.style.background = options.danger === false ? '' : '#dc2626';
    okBtn.style.borderColor = options.danger === false ? '' : '#dc2626';
    modal.classList.add('open');
    const done = (val) => {{
      modal.classList.remove('open');
      okBtn.onclick = null;
      cancelBtn.onclick = null;
      if (closeBtn) closeBtn.onclick = null;
      resolve(val);
    }};
    okBtn.onclick = () => done(true);
    cancelBtn.onclick = () => done(false);
    if (closeBtn) closeBtn.onclick = () => done(false);
  }});
}}

function acadmessPrompt(title, defaultValue) {{
  return new Promise((resolve) => {{
    const modal = document.getElementById('prompt-modal');
    const titleEl = document.getElementById('prompt-modal-title');
    const inputEl = document.getElementById('prompt-modal-input');
    const okBtn = document.getElementById('prompt-modal-ok');
    const cancelBtn = document.getElementById('prompt-modal-cancel');
    const closeBtn = document.getElementById('prompt-modal-close');
    if (!modal || !inputEl || !okBtn || !cancelBtn) {{ resolve(null); return; }}
    if (titleEl) titleEl.textContent = title || 'Rename';
    inputEl.value = String(defaultValue || '');
    modal.classList.add('open');
    setTimeout(() => {{ inputEl.focus(); inputEl.select(); }}, 30);
    const done = (val) => {{
      modal.classList.remove('open');
      okBtn.onclick = null;
      cancelBtn.onclick = null;
      if (closeBtn) closeBtn.onclick = null;
      inputEl.onkeydown = null;
      resolve(val);
    }};
    okBtn.onclick = () => done(inputEl.value);
    cancelBtn.onclick = () => done(null);
    if (closeBtn) closeBtn.onclick = () => done(null);
    inputEl.onkeydown = (ev) => {{
      if (ev.key === 'Enter') {{ ev.preventDefault(); done(inputEl.value); }}
      if (ev.key === 'Escape') {{ ev.preventDefault(); done(null); }}
    }};
  }});
}}

function deleteDocFromEl(el) {{
  if (!el) return;
  deleteDoc(el.dataset.docId || '', el.dataset.docTitle || '');
}}
async function deleteDoc(docId, title) {{
  if (!docId) return;
  const ok = await acadmessConfirm('Delete "' + title + '" and its rendered slides?', {{ title: 'Delete Document', confirmLabel: 'Delete' }});
  if (!ok) return;
  const res = await fetch('/api/documents/' + docId, {{ method: 'DELETE' }});
  if (res.ok) location.reload();
  else acadmessAlert(await friendlyHttpError(res, 'Could not delete this document.'), 'Delete failed');
}}

function refreshAppPage(btn) {{
  if (btn) {{
    btn.disabled = true;
    btn.style.opacity = '0.6';
    const svgEl = btn.querySelector('svg');
    if (svgEl) {{
      svgEl.style.transition = 'transform 0.5s ease';
      svgEl.style.transform = 'rotate(360deg)';
    }}
  }}
  location.reload();
}}

document.addEventListener('keydown', (e) => {{
  if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey && String(e.key || '').toLowerCase() === 'r') {{
    e.preventDefault();
    refreshAppPage(document.getElementById('global-refresh-btn'));
  }}
}});

async function copyMcpUrl() {{
  const el = document.getElementById('mcp-endpoint-url');
  const msg = document.getElementById('copy-mcp-msg');
  if (!el) return;
  try {{
    await navigator.clipboard.writeText(el.textContent.trim());
    if (msg) {{ msg.classList.remove('err'); msg.textContent = 'Copied'; }}
  }} catch (error) {{
    if (msg) {{ msg.classList.add('err'); msg.textContent = 'Copy was blocked by your browser'; }}
  }}
}}
{extra_script}
</script>
</body>
</html>"""


def subject_color_class(index: int) -> str:
    palette = ("ico-blue", "ico-purple", "ico-emerald", "ico-amber")
    return palette[index % len(palette)]


def fmt_date(dt) -> str:
    if dt is None:
        return "—"
    return dt.strftime("%b %d, %Y")


def icon_stat_database() -> str:
    return icon_database(19)
