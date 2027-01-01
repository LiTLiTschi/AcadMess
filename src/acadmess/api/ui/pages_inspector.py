"""Slide Inspector & Version Rollback page (/ui/documents/{document_id}) inside App Shell."""

import uuid

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from acadmess.api.deps import PortalUiDep
from acadmess.api.ui.components import esc, render_app_shell
from acadmess.api.ui.data import (
    doc_processing_label,
    doc_version_num,
    is_doc_published,
    load_portal_snapshot,
)
from acadmess.api.ui.icons import icon_check
from acadmess.db.models import Document, IngestionJob, Page
from acadmess.ingestion.topic_index import get_or_compute_document_topics

router = APIRouter(tags=["inspector-ui"])


@router.get("/ui/documents/{document_id}", response_class=HTMLResponse)
def slide_inspector(
    document_id: uuid.UUID,
    ctx: PortalUiDep,
) -> HTMLResponse:
    if not ctx.can_edit_courses:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Instructor, owner, or admin privileges required for Slide Inspector.",
        )

    snap = load_portal_snapshot(ctx)
    with ctx.container.session_provider() as session:
        doc = session.scalar(
            select(Document)
            .options(
                selectinload(Document.subject),
                selectinload(Document.pages).selectinload(Page.tables),
                selectinload(Document.pages).selectinload(Page.visual_assets),
            )
            .where(Document.id == document_id)
        )
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Document {document_id} not found.",
            )
        ctx.assert_subject_access(doc.subject, write=True)

        group_id = getattr(doc, "version_group_id", None)
        if group_id is not None:
            versions = list(
                session.scalars(
                    select(Document)
                    .where(Document.version_group_id == group_id)
                    .order_by(Document.version_number.desc(), Document.created_at.desc())
                ).all()
            )
        else:
            versions = [doc]

        latest_job = session.scalar(
            select(IngestionJob)
            .where(IngestionJob.document_id == doc.id)
            .order_by(IngestionJob.created_at.desc())
            .limit(1)
        )

        is_pub = is_doc_published(doc)
        can_publish = doc.ingestion_status == "ready" and (doc.total_pages or 0) > 0
        ver = doc_version_num(doc)
        pub_btn_label = (
            "Unpublish (Make Draft)"
            if is_pub
            else f"Publish v{ver} (Replace Live)"
        )
        next_pub = "false" if is_pub else "true"
        pub_btn_html = (
            f'<button type="button" class="btn btn-primary" id="publish-btn">'
            f"{esc(pub_btn_label)}</button>"
            if (is_pub or can_publish)
            else ""
        )

        status_alert_html = ""
        if doc.ingestion_status == "failed":
            err_detail = (
                latest_job.error_message
                if latest_job is not None and latest_job.error_message
                else "Document parsing failed before any pages could be extracted."
            )
            status_alert_html = (
                "<div class='card' style='border-color:#fecaca;background:#fef2f2;color:#991b1b;"
                "margin-bottom:16px;padding:14px 18px;'>"
                "<strong style='display:block;margin-bottom:4px;'>"
                "Processing Failed (0 pages extracted)</strong>"
                f"<div style='font-size:0.86rem;'>{esc(err_detail)}</div>"
                "<div style='font-size:0.8rem;margin-top:6px;color:#7f1d1d;'>"
                "This file cannot be searched by AI assistants until it finishes processing. "
                "Click <strong>Reprocess Document</strong> or upload a valid PDF/PPTX/DOCX."
                "</div></div>"
            )
        elif doc.ingestion_status == "cancelled":
            status_alert_html = (
                "<div class='card' style='margin-bottom:16px;padding:14px 18px;'>"
                "<strong>Processing was cancelled.</strong> "
                "Click <strong>Reprocess Document</strong> to start again, or delete the file."
                "</div>"
            )
        elif doc.ingestion_status in {"queued", "pending", "processing", "running"}:
            status_alert_html = (
                "<div class='card' style='border-color:#bfdbfe;background:#eff6ff;color:#1e40af;"
                "margin-bottom:16px;padding:14px 18px;'>"
                "<strong>Processing in background.</strong> "
                "Live progress and Cancel are at the top of this page."
                "</div>"
            )

        version_rows = ""
        for v in versions:
            v_pub = is_doc_published(v)
            v_num = doc_version_num(v)
            v_processing_label = doc_processing_label(v)
            v_badge = (
                f"<span class='badge type'>{v_processing_label}</span>"
                if v_processing_label is not None
                else (
                    f"<span class='badge pub'>{icon_check(11)} LIVE</span>"
                    if v_pub
                    else "<span class='badge draft'>Draft / Archived</span>"
                )
            )
            current_tag = " <strong>(Viewing)</strong>" if v.id == doc.id else ""
            created = v.created_at.strftime("%Y-%m-%d %H:%M") if v.created_at else "—"
            v_can_publish = v.ingestion_status == "ready" and (v.total_pages or 0) > 0
            action_btn = (
                "<span class='badge'>Active</span>"
                if v_pub
                else (
                    f"<button type='button' class='btn btn-primary btn-sm' "
                    f"onclick=\"publishVersion('{v.id}')\">"
                    f"{'Rollback / ' if v_num < ver else ''}Publish v{v_num}</button>"
                    if v_can_publish
                    else "<span class='badge' style='color:var(--muted);'>Not ready</span>"
                )
            )
            version_rows += (
                f"<tr>"
                f"<td><span class='badge ver'>v{v_num}</span>{current_tag}</td>"
                f"<td>{esc(v.source_filename)}</td>"
                f"<td>{v.total_pages}</td>"
                f"<td>{v_badge}</td>"
                f"<td style='color:var(--muted);font-size:0.82rem;'>{esc(created)}</td>"
                f"<td style='text-align:right;'><div style='display:inline-flex;gap:6px;'>"
                f"<a class='btn btn-outline btn-sm' href='/ui/documents/{v.id}'>Inspect</a>"
                f"{action_btn}"
                f"</div></td>"
                f"</tr>"
            )

        sorted_pages = sorted(doc.pages, key=lambda p: p.page_number)
        topics = get_or_compute_document_topics(doc)
        main_count = sum(1 for t in topics if int(t.get("level") or 2) == 1)
        has_chapters = 0 < main_count < len(topics)
        slide_options_html = "".join(
            (
                f"<option value='{p.page_number}'>"
                f"Slide {p.page_number}"
                + (
                    f" — {esc((p.slide_title or '').strip()[:56])}"
                    if (p.slide_title or "").strip()
                    else ""
                )
                + "</option>"
            )
            for p in sorted_pages
        )

        if topics:
            index_rows_html = []
            for idx, topic in enumerate(topics, 1):
                t_title = str(topic.get("title") or "").strip()
                t_pages = str(topic.get("pages") or "").strip()
                first_page = int(topic.get("first_page") or 1)
                t_flags = topic.get("flags") or []
                t_level = int(topic.get("level") or 2)
                row_cls = "book-index-row"
                if has_chapters:
                    row_cls += " is-chapter" if t_level == 1 else " is-subtopic"
                li_hidden = " hidden" if (has_chapters and t_level != 1) else ""
                flags_html = (
                    "<span class='book-index-flags'>"
                    + "".join(
                        f"<span class='book-index-flag'>{esc(str(f))}</span>"
                        for f in t_flags
                    )
                    + "</span>"
                    if t_flags
                    else ""
                )
                index_rows_html.append(
                    f"<li data-topic-level='{t_level}'{li_hidden}>"
                    f"<button type='button' class='{row_cls}' "
                    f"data-jump-page='{first_page}' "
                    f"data-topic-text='{esc(t_title.lower())}'>"
                    f"<span class='book-index-num'>{idx:02d}</span>"
                    f"<span class='book-index-label'>{esc(t_title)}</span>"
                    f"{flags_html}"
                    f"<span class='book-index-leader' aria-hidden='true'></span>"
                    f"<span class='book-index-page'>{esc(t_pages or f'p. {first_page}')}</span>"
                    f"</button></li>"
                )
            topic_toggle_html = (
                "<div class='book-index-toggle' role='group' aria-label='Topic scope'>"
                f"<button type='button' class='book-index-toggle-btn is-active' "
                f"data-index-mode='main'>Main ({main_count})</button>"
                f"<button type='button' class='book-index-toggle-btn' "
                f"data-index-mode='all'>All ({len(topics)})</button>"
                "</div>"
                if has_chapters
                else ""
            )
            topic_filter_html = (
                "<input type='search' class='book-index-search' id='topic-index-filter' "
                "placeholder='Filter all topics in this document…' aria-label='Filter topics' />"
                if len(topics) > 10
                else ""
            )
            index_body_html = (
                f"{topic_filter_html}"
                f"<ol class='book-index-list' id='book-index-list'>"
                f"{''.join(index_rows_html)}</ol>"
            )
        else:
            topic_toggle_html = ""
            first_btn = (
                "<button type='button' class='btn btn-primary btn-sm' "
                "onclick='openSlideTab(1)'>Open Slide 1 &rarr;</button>"
                if sorted_pages
                else ""
            )
            index_body_html = (
                "<div style='text-align:center;padding:24px 0;color:#6b6355;'>"
                "<p style='margin:0 0 12px;'>No structured headings were detected in this "
                "document yet.</p>"
                f"{first_btn}</div>"
            )

        meta_topics = (
            f"{main_count} main &middot; {len(topics)} total headings"
            if has_chapters
            else f"{len(topics)} topic{'' if len(topics) == 1 else 's'}"
        )
        index_panel_html = f"""
<section class="book-index-sheet" aria-label="Document Topic Index">
  <header class="book-index-header">
    <span class="book-index-kicker">Table of Contents &amp; Index</span>
    <h2 class="book-index-title">{esc(doc.title)}</h2>
    <div class="book-index-meta">
      {esc(doc.subject.code)} &middot; {doc.total_pages} page{'' if doc.total_pages == 1 else 's'}
      &middot; {meta_topics}
    </div>
    {topic_toggle_html}
  </header>
  {index_body_html}
  <footer class="book-index-foot">
    <span>Click any topic to jump straight to that slide.</span>
    <button type="button" class="btn btn-outline btn-sm"
      onclick="openSlideTab({sorted_pages[0].page_number if sorted_pages else 1})">
      Browse Slides &rarr;
    </button>
  </footer>
</section>"""

        page_cards: list[str] = []
        for page in sorted_pages:
            badges = [f"<span class='badge ver'>Page {page.page_number}</span>"]
            if page.has_visuals:
                badges.append("<span class='badge type'>visuals</span>")
            if page.has_tables:
                badges.append("<span class='badge type'>tables</span>")
            if page.has_equations:
                badges.append("<span class='badge type'>equations</span>")

            if page.rendered_image_key:
                left_html = (
                    f"<img class='slide-img' src='/api/pages/{page.id}/image' "
                    f"alt='Page {page.page_number}' />"
                )
            else:
                left_html = "<p class='badge'>No rendered slide image stored.</p>"

            tables_html = "".join(
                f"<h4 style='margin:12px 0 6px;'>Table {t.table_index + 1}</h4>"
                f"<pre class='code-block'>{esc(t.markdown_table)}</pre>"
                for t in sorted(page.tables, key=lambda item: item.table_index)
            )
            notes_html = (
                f"<h4 style='margin:12px 0 6px;'>Speaker Notes</h4>"
                f"<pre class='code-block'>{esc(page.speaker_notes)}</pre>"
                if page.speaker_notes
                else ""
            )

            assets_html = ""
            for asset in sorted(page.visual_assets, key=lambda a: a.asset_index):
                assets_html += f"""
<div class="card card-pad" style="margin-top:12px;margin-bottom:0;background:var(--bg);">
  <div style="margin-bottom:8px;"><strong>Visual Asset #{asset.asset_index + 1}</strong>
    <span class="badge">{esc(asset.asset_type)} / {esc(asset.confidence)}</span></div>
  <img class="crop-img" src="/api/assets/{asset.id}/image" alt="Asset {asset.asset_index}" />
  <form class="asset-form" data-asset-id="{asset.id}">
    <label class="form-label">Title</label>
    <input class="form-input" name="title" value="{esc(asset.title or '')}" />
    <label class="form-label">Description</label>
    <textarea class="form-textarea" name="description" rows="3">{esc(asset.description)}</textarea>
    <label class="form-label">Extracted LaTeX</label>
    <input class="form-input" name="extracted_latex" value="{esc(asset.extracted_latex or '')}" />
    <div style="margin-top:10px;">
      <button type="submit" class="btn btn-primary btn-sm">Save Asset Metadata</button>
      <span class="status-msg"></span>
    </div>
  </form>
</div>"""

            page_cards.append(
                f"""
<div class="card card-pad slide-card" id="page-{page.page_number}"
  data-page-number="{page.page_number}">
  <div style="margin-bottom:12px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
    {''.join(badges)}
    <strong>{esc(page.slide_title or f'Page {page.page_number}')}</strong>
  </div>
  <div class="slide-split">
    <div>{left_html}</div>
    <div>
      <h4 style="margin-top:0;">Extracted Markdown</h4>
      <pre class="code-block">{esc(page.clean_markdown or page.raw_text)}</pre>
      {notes_html}
      {tables_html}
      {assets_html}
    </div>
  </div>
</div>"""
            )

    processing_label = doc_processing_label(doc)
    status_badge = (
        f"<span class='badge type'>{processing_label}</span>"
        if processing_label is not None
        else (
            f"<span class='badge pub'>{icon_check(12)} Published</span>"
            if is_pub
            else "<span class='badge draft'>Draft</span>"
        )
    )
    body_html = f"""
<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:12px;">
  <a class="btn btn-outline btn-sm" href="/ui/subjects/{doc.subject_id}">
    &larr; Back to Subject
  </a>
  <div style="font-size:0.83rem;color:var(--muted);">
    <a href="/app" style="color:var(--accent);font-weight:600;">Library</a>
    <span> / </span>
    <a href="/ui/subjects/{doc.subject_id}" style="color:var(--accent);font-weight:600;">
      {esc(doc.subject.code)}</a>
    <span> / {esc(doc.title)}</span>
  </div>
</div>
<div class="card card-pad">
  <div class="hero-row" style="margin-bottom:12px;">
    <div>
      <h1 class="hero-title">{esc(doc.title)} <span class="badge ver">v{ver}</span></h1>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">
        <span class="badge">[{esc(doc.subject.university)}] {esc(doc.subject.code)}</span>
        <span class="badge type">{esc(doc.doc_type)}</span>
        <span class="badge">{doc.total_pages} pages</span>
        <span class="badge">{esc(doc.ingestion_status)}</span>
        {status_badge}
      </div>
    </div>
    <div class="cta-row">
      {pub_btn_html}
      <button type="button" class="btn btn-outline" id="reprocess-btn">Reprocess Document</button>
      <button type="button" class="btn btn-danger" id="delete-doc-btn">Delete</button>
    </div>
  </div>
  <div class="doc-tabs" role="tablist" aria-label="Document views">
    <button type="button" class="doc-tab is-active" role="tab" aria-selected="true"
      data-doc-tab="index">Index <span class="doc-tab-count">{len(topics)}</span></button>
    <button type="button" class="doc-tab" role="tab" aria-selected="false"
      data-doc-tab="slides">Slides <span class="doc-tab-count">{len(sorted_pages)}</span></button>
    <button type="button" class="doc-tab" role="tab" aria-selected="false"
      data-doc-tab="versions">Versions <span class="doc-tab-count">{len(versions)}</span></button>
  </div>
</div>
{status_alert_html}

<div class="doc-pane" data-doc-pane="index">
  {index_panel_html}
</div>

<div class="doc-pane" data-doc-pane="slides" hidden>
  <div class="slide-picker-bar">
    <button type="button" class="btn btn-outline btn-sm" id="slide-prev-btn">&larr; Prev</button>
    <label for="slide-select" style="font-size:0.84rem;font-weight:650;color:var(--muted);">
      Jump to slide
    </label>
    <select id="slide-select" class="slide-picker-select" aria-label="Jump to slide">
      {slide_options_html}
    </select>
    <button type="button" class="btn btn-outline btn-sm" id="slide-next-btn">Next &rarr;</button>
    <span style="margin-left:auto;font-size:0.8rem;color:var(--muted);">
      {len(sorted_pages)} slide{'' if len(sorted_pages) == 1 else 's'}
    </span>
  </div>
  {
      ''.join(page_cards)
      if page_cards
      else "<div class='card card-pad'>No pages extracted yet.</div>"
  }
</div>

<div class="doc-pane" data-doc-pane="versions" hidden>
<div class="grid-2" style="margin-bottom:18px;">
  <div class="card card-pad" style="margin-bottom:0;overflow-x:auto;">
    <h3 class="section-title" style="margin-bottom:10px;">Version History &amp; Rollback</h3>
    <table class="data-table">
      <thead><tr><th>Ver</th><th>File</th><th>Pages</th><th>Status</th><th>Uploaded</th><th></th></tr></thead>
      <tbody>{version_rows}</tbody>
    </table>
  </div>
  <div class="card card-pad" style="margin-bottom:0;">
    <h3 class="section-title" style="margin-bottom:6px;">
      Upload Updated Version (Staged as Draft)
    </h3>
    <p style="font-size:0.85rem;color:var(--muted);margin:0 0 10px;">
      Extracts and renders the updated file into a Draft version so you can verify slides
      before replacing the live copy.
    </p>
    <form id="new-version-form">
      <label class="form-label">Updated File (.pdf, .pptx, .docx)</label>
      <input class="form-input" type="file" name="file" accept=".pdf,.pptx,.docx" required />
      <label class="form-label">Title (optional override)</label>
      <input class="form-input" name="title" value="{esc(doc.title)}" />
      <label class="form-label" style="display:flex;align-items:center;gap:8px;margin-top:8px;">
        <input type="checkbox" name="text_only" value="true" />
        Text only (skip images &amp; OCR)
      </label>
      <label class="form-label" style="display:flex;align-items:center;gap:8px;margin-top:6px;">
        <input type="checkbox" name="deep_extraction" value="true" />
        Deep understanding extraction (tables, layout &amp; equations &mdash; slower)
      </label>
      <div style="margin-top:12px;">
        <button type="submit" class="btn btn-primary">Upload Draft Version</button>
        <span id="new-version-status" class="status-msg"></span>
      </div>
    </form>
  </div>
</div>
</div>
"""

    inspector_js = f"""
document.querySelectorAll('.asset-form').forEach((form) => {{
  form.addEventListener('submit', async (e) => {{
    e.preventDefault();
    const id = form.dataset.assetId;
    const msg = form.querySelector('.status-msg');
    msg.classList.remove('err');
    msg.textContent = 'Saving...';
    const fd = new FormData(form);
    const res = await fetch('/api/assets/' + id, {{
      method: 'PATCH',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{
        title: fd.get('title') || null,
        description: fd.get('description'),
        extracted_latex: fd.get('extracted_latex') || null,
        confidence: 'high',
        reembed: true
      }})
    }});
    if (res.ok) msg.textContent = 'Saved!';
    else {{
      msg.classList.add('err');
      msg.textContent = await friendlyHttpError(res, 'Could not save changes.');
    }}
  }});
}});

async function publishVersion(id) {{
  const res = await fetch('/api/documents/' + id, {{
    method: 'PATCH',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{ is_published: true }})
  }});
  if (res.ok) window.location.href = '/ui/documents/' + id;
  else {{
    const errMsg = await friendlyHttpError(res, 'Could not publish this version.');
    acadmessAlert(errMsg, 'Publish failed');
  }}
}}

document.getElementById('publish-btn')?.addEventListener('click', async () => {{
  const res = await fetch('/api/documents/{doc.id}', {{
    method: 'PATCH',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{ is_published: {next_pub} }})
  }});
  if (res.ok) location.reload();
  else acadmessAlert(await friendlyHttpError(res, 'Could not update status.'), 'Update failed');
}});

document.getElementById('reprocess-btn')?.addEventListener('click', async () => {{
  const btn = document.getElementById('reprocess-btn');
  btn.textContent = 'Queuing...';
  const res = await fetch('/api/documents/{doc.id}/reprocess?async_mode=true', {{
    method: 'POST'
  }});
  if (res.status === 202) {{
    const job = await res.json();
    refreshBackgroundJobsBanner();
    const reload = () => location.reload();
    await pollIngestionJob(job.job_id, btn, reload, reload);
  }} else if (res.ok) location.reload();
  else {{
    btn.textContent = 'Failed';
    const errMsg = await friendlyHttpError(res, 'Could not re-process this document.');
    acadmessAlert(errMsg, 'Re-process failed');
  }}
}});

document.getElementById('delete-doc-btn')?.addEventListener('click', async () => {{
  const ok = await acadmessConfirm(
    'Delete this document version permanently?',
    {{ title: 'Delete Version', confirmLabel: 'Delete' }}
  );
  if (!ok) return;
  const res = await fetch('/api/documents/{doc.id}', {{ method: 'DELETE' }});
  if (res.ok) window.location.href = '/ui/subjects/{doc.subject_id}';
  else {{
    const errMsg = await friendlyHttpError(res, 'Could not delete this document.');
    acadmessAlert(errMsg, 'Delete failed');
  }}
}});

document.getElementById('new-version-form')?.addEventListener('submit', async (e) => {{
  e.preventDefault();
  const msg = document.getElementById('new-version-status');
  msg.classList.remove('err');
  msg.textContent = 'Uploading Draft version...';
  const fd = new FormData(e.target);
  fd.set('async_mode', 'true');
  const textOnly = fd.has('text_only');
  fd.delete('text_only');
  fd.set('parse_images', textOnly ? 'false' : 'true');
  fd.set('render_pages', textOnly ? 'false' : 'true');
  fd.set('deep_extraction', fd.has('deep_extraction') ? 'true' : 'false');
  const res = await fetch('/api/documents/{doc.id}/versions', {{ method: 'POST', body: fd }});
  if (res.status === 202) {{
    const job = await res.json();
    refreshBackgroundJobsBanner();
    await pollIngestionJob(job.job_id, msg, (done) => {{
      if (done) window.location.href = '/ui/documents/' + done.document_id;
    }});
  }} else if (res.ok) {{
    const data = await res.json();
    window.location.href = '/ui/documents/' + data.document_id;
  }} else {{
    msg.classList.add('err');
    msg.textContent = await friendlyHttpError(res, 'Could not upload new version.');
  }}
}});

const docTabs = Array.from(document.querySelectorAll('[data-doc-tab]'));
const docPanes = Array.from(document.querySelectorAll('[data-doc-pane]'));
const slideSelect = document.getElementById('slide-select');
const slideCards = Array.from(document.querySelectorAll('.slide-card'));
const slidePrevBtn = document.getElementById('slide-prev-btn');
const slideNextBtn = document.getElementById('slide-next-btn');

function setDocTab(name) {{
  docTabs.forEach((b) => {{
    const active = b.dataset.docTab === name;
    b.classList.toggle('is-active', active);
    b.setAttribute('aria-selected', String(active));
  }});
  docPanes.forEach((p) => {{
    p.hidden = p.dataset.docPane !== name;
  }});
  if (
    name !== 'slides'
    && window.location.hash
    && window.location.hash.startsWith('#page-')
    && window.history
    && window.history.replaceState
  ) {{
    window.history.replaceState(null, '', window.location.pathname + window.location.search);
  }}
}}

function showSlideNumber(num, scrollIntoView, updateHash = true) {{
  if (!slideCards.length) return;
  const pageNums = slideCards.map((c) => Number(c.dataset.pageNumber));
  let target = Number(num);
  if (!pageNums.includes(target)) target = pageNums[0];
  if (slideSelect) slideSelect.value = String(target);
  const idx = pageNums.indexOf(target);
  if (slidePrevBtn) slidePrevBtn.disabled = idx <= 0;
  if (slideNextBtn) slideNextBtn.disabled = idx < 0 || idx >= pageNums.length - 1;
  if (scrollIntoView) {{
    const el = document.getElementById('page-' + target);
    if (el) {{
      el.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
      el.classList.remove('is-jump-target');
      void el.offsetWidth;
      el.classList.add('is-jump-target');
      window.setTimeout(() => el.classList.remove('is-jump-target'), 1400);
    }}
  }}
  if (updateHash && window.history && window.history.replaceState) {{
    window.history.replaceState(null, '', '#page-' + target);
  }}
}}

function openSlideTab(pageNum) {{
  setDocTab('slides');
  window.requestAnimationFrame(() => showSlideNumber(pageNum || 1, true));
}}

docTabs.forEach((b) => b.addEventListener('click', () => setDocTab(b.dataset.docTab)));
document.querySelectorAll('[data-jump-page]').forEach((btn) => {{
  btn.addEventListener('click', () => openSlideTab(Number(btn.dataset.jumpPage || '1')));
}});
slideSelect?.addEventListener('change', () => showSlideNumber(Number(slideSelect.value), true));
slidePrevBtn?.addEventListener('click', () => {{
  const nums = slideCards.map((c) => Number(c.dataset.pageNumber));
  const idx = nums.indexOf(Number(slideSelect?.value || nums[0]));
  if (idx > 0) showSlideNumber(nums[idx - 1], true);
}});
slideNextBtn?.addEventListener('click', () => {{
  const nums = slideCards.map((c) => Number(c.dataset.pageNumber));
  const idx = nums.indexOf(Number(slideSelect?.value || nums[0]));
  if (idx >= 0 && idx < nums.length - 1) showSlideNumber(nums[idx + 1], true);
}});
let activeIndexMode = (
  document.querySelector('[data-index-mode].is-active')?.dataset.indexMode || 'all'
);
function applyTopicIndexFilter() {{
  const input = document.getElementById('topic-index-filter');
  const q = (input?.value || '').trim().toLowerCase();
  document.querySelectorAll('#book-index-list > li').forEach((li) => {{
    const btn = li.querySelector('[data-topic-text]');
    const txt = (btn?.dataset.topicText || '').toLowerCase();
    const lvl = Number(li.dataset.topicLevel || '2');
    if (q) {{
      li.hidden = !txt.includes(q);
    }} else {{
      li.hidden = activeIndexMode === 'main' && lvl !== 1;
    }}
  }});
}}
document.querySelectorAll('[data-index-mode]').forEach((btn) => {{
  btn.addEventListener('click', () => {{
    activeIndexMode = btn.dataset.indexMode || 'all';
    document.querySelectorAll('[data-index-mode]').forEach((b) => {{
      b.classList.toggle('is-active', b === btn);
    }});
    applyTopicIndexFilter();
  }});
}});
document.getElementById('topic-index-filter')?.addEventListener('input', applyTopicIndexFilter);
document.addEventListener('keydown', (e) => {{
  const activePane = docPanes.find((p) => !p.hidden);
  if (!activePane || activePane.dataset.docPane !== 'slides') return;
  const tag = (e.target && e.target.tagName || '').toLowerCase();
  if (['input', 'textarea', 'select'].includes(tag)) return;
  if (e.key === 'ArrowLeft') slidePrevBtn?.click();
  if (e.key === 'ArrowRight') slideNextBtn?.click();
}});
if (window.location.hash && window.location.hash.startsWith('#page-')) {{
  const hNum = Number(window.location.hash.replace('#page-', ''));
  if (!Number.isNaN(hNum) && hNum > 0) openSlideTab(hNum);
}} else if (slideCards.length) {{
  showSlideNumber(Number(slideCards[0].dataset.pageNumber), false, false);
}}"""

    html_doc = render_app_shell(
        ctx,
        title=doc.title,
        active_nav="library",
        body_html=body_html,
        quota=snap.quota,
        units_map=snap.units_map,
        doc_versions=snap.doc_versions,
        subject_options_html=snap.subject_options_html,
        default_uni=snap.default_uni,
        uni_readonly=snap.uni_readonly,
        extra_script=inspector_js,
    )
    return HTMLResponse(content=html_doc)
