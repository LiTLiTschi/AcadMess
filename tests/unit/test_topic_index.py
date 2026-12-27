"""Unit tests for local, zero-LLM topic index extraction and compact formatting."""

from types import SimpleNamespace

from acadmess.ingestion.topic_index import (
    extract_document_topics,
    format_page_ranges,
    format_topic_line,
    select_topics_for_course_view,
)


def _page(
    num: int,
    *,
    title: str | None = None,
    heading: str | None = None,
    md: str = "",
    raw: str = "",
    eq: bool = False,
    tab: bool = False,
    vis: bool = False,
) -> SimpleNamespace:
    return SimpleNamespace(
        page_number=num,
        slide_title=title,
        section_heading=heading,
        clean_markdown=md,
        raw_text=raw,
        has_equations=eq,
        has_tables=tab,
        has_visuals=vis,
    )


def test_filters_page_number_and_boilerplate_titles_from_real_pdf_patterns() -> None:
    pages = [
        _page(
            1,
            title="1 / 41",
            heading="1 / 41",
            raw=(
                "1 / 41\nComputer Vision Notes\n"
                "Action Recognition (Early Approaches)\nFaculty of Science\nSeptember 12, 2025"
            ),
        ),
        _page(2, title="2 / 41", heading="2 / 41", raw="2 / 41"),
        _page(
            3,
            title="3 / 41",
            raw="3 / 41\nCopyright information and license\n© Faisal Z. Qureshi\nCreative Commons",
        ),
        _page(
            4,
            title="4 / 41",
            raw="4 / 41\nAcknowledgements\n▶ Rohit G., Blog",
        ),
        _page(
            5,
            title="5 / 41",
            raw="5 / 41\nAction Recognition Applications\n▶ Surveillance footage",
            vis=True,
        ),
        _page(
            6,
            title="Optical Flow Features",
            raw="Optical Flow Features\nDense trajectory computation",
            eq=True,
        ),
        _page(7, title="Results -", raw="Results -\nTable"),
        _page(8, title="Example 2", raw="Example 2\nWalkthrough"),
        _page(9, title="Thank You", raw="Thank You"),
        _page(10, title="# Exercise", raw="# Exercise\nTry this"),
        _page(11, title="10^15", raw="10^15"),
        _page(12, title="GNR401 Dr. A. Bhattacharya", raw="GNR401 Dr. A. Bhattacharya"),
        _page(13, title="Advantages/Disadvantages of", raw="Advantages/Disadvantages of"),
        _page(14, title="Paper 1", raw="Paper 1"),
        _page(15, title="videos.", raw="videos."),
    ]
    topics = extract_document_topics(
        pages,
        doc_title="Action Recognition",
        source_filename="Action Recognition.pdf",
    )
    titles = [t["title"] for t in topics]
    assert "Action Recognition Applications" in titles
    assert "Optical Flow Features" in titles
    for bad in (
        "1 / 41",
        "2 / 41",
        "Copyright information and license",
        "Acknowledgements",
        "Results",
        "Example 2",
        "Thank You",
        "Exercise",
        "10^15",
        "GNR401 Dr. A. Bhattacharya",
        "Advantages/Disadvantages of",
        "Paper 1",
        "videos.",
    ):
        assert bad not in titles


def test_merges_repeated_and_spaced_titles_and_strips_numbers_and_emojis() -> None:
    pages = [
        _page(1, title="1. What is Alpha-Beta Pruning?", eq=True),
        _page(2, title="Probabilistic Reasoning 🎲", vis=True),
        _page(10, title="Thejoint probabilitydistribution"),
        _page(11, title="The joint probability distribution"),
        _page(12, title="Thejoint probabilitydistribution (part 2)", eq=True),
        _page(13, title="Hidden Markov Models (1/2)"),
        _page(14, title="Hidden Markov Models (2/2)", eq=True),
    ]
    topics = extract_document_topics(pages, doc_title="Lecture 2")
    by_title = {t["title"]: t for t in topics}
    assert "What is Alpha-Beta Pruning?" in by_title
    assert "Probabilistic Reasoning" in by_title
    assert "🎲" not in " ".join(by_title)
    assert by_title["Thejoint probabilitydistribution"]["pages"] == "pp. 10–12"
    assert by_title["Hidden Markov Models"]["pages"] == "pp. 13–14"
    assert (
        format_topic_line(by_title["Hidden Markov Models"])
        == "Hidden Markov Models (pp. 13–14) [eq]"
    )


def test_blank_pdf_falls_back_to_keyword_topics() -> None:
    pages = [
        _page(
            i,
            title="",
            raw="Bayesian Network inference probability distribution variable elimination graph",
        )
        for i in range(1, 6)
    ]
    topics = extract_document_topics(pages, doc_title="Scanned Notes")
    assert len(topics) >= 2
    assert all(t["title"] for t in topics)


def test_book_separates_chapters_from_subtopics_and_respects_budget() -> None:
    pages = []
    p_num = 1
    for ch in range(1, 16):
        pages.append(
            _page(
                p_num,
                title=f"Chapter {ch}: Core AI Topic {ch}",
                md=f"# Chapter {ch}: Core AI Topic {ch}",
            )
        )
        p_num += 1
        for sec in range(1, 6):
            pages.append(
                _page(
                    p_num,
                    title=f"{ch}.{sec} Subtopic Details {ch}-{sec}",
                    md=f"## {ch}.{sec} Subtopic Details {ch}-{sec}",
                    eq=(sec == 2),
                )
            )
            p_num += 1
    # 15 * 6 = 90 pages (> BOOK_PAGE_THRESHOLD=80)
    topics = extract_document_topics(pages, doc_title="AI Textbook")
    l1 = [t for t in topics if t["level"] == 1]
    l2 = [t for t in topics if t["level"] == 2]
    assert len(l1) == 15
    assert len(l2) > 0
    assert len(topics) <= 120

    course_lines, hidden = select_topics_for_course_view(
        topics, total_pages=len(pages), char_limit=1200
    )
    assert all("Chapter " in ln for ln in course_lines)
    assert hidden == len(topics) - len(course_lines)
    assert format_page_ranges([1, 2, 3, 7, 9, 10]) == "pp. 1–3, 7, 9–10"


def test_pdf_toc_bookmarks_produce_two_level_topics() -> None:
    pages = [_page(i, title=f"Slide {i}") for i in range(1, 21)]
    pdf_toc = [
        {"level": 1, "title": "Search Algorithms", "page": 1},
        {"level": 2, "title": "Breadth-First Search", "page": 3},
        {"level": 2, "title": "A* Heuristic Search", "page": 7},
        {"level": 1, "title": "Adversarial Games", "page": 12},
        {"level": 2, "title": "Alpha-Beta Pruning", "page": 15},
    ]
    topics = extract_document_topics(pages, doc_title="AI Notes", pdf_toc=pdf_toc)
    assert len(topics) == 5
    assert [t["title"] for t in topics if t["level"] == 1] == [
        "Search Algorithms",
        "Adversarial Games",
    ]
    assert topics[0]["pages"] == "pp. 1–11"
    assert topics[1]["pages"] == "pp. 3–6"
    assert topics[4]["pages"] == "pp. 15–20"


def test_keeps_all_unique_topics_instead_of_dropping_single_slide_concepts() -> None:
    pages = [_page(i, title=f"Concept Topic {i}", raw="Long body " * 20) for i in range(1, 25)]
    topics = extract_document_topics(pages, doc_title="Full Deck")
    assert len(topics) == 24
    main_topics = [t for t in topics if t["level"] == 1]
    assert 4 <= len(main_topics) <= 10
