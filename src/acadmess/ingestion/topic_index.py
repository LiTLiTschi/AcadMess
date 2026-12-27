"""Local, zero-LLM topic index extractor for lecture decks, notes, and textbooks."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

TOPICS_VERSION = 2
BOOK_PAGE_THRESHOLD = 80
MAX_STORED_TOPICS = 200
DEFAULT_COURSE_OUTLINE_CHAR_BUDGET = 22000

_PAGE_NUM_RE = re.compile(r"^\s*(?:page|slide)?\s*\d+\s*(?:(?:/|of)\s*\d+)?\s*$", re.IGNORECASE)
_MD_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
_LEADING_NUM_RE = re.compile(r"^\s*(?:\d{1,2}[.)]\s+|step\s+\d+\s*[:\-–—]\s*)", re.IGNORECASE)
_TRAILING_PUNCT_RE = re.compile(r"[\s\-–—:;•|]+$")
_LEADING_BULLET_RE = re.compile(r"^\s*[▶•▪◦►]\s*|^\s*[\-*]\s+")
_SKIP_WHOLE_PAGE_HEADERS = {
    "copyright",
    "copyright information and license",
    "license",
    "acknowledgements",
    "acknowledgments",
    "references",
    "bibliography",
    "table of contents",
    "contents",
    "agenda",
    "thank you",
    "thanks",
    "q&a",
    "questions",
}
_CONT_SUFFIX_RE = re.compile(
    r"\s*(?:\(\s*(?:\d+\s*/\s*\d+|part\s+\d+|cont\.?|continued)\s*\)"
    r"|[-–—]\s*(?:part\s+\d+|cont\.?|continued))\s*$",
    re.IGNORECASE,
)
_CHAPTER_RE = re.compile(
    r"^\s*(?:chapter|part|unit|module)\s+(?:\d+|[ivxlcdm]+)(?:\s*[:.\-–—]\s*.*|\s*)$",
    re.IGNORECASE,
)
_STANDALONE_NUM_LABEL_RE = re.compile(
    r"^\s*(?:module|lecture|lec|unit|part|week|session|example|exercise|slide|step|paper|fig(?:ure)?)"
    r"[\s_\-#]*\d+(?:\s*(?:and|&|-)\s*\d+)?\s*$",
    re.IGNORECASE,
)
_AUTHOR_FOOTER_RE = re.compile(
    r"\b(?:dr|prof)\.\s+[A-Z]|\b[A-Z]{2,5}\s*\d{3,4}\b.*\b(?:dr|prof)\.",
    re.IGNORECASE,
)
_DANGLING_TAIL_WORD_RE = re.compile(
    r"\s+(?:of|and|or|for|the|in|on|at|to|with|by|from|via)\s*$",
    re.IGNORECASE,
)
_URL_OR_EMAIL_RE = re.compile(r"(?:https?://|www\.|@[\w.-]+\.\w+)", re.IGNORECASE)
_DATE_ONLY_RE = re.compile(
    r"^\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}\s*$"
    r"|^\s*\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\s*$",
    re.IGNORECASE,
)
_EMOJI_RE = re.compile(
    "["
    "\U0001f300-\U0001faff"
    "\U00002600-\U000027bf"
    "\U0001f1e0-\U0001f1ff"
    "\ufe0f"
    "]+",
    flags=re.UNICODE,
)
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9+\-]{2,}")

_BOILERPLATE_EXACT = {
    "overview",
    "agenda",
    "outline",
    "table of contents",
    "contents",
    "learning objectives",
    "objectives",
    "course objectives",
    "summary",
    "recap",
    "conclusion",
    "conclusions",
    "key takeaways",
    "takeaways",
    "references",
    "bibliography",
    "acknowledgements",
    "acknowledgments",
    "copyright",
    "copyright information and license",
    "license",
    "thank you",
    "thanks",
    "questions",
    "q&a",
    "qa",
    "worked example",
    "example",
    "exercise",
    "demo",
    "demonstration",
    "results",
    "final result",
    "introduction",
    "intro",
    "appendix",
    "review",
    "quiz",
    "practice",
    "homework",
    "assignment",
    "end",
    "digital",
    "max",
    "min",
    "note",
    "notes",
    "approach",
    "approaches",
    "dataset",
    "datasets",
    "evaluation",
    "evaluations",
}

_BOILERPLATE_CONTAINS = (
    "copyright information",
    "creative commons",
    "all rights reserved",
    "licensed under",
    "faculty of science",
    "department of ",
    "university of ",
    "school of ",
)

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have", "has",
    "had", "not", "but", "can", "will", "into", "their", "them", "they", "then", "than", "when",
    "where", "what", "which", "while", "who", "how", "why", "also", "more", "most", "some",
    "such", "only", "used", "use", "using", "each", "both", "between", "over", "under", "after",
    "before", "about", "there", "these", "those", "its", "our", "your", "one", "two", "three",
    "may", "might", "could", "would", "should", "given", "based", "value", "values", "case",
    "example", "slide", "page", "figure", "table", "section", "chapter", "lecture", "module",
    "let", "see", "like", "make", "made", "take", "well", "very", "much", "many", "new",
    "first", "second", "third", "following", "above", "below", "here", "does", "did", "done",
    "been", "being", "other", "same", "different", "possible", "number", "time", "data",
    "set", "way", "part", "form", "show", "shown", "called", "known", "since", "because",
    "therefore", "however", "thus", "hence", "find", "need", "want", "good", "best", "high",
    "low", "all", "any", "per", "via", "etc",
}


def _norm_alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def clean_header(raw: str) -> str:
    """Normalize a raw slide or section header into readable display text."""
    text = raw.replace("\r", " ").replace("\n", " ").strip()
    text = _EMOJI_RE.sub("", text)
    text = re.sub(r"^#{1,6}\s+", "", text)
    text = _LEADING_BULLET_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    # Keep "Chapter 3: ..." / "Unit 2: ..." intact; strip simple "1. " / "Step 1: " prefixes.
    if not _CHAPTER_RE.match(text):
        text = _LEADING_NUM_RE.sub("", text).strip()
    text = _TRAILING_PUNCT_RE.sub("", text).strip()
    return text


def normalize_topic_key(text: str) -> str:
    """Build a collision-tolerant grouping key (handles spacing & Part/cont. suffixes)."""
    stripped = _CONT_SUFFIX_RE.sub("", text.strip())
    stripped = _TRAILING_PUNCT_RE.sub("", stripped)
    return _norm_alnum(stripped)


def _strip_continuation_display(text: str) -> str:
    return _TRAILING_PUNCT_RE.sub("", _CONT_SUFFIX_RE.sub("", text.strip())).strip()


def is_junk_header(
    raw: str,
    *,
    cleaned: str | None = None,
    doc_title: str = "",
    filename_stem: str = "",
) -> bool:
    """Return True when a candidate header is boilerplate, metadata, or a page number."""
    raw_stripped = raw.strip()
    if not raw_stripped:
        return True
    if _PAGE_NUM_RE.match(raw_stripped):
        return True
    if "…" in raw_stripped and len(raw_stripped) < 10:
        return True
    if _URL_OR_EMAIL_RE.search(raw_stripped) or _DATE_ONLY_RE.match(raw_stripped):
        return True
    if "©" in raw_stripped:
        return True
    raw_low = raw_stripped.lower()
    if any(phrase in raw_low for phrase in _BOILERPLATE_CONTAINS):
        return True

    text = cleaned if cleaned is not None else clean_header(raw_stripped)
    if len(text) < 4 or len(text) > 95:
        return True
    if sum(1 for ch in text if ch.isalpha()) < 3:
        return True
    if _PAGE_NUM_RE.match(text) or _STANDALONE_NUM_LABEL_RE.match(text):
        return True
    if _AUTHOR_FOOTER_RE.search(text):
        return True
    if _DANGLING_TAIL_WORD_RE.search(text):
        return True
    # Drop short lowercase sentence-wrap fragments like "videos." or "pixels,"
    if text[0].islower() and len(text.split()) <= 2 and text.endswith((".", ",")):
        return True
    # Drop dangling fragments whose original line ended with a separator like "Results -"
    # if the remaining stem itself is boilerplate or very short.
    low = text.lower()
    if low in _BOILERPLATE_EXACT:
        return True
    if re.match(r"^(?:demonstration|final result|example|exercise)\b[\s\-–—:]*$", low):
        return True
    if re.match(r"^(?:demonstration|worked example)\s*[-–—:]\s*(?:final result|step\s*\d+)", low):
        return True
    # Filter exact filename/doc-title echo slides unless the doc has chapter markers.
    key = _norm_alnum(text)
    if not key or len(key) < 4:
        return True
    if doc_title and key == _norm_alnum(doc_title):
        return True
    if filename_stem and key == _norm_alnum(filename_stem):
        return True
    return False


def _extract_page_candidates(
    page: Any,
    *,
    doc_title: str,
    filename_stem: str,
    scan_all_md_headings: bool = False,
) -> list[tuple[str, int | None]]:
    """Extract clean (header, md_level) candidate(s) for a single page."""
    clean_md = getattr(page, "clean_markdown", None) or ""
    raw_text = getattr(page, "raw_text", None) or ""
    md_headings: list[tuple[str, int]] = []
    for line in clean_md.splitlines():
        m = _MD_HEADING_RE.match(line.strip())
        if m:
            md_headings.append((m.group(2).strip(), len(m.group(1))))

    if scan_all_md_headings and len(md_headings) > 1:
        multi: list[tuple[str, int | None]] = []
        for h_raw, lvl in md_headings:
            h_clean = clean_header(h_raw)
            if not is_junk_header(
                h_raw, cleaned=h_clean, doc_title=doc_title, filename_stem=filename_stem
            ):
                multi.append((h_clean, lvl))
        if multi:
            return multi

    slide_title = getattr(page, "slide_title", None) or ""
    if slide_title:
        st_clean = clean_header(slide_title)
        if not is_junk_header(
            slide_title, cleaned=st_clean, doc_title=doc_title, filename_stem=filename_stem
        ):
            st_key = _norm_alnum(st_clean)
            matched_lvl = next(
                (lvl for h_raw, lvl in md_headings if _norm_alnum(clean_header(h_raw)) == st_key),
                None,
            )
            return [(st_clean, matched_lvl)]

    section_heading = getattr(page, "section_heading", None) or ""
    if section_heading:
        sh_clean = clean_header(section_heading)
        if not is_junk_header(
            section_heading, cleaned=sh_clean, doc_title=doc_title, filename_stem=filename_stem
        ):
            return [(sh_clean, None)]

    for h_raw, lvl in md_headings:
        h_clean = clean_header(h_raw)
        if not is_junk_header(
            h_raw, cleaned=h_clean, doc_title=doc_title, filename_stem=filename_stem
        ):
            return [(h_clean, lvl)]

    # Fallback: scan the first 6 non-empty body lines (skips PDF "1 / 41" header badges).
    source = clean_md or raw_text
    checked = 0
    for raw_line in source.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        checked += 1
        if checked > 6:
            break
        if _PAGE_NUM_RE.match(line):
            continue
        cand_clean = clean_header(line)
        cand_low = cand_clean.lower()
        # If the slide's own heading announces boilerplate (copyright/refs/acknowledgements),
        # skip the whole page so we don't grab a citation or license body line below it.
        if (
            cand_low in _SKIP_WHOLE_PAGE_HEADERS
            or any(p in line.lower() for p in ("copyright information", "creative commons"))
        ):
            return []
        if _LEADING_BULLET_RE.match(line):
            continue
        if len(line) > 90:
            continue
        if is_junk_header(
            line, cleaned=cand_clean, doc_title=doc_title, filename_stem=filename_stem
        ):
            continue
        return [(cand_clean, None)]

    return []


def format_page_ranges(page_numbers: list[int]) -> str:
    """Format sorted page numbers as compact ranges, e.g. 'pp. 10–12, 18'."""
    nums = sorted(set(page_numbers))
    if not nums:
        return ""
    if len(nums) == 1:
        return f"p. {nums[0]}"
    spans: list[tuple[int, int]] = []
    start = end = nums[0]
    for n in nums[1:]:
        if n == end + 1:
            end = n
        else:
            spans.append((start, end))
            start = end = n
    spans.append((start, end))
    if len(spans) <= 3:
        parts = [f"{a}" if a == b else f"{a}–{b}" for a, b in spans]
        return "pp. " + ", ".join(parts)
    return f"pp. {nums[0]}–{nums[-1]} ({len(nums)}p)"


def _storage_cap(total_pages: int) -> int:
    _ = total_pages
    return MAX_STORED_TOPICS


def _topics_from_pdf_toc(
    pdf_toc: list[dict[str, Any]],
    pages_by_num: dict[int, Any],
    total_pages: int,
    *,
    doc_title: str,
    filename_stem: str,
) -> list[dict[str, Any]]:
    """Build level-1/level-2 topic entries directly from embedded PDF bookmarks."""
    cleaned_entries: list[tuple[int, str, int]] = []
    for raw in pdf_toc[:MAX_STORED_TOPICS]:
        if not isinstance(raw, dict):
            continue
        title_raw = str(raw.get("title") or "").strip()
        p_start = int(raw.get("page") or 0)
        lvl = max(1, int(raw.get("level") or 1))
        if p_start < 1 or p_start > max(total_pages, p_start):
            continue
        t_clean = clean_header(title_raw)
        if is_junk_header(
            title_raw, cleaned=t_clean, doc_title=doc_title, filename_stem=filename_stem
        ):
            continue
        cleaned_entries.append((lvl, t_clean, p_start))

    if len(cleaned_entries) < 2:
        return []

    out: list[dict[str, Any]] = []
    for idx, (lvl, t_clean, p_start) in enumerate(cleaned_entries):
        # End at page before next entry of same or higher level (or doc end).
        p_end = total_pages
        for next_lvl, _next_title, next_start in cleaned_entries[idx + 1 :]:
            if next_lvl <= lvl and next_start > p_start:
                p_end = min(total_pages, next_start - 1)
                break
        p_nums = list(range(p_start, max(p_start, p_end) + 1))
        flags: list[str] = []
        if any(bool(getattr(pages_by_num.get(n), "has_equations", False)) for n in p_nums):
            flags.append("eq")
        if any(bool(getattr(pages_by_num.get(n), "has_tables", False)) for n in p_nums):
            flags.append("tab")
        if any(bool(getattr(pages_by_num.get(n), "has_visuals", False)) for n in p_nums):
            flags.append("vis")
        out.append(
            {
                "title": t_clean,
                "pages": format_page_ranges(p_nums),
                "first_page": p_start,
                "page_count": len(p_nums),
                "level": 1 if lvl == 1 else 2,
                "flags": flags,
            }
        )
    return out


def _extract_keyword_topics(pages: list[Any], limit: int = 6) -> list[dict[str, Any]]:
    """Fallback for scanned/headerless docs using local bigram/unigram frequency."""
    doc_freq: Counter[str] = Counter()
    term_pages: dict[str, list[int]] = {}
    display_form: dict[str, str] = {}

    for p in pages:
        p_num = int(getattr(p, "page_number", 0) or 0)
        text = f"{getattr(p, 'clean_markdown', '') or ''} {getattr(p, 'raw_text', '') or ''}"
        words = [w for w in _WORD_RE.findall(text) if w.lower() not in _STOPWORDS and len(w) >= 3]
        seen_on_page: set[str] = set()
        for w in words:
            k = w.lower()
            if k not in seen_on_page:
                seen_on_page.add(k)
                doc_freq[k] += 1
                term_pages.setdefault(k, []).append(p_num)
                display_form.setdefault(k, w if w.isupper() else w.title())
        for a, b in zip(words, words[1:], strict=False):
            bi_k = f"{a.lower()} {b.lower()}"
            if bi_k not in seen_on_page:
                seen_on_page.add(bi_k)
                doc_freq[bi_k] += 1
                term_pages.setdefault(bi_k, []).append(p_num)
                display_form.setdefault(bi_k, f"{a.title()} {b.title()}")

    candidates = [(term, cnt) for term, cnt in doc_freq.items() if cnt >= 2]
    # Prefer informative bigrams slightly over bare unigrams.
    candidates.sort(key=lambda item: (item[1] * (1.3 if " " in item[0] else 1.0)), reverse=True)
    picked: list[dict[str, Any]] = []
    used_tokens: set[str] = set()
    for term, _cnt in candidates:
        tokens = set(term.split())
        if len(tokens) == 1 and tokens.issubset(used_tokens):
            continue
        p_nums = sorted(set(term_pages.get(term, [])))
        if not p_nums:
            continue
        used_tokens.update(tokens)
        picked.append(
            {
                "title": display_form[term],
                "pages": format_page_ranges(p_nums),
                "first_page": p_nums[0],
                "page_count": len(p_nums),
                "level": 2,
                "flags": [],
            }
        )
        if len(picked) >= limit:
            break
    picked.sort(key=lambda t: int(t["first_page"]))
    return picked


def extract_document_topics(
    pages: list[Any],
    *,
    chunk_types_by_page: dict[int, set[str]] | None = None,
    doc_title: str = "",
    source_filename: str = "",
    pdf_toc: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Extract all clean unique topics, tagging Main (level 1) vs Sub (level 2)."""
    ordered_pages = sorted(pages, key=lambda p: int(getattr(p, "page_number", 0) or 0))
    total_pages = len(ordered_pages)
    if total_pages == 0:
        return []

    filename_stem = Path(source_filename).stem if source_filename else ""
    if pdf_toc:
        pages_by_num = {int(getattr(p, "page_number", 0) or 0): p for p in ordered_pages}
        toc_topics = _topics_from_pdf_toc(
            pdf_toc,
            pages_by_num,
            max(total_pages, max(pages_by_num.keys(), default=total_pages)),
            doc_title=doc_title,
            filename_stem=filename_stem,
        )
        if toc_topics:
            return toc_topics

    is_book = total_pages > BOOK_PAGE_THRESHOLD

    groups: dict[str, dict[str, Any]] = {}
    has_h1 = False
    has_h2_plus = False
    page_texts_low: list[str] = []

    for p in ordered_pages:
        p_num = int(getattr(p, "page_number", 0) or 0)
        body_full = (
            f"{getattr(p, 'clean_markdown', '') or ''} {getattr(p, 'raw_text', '') or ''}"
        ).strip()
        body_low = body_full.lower()
        body_word_count = len(body_full.split())
        page_texts_low.append(body_low)
        cands = _extract_page_candidates(
            p,
            doc_title=doc_title,
            filename_stem=filename_stem,
            scan_all_md_headings=is_book,
        )
        has_eq = bool(getattr(p, "has_equations", False))
        has_tab = bool(getattr(p, "has_tables", False))
        has_vis = bool(getattr(p, "has_visuals", False))
        c_types = (chunk_types_by_page or {}).get(p_num, set())
        rich_chunk = bool(c_types & {"definition", "example", "equation"})

        for header, md_lvl in cands:
            if md_lvl == 1:
                has_h1 = True
            elif md_lvl is not None and md_lvl >= 2:
                has_h2_plus = True
            key = normalize_topic_key(header)
            if not key or len(key) < 4:
                continue
            disp = _strip_continuation_display(header)
            extra_words = max(0, body_word_count - len(disp.split()) * 2)
            is_divider = len(disp) >= 6 and extra_words <= 15 and not has_tab and not has_eq
            entry = groups.get(key)
            if entry is None:
                entry = {
                    "title": disp,
                    "page_numbers": [],
                    "md_level": md_lvl,
                    "has_eq": False,
                    "has_tab": False,
                    "has_vis": False,
                    "rich_chunk": False,
                    "is_divider": False,
                }
                groups[key] = entry
            elif md_lvl is not None and (entry["md_level"] is None or md_lvl < entry["md_level"]):
                entry["md_level"] = md_lvl
            entry["page_numbers"].append(p_num)
            entry["has_eq"] = entry["has_eq"] or has_eq
            entry["has_tab"] = entry["has_tab"] or has_tab
            entry["has_vis"] = entry["has_vis"] or has_vis
            entry["rich_chunk"] = entry["rich_chunk"] or rich_chunk
            entry["is_divider"] = entry["is_divider"] or is_divider

    if not groups:
        return _extract_keyword_topics(ordered_pages, limit=6)

    scored: list[tuple[float, dict[str, Any]]] = []
    multi_level_md = has_h1 and has_h2_plus
    # Skip expensive body-mention scan on very large textbooks.
    check_mentions = total_pages <= 120

    for entry in groups.values():
        p_nums = sorted(set(entry["page_numbers"]))
        p_count = len(p_nums)
        title = str(entry["title"])
        title_low = title.lower()
        is_chapter = bool(_CHAPTER_RE.match(title))
        is_l1 = (
            is_chapter
            or (multi_level_md and entry["md_level"] == 1)
            or (is_book and p_count >= 10)
            or (not is_book and (p_count >= 2 or bool(entry["is_divider"])))
        )

        score = 3.0 * min(p_count, 5)
        if is_chapter:
            score += 4.0
        if entry["is_divider"]:
            score += 2.0
        if entry["has_eq"]:
            score += 1.5
        if entry["has_tab"] or entry["has_vis"]:
            score += 1.2
        if entry["rich_chunk"]:
            score += 1.5
        if check_mentions and len(title_low) >= 6:
            mentions = sum(1 for txt in page_texts_low if title_low in txt)
            other_mentions = max(0, mentions - p_count)
            score += 0.4 * min(other_mentions, 4)
        if title.endswith("?") and (
            title_low.startswith("why ") or title_low.startswith("how ")
        ):
            score -= 1.0
        if len(title) < 6 and p_count == 1:
            score -= 1.5

        flags: list[str] = []
        if entry["has_eq"]:
            flags.append("eq")
        if entry["has_tab"]:
            flags.append("tab")
        if entry["has_vis"]:
            flags.append("vis")

        record: dict[str, Any] = {
            "title": title,
            "pages": format_page_ranges(p_nums),
            "first_page": p_nums[0],
            "page_count": p_count,
            "level": 1 if is_l1 else 2,
            "flags": flags,
        }
        scored.append((score, record))

    # Store ALL clean unique topics (up to MAX_STORED_TOPICS) so nothing is ever lost.
    cap = _storage_cap(total_pages)
    level1 = [item for item in scored if item[1]["level"] == 1]
    level2 = [item for item in scored if item[1]["level"] == 2]
    level1.sort(key=lambda item: item[0], reverse=True)
    level2.sort(key=lambda item: item[0], reverse=True)

    # Ensure every doc has a useful Main set without drowning the Main view.
    min_main = min(5, len(scored))
    max_main = min(max(6, len(scored) // 3), 14) if not is_book else cap
    if len(level1) < min_main and level2:
        promote_n = min_main - len(level1)
        for _score, rec in level2[:promote_n]:
            rec["level"] = 1
        level1 = [item for item in scored if item[1]["level"] == 1]
        level2 = [item for item in scored if item[1]["level"] == 2]
        level1.sort(key=lambda item: item[0], reverse=True)
        level2.sort(key=lambda item: item[0], reverse=True)
    elif not is_book and len(level1) > max_main:
        # Keep only the strongest Main highlights; demote extras to level 2 (still stored!).
        for _score, rec in level1[max_main:]:
            rec["level"] = 2
        level1 = [item for item in scored if item[1]["level"] == 1]
        level2 = [item for item in scored if item[1]["level"] == 2]
        level1.sort(key=lambda item: item[0], reverse=True)
        level2.sort(key=lambda item: item[0], reverse=True)

    selected_pairs = level1[:cap]
    remaining = cap - len(selected_pairs)
    if remaining > 0:
        selected_pairs.extend(level2[:remaining])

    selected = [rec for _score, rec in selected_pairs]
    if len(selected) < 2 and total_pages >= 5:
        kw_topics = _extract_keyword_topics(ordered_pages, limit=6)
        existing_keys = {normalize_topic_key(t["title"]) for t in selected}
        for kw in kw_topics:
            if normalize_topic_key(kw["title"]) not in existing_keys:
                kw["level"] = 1
                selected.append(kw)
                if len(selected) >= cap:
                    break

    selected.sort(key=lambda rec: (int(rec["first_page"]), str(rec["title"]).lower()))
    return selected


def format_topic_line(entry: dict[str, Any]) -> str:
    """Format a single topic record concisely for LLM context."""
    title = str(entry.get("title") or "").strip()
    pages = str(entry.get("pages") or "").strip()
    flags = entry.get("flags") or []
    parts = [title]
    if pages:
        parts.append(f"({pages})")
    if flags:
        parts.append("[" + ",".join(str(f) for f in flags) + "]")
    return " ".join(parts)


def get_or_compute_document_topics(doc: Any) -> list[dict[str, Any]]:
    """Return cached topics from metadata_json, else compute read-only in memory."""
    meta = getattr(doc, "metadata_json", None)
    if isinstance(meta, dict) and meta.get("topics_version") == TOPICS_VERSION:
        cached = meta.get("topics")
        if isinstance(cached, list):
            return cached
    pages = list(getattr(doc, "pages", None) or [])
    pdf_toc = meta.get("pdf_toc") if isinstance(meta, dict) else None
    return extract_document_topics(
        pages,
        doc_title=getattr(doc, "title", "") or "",
        source_filename=getattr(doc, "source_filename", "") or "",
        pdf_toc=pdf_toc if isinstance(pdf_toc, list) else None,
    )


def select_topics_for_course_view(
    entries: list[dict[str, Any]],
    *,
    total_pages: int,
    char_limit: int,
) -> tuple[list[str], int]:
    """Select compact topic strings for course outline view within char_limit.

    Sends all clean headings when they fit inside char_limit (zero dropped exam topics);
    otherwise collapses to Main / level-1 entries first and reports hidden count.
    """
    if not entries:
        return [], 0
    is_book = total_pages > BOOK_PAGE_THRESHOLD
    if not is_book:
        all_lines = [format_topic_line(e) for e in entries]
        all_cost = sum(len(ln) + 6 for ln in all_lines)
        if all_cost <= char_limit:
            return all_lines, 0

    l1 = [e for e in entries if e.get("level") == 1]
    preferred = l1 if l1 else entries

    lines: list[str] = []
    used = 0
    for entry in preferred:
        line = format_topic_line(entry)
        cost = len(line) + 6  # JSON quote/comma overhead
        if lines and used + cost > char_limit:
            break
        lines.append(line)
        used += cost
    hidden = max(0, len(entries) - len(lines))
    return lines, hidden
