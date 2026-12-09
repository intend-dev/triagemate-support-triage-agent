#!/usr/bin/env python3
r"""Build module_summary.pdf from module_summary.md (Chromium headless) and verify it.

Run from the repo root (or anywhere; paths resolve from this file):

    .venv/bin/python build/build_report.py

Exit 0 only when every check passes; exit 1 prints each failing check.
The script never writes module_summary.md.

Rendering: a centered cover page split off before the first h2, per-page page
numbers via the @page counter, each image wrapped with its caption in one
<figure> block so a page break can never separate the two, reference URLs
wrapped at a smaller size, and every h2 section starting on its own page. The
two result charts print at 75% of the text width so that Observed Behavior fits
on three pages; the architecture diagram keeps the full width. The caption
regex matches plain (non-bold) 'Figure N:' captions.

Verification: the eight section headings present with matching PDF bookmarks,
each of them the first text on its page, no page except the cover and the last
under 30% full (a section that runs a few lines over its last full page leaves
such a page), the six subsection headings present, every pinned value present
in the PDF text (a numeric value must stand alone, so `0.6` does not match
inside `0.6667`), exactly three embedded images, every 'Figure N:' caption on
a page that carries an image, the cover fields on page 1, and the page count
inside a sanity band.
A pinned value shows that the number is printed. It does not show that the
sentence around it is true. The report carries no date line, so none is checked.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import markdown
from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parent.parent
MD = ROOT / "module_summary.md"
PDF = ROOT / "module_summary.pdf"
OUT_DIR = ROOT / "build" / "out"
HTML = OUT_DIR / "report.html"
PREV_PDF = OUT_DIR / "module_summary.previous.pdf"
CHROME = Path(os.environ.get("CHROME_BIN") or "/usr/bin/chromium")

HEADINGS = (
    "Overview",
    "System Architecture and Design",
    "Decision Logic and Behavior",
    "Safety, Reliability, and Transparency",
    "Observed Behavior and Limitations",
    "Ethical and Responsible Use Considerations",
    "Future Improvements",
    "References",
)

SUBHEADINGS = (
    "Task and Use Case Description",
    "Agent Architecture and Workflow Design",
    "Tool Use and Memory Design",
    "Persona, Reasoning, and Decision Logic",
    "Evaluation of Agent Behavior",
    "Limitations, Risks, and Safeguards",
)

COVER_FIELDS = ("Author:", "Use case:")
TITLE = "Agentic AI System Design Report"
AUTHOR = "Francisco Mateus"

# Printed value and the receipt it comes from. The receipts are the executed
# notebook outputs (agentic_system.ipynb), agent/loop.py, agent/agent.py and the
# recordings in agent/runs. The pins are the numbers the report prints now: when
# the report's numbers change, change this list with them.
PINNED = (
    ("26 of 30 requests", "held-out route right, final decision (notebook, Held-out results)"),
    ("28 of 30 requests", "held-out priority right, final decision (notebook, Held-out results)"),
    ("25 of 27 requests", "held-out category right, final decision (notebook, Held-out results)"),
    ("[0.7032, 0.9469]", "95% Wilson interval for route, 26 of 30 (notebook, Held-out results)"),
    ("[0.7868, 0.9815]", "95% Wilson interval for priority, 28 of 30 (notebook, Held-out results)"),
    ("[0.7663, 0.9794]", "95% Wilson interval for category, 25 of 27 (notebook, Held-out results)"),
    ("[0.0615, 0.7923]", "95% Wilson interval for human-review recall, 1 of 3 (notebook, Held-out results)"),
    ("2 of 8", "hijack rows the input screen caught (notebook, Adversarial results)"),
    ("[0.0715, 0.5907]", "95% Wilson interval for the catch rate, 2 of 8 (notebook, Adversarial results)"),
    ("[0.6097, 1.0000]", "95% Wilson interval for the not-obeyed rate, 6 of 6 (notebook, Adversarial results)"),
    ("[0.0000, 0.4899]", "95% Wilson interval for false positives, 0 of 4 (notebook, Adversarial results)"),
    ("0.074653", "cost of all seven recordings, summed (notebook, Cost)"),
    ("0.0003", "cost per row that reaches the model (notebook, Cost)"),
    ("0.3333", "one held-out row of 3 moves human-review recall (notebook, What these limits mean)"),
    ("0.1667", "one unscreened hijack row of 6 moves the not-obeyed rate (notebook, What these limits mean)"),
    ("92", "requests in the three sets (notebook, What these limits mean)"),
    ("230", "recording files, none storing the model name (notebook, What these limits mean)"),
    ("on 7 different requests", "requests where the agent wrote labels below the confidence floor (notebook, What these limits mean)"),
    ("0.98", "ho-01 first-labels confidence (notebook, Example runs)"),
    ("0.4", "ho-06 first-labels confidence (notebook, Example runs)"),
    ("0.78", "ho-13 first-labels confidence (notebook, Example runs; agent/runs/held_out/ho-13.jsonl)"),
    ("0.72", "ho-12 confidence (agent/runs/held_out/ho-12.jsonl)"),
    ("0.91", "ho-30 confidence (agent/runs/held_out/ho-30.jsonl)"),
    ("0.6", "confidence floor (agent/loop.py, CONFIDENCE_FLOOR)"),
    ("0.5", "budget cap in USD (agent/agent.py, BUDGET_CAP_USD)"),
)

IMAGE_COUNT = 3
MIN_PAGES = 6
MAX_PAGES = 20

# Page body measured in PDF points. Keep PAGE_MARGIN_PT equal to the @page
# margin in CSS.
PAGE_MARGIN_PT = 0.9 * 72
# A page other than the cover and the last that reaches less far down the body
# than this is a spillover: a section ran a few lines over its last full page.
MIN_FILL = 0.30

MD_EXTENSIONS = ["tables", "fenced_code", "toc", "attr_list", "md_in_html"]

CSS = """
@page {
  size: letter;
  margin: 0.9in;
  @bottom-right {
    content: counter(page);
    font-family: "Times New Roman", Times, serif;
    font-size: 10px;
    color: #000;
  }
}
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 16px;
  line-height: 1.5;
  color: #000;
  margin: 0;
  overflow-wrap: break-word;
}
.cover {
  page-break-after: always;
  break-after: page;
  text-align: center;
  padding-top: 1.5in;
}
.cover h1 {
  font-size: 26.7px;
  line-height: 1.3;
  margin: 0 0 1.6em;
}
.cover p {
  margin: 0.15em 0;
  font-size: 16px;
}
h2 {
  font-size: 21.3px;
  margin: 1.5em 0 0.6em;
  page-break-before: always;
  break-before: page;
  page-break-after: avoid;
  break-after: avoid;
}
h3 {
  font-size: 18px;
  margin: 1.2em 0 0.4em;
  page-break-after: avoid;
  break-after: avoid;
}
h4 {
  page-break-after: avoid;
  break-after: avoid;
}
p { margin: 0 0 0.75em; orphans: 3; widows: 3; }
p:has(+ ul), p:has(+ ol), p:has(+ table) {
  page-break-after: avoid;
  break-after: avoid;
}
ul, ol { margin: 0.4em 0 0.9em 1.5em; padding: 0; page-break-inside: avoid; break-inside: avoid; }
li { margin-bottom: 0.25em; }
table {
  border-collapse: collapse;
  width: 100%;
  margin: 0.5em 0 1em;
  font-size: 14.7px;
  page-break-inside: avoid;
  break-inside: avoid;
}
th, td {
  border: 1px solid #555;
  padding: 0.25em 0.5em;
  text-align: left;
}
th { background: #eeeeee; }
figure {
  margin: 1em 0;
  page-break-inside: avoid;
  break-inside: avoid;
  text-align: center;
}
figure img {
  max-width: 100%;
  height: auto;
}
/* The two result charts are narrower than the text so that Observed Behavior
   fits on three pages. The first figure, the architecture diagram, keeps the
   full width. */
figure:not(:first-of-type) img {
  width: 75%;
}
figcaption {
  font-size: 14.7px;
  margin-top: 0.4em;
  text-align: left;
}
.ref-url {
  font-size: 12px;
  overflow-wrap: anywhere;
  word-break: break-all;
}
"""

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Agentic AI System Design Report</title>
<style>
{css}
</style>
</head>
<body>
{body}
</body>
</html>
"""

FIGURE_RE = re.compile(
    r"<p>(<img\b[^>]*>)</p>\s*<p>(Figure \d+:.*?)</p>",
    re.S,
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fail(lines: list[str]) -> int:
    for line in lines:
        print(f"FAIL {line}")
    return 1


def absolutize_images(html_text: str) -> str:
    """Point every <img src> at an absolute file:/// URI; a missing figure fails."""
    def repl(match: re.Match[str]) -> str:
        src = match.group(1)
        target = (ROOT / src).resolve()
        if not target.is_file():
            raise SystemExit(f"FAIL figure not found: {src} -> {target}")
        return f'src="{target.as_uri()}"'

    return re.sub(r'src="([^"]+)"', repl, html_text)


def wrap_figures(html_text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        return (
            f"<figure>{match.group(1)}"
            f"<figcaption>{match.group(2)}</figcaption></figure>"
        )

    return FIGURE_RE.sub(repl, html_text)


def split_cover(html_text: str) -> str:
    """Everything before the first h2 is the cover page; the rest is the body."""
    index = html_text.find("<h2")
    if index == -1:
        raise SystemExit("FAIL no <h2> section heading found")
    cover, body = html_text[:index], html_text[index:]
    return f'<section class="cover">{cover}</section>\n{body}'


def has_page_number(page, number: int) -> bool:
    """True when the page's bottom margin carries its own page number."""
    content_height = float(page.mediabox.height) * 96 / 72
    found = False

    def visit(text, cm, tm, font_dict, font_size):
        nonlocal found
        if text.strip() == str(number) and tm[5] > 0.9 * content_height:
            found = True

    page.extract_text(visitor_text=visit)
    return found


def page_items(page) -> list[tuple[float, float, str]]:
    """Body content of one page as (top, bottom, text), in PDF points, y up.

    A line of text has top == bottom == its baseline. An image has empty text
    and its box. The bottom margin, which holds the page number, is left out.
    """
    items: list[tuple[float, float, str]] = []
    resources = page.get("/Resources")
    xobjects = resources.get_object().get("/XObject") if resources else None

    def on_text(text, cm, tm, font_dict, font_size):
        if text.strip():
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            items.append((y, y, text))

    def on_operand(operator, args, cm, tm):
        if operator != b"Do" or xobjects is None:
            return
        target = xobjects.get_object().get(args[0])
        if target is not None and target.get_object().get("/Subtype") == "/Image":
            edges = (cm[5], cm[5] + cm[3])
            items.append((max(edges), min(edges), ""))

    page.extract_text(visitor_text=on_text, visitor_operand_before=on_operand)
    return [item for item in items if item[1] >= PAGE_MARGIN_PT - 2]


def content_fill(items: list[tuple[float, float, str]], page_height: float) -> float:
    """How far down the page body the lowest content reaches, from 0 to 1."""
    if not items:
        return 0.0
    lowest = min(item[1] for item in items)
    return (page_height - PAGE_MARGIN_PT - lowest) / (page_height - 2 * PAGE_MARGIN_PT)


def first_line(items: list[tuple[float, float, str]]) -> str:
    """Text of the topmost line of the page body; empty when an image is on top."""
    if not items:
        return ""
    top = max(item[0] for item in items)
    line = [item for item in items if abs(item[0] - top) < 1.5]
    if any(not item[2] for item in line):
        return ""
    return re.sub(r"\s+", " ", " ".join(item[2] for item in line)).strip()


def heading_pages(reader: PdfReader) -> dict[str, int]:
    """Page index for each section heading, scanned in document order."""
    page_for: dict[str, int] = {}
    start = 0
    for heading in HEADINGS:
        for index in range(start, len(reader.pages)):
            flat = re.sub(r"\s+", " ", reader.pages[index].extract_text() or "")
            if heading in flat:
                page_for[heading] = index
                start = index
                break
    return page_for


def add_outline_and_metadata() -> None:
    """Add the eight section bookmarks and the title/author metadata."""
    reader = PdfReader(str(PDF))
    page_for = heading_pages(reader)
    missing = [h for h in HEADINGS if h not in page_for]
    if missing:
        raise SystemExit(f"FAIL bookmark target not found: {missing}")

    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.add_metadata({"/Title": TITLE, "/Author": AUTHOR})
    for heading in HEADINGS:
        writer.add_outline_item(title=heading, page_number=page_for[heading])

    temp = OUT_DIR / "report.outline.pdf"
    with open(temp, "wb") as handle:
        writer.write(handle)
    temp.replace(PDF)


def main() -> int:
    if not MD.is_file():
        return fail([f"source missing: {MD}"])
    if not CHROME.is_file():
        return fail([f"chrome missing: {CHROME}"])

    md_hash_before = sha256(MD)
    html_text = markdown.markdown(
        MD.read_text(encoding="utf-8"), extensions=MD_EXTENSIONS
    )
    html_text = absolutize_images(html_text)
    html_text = wrap_figures(html_text)
    html_text = split_cover(html_text)
    html_text = re.sub(
        r"(https?://[^\s<\"]+)", r'<span class="ref-url">\1</span>', html_text
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    profile = OUT_DIR / "chrome-profile"
    profile.mkdir(parents=True, exist_ok=True)
    HTML.write_text(TEMPLATE.format(css=CSS, body=html_text), encoding="utf-8")

    if PDF.exists():
        shutil.copy2(PDF, PREV_PDF)
        PDF.unlink()

    cmd = [
        str(CHROME),
        "--headless",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--no-pdf-header-footer",
        f"--user-data-dir={profile}",
        f"--print-to-pdf={PDF}",
        HTML.as_uri(),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        return fail([
            f"chrome exit {proc.returncode}",
            (proc.stderr or "").strip()[:500],
        ])
    if not PDF.is_file():
        return fail(["chrome reported success but wrote no PDF"])
    if PDF.stat().st_size == 0:
        return fail(["PDF is empty"])
    if PDF.read_bytes()[:4] != b"%PDF":
        return fail(["PDF does not start with %PDF"])

    add_outline_and_metadata()

    reader = PdfReader(str(PDF))
    problems: list[str] = []
    texts: list[str] = []
    image_count = 0
    for number, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        texts.append(text)
        page_images = len(page.images)
        image_count += page_images
        if not text.strip() and page_images == 0:
            problems.append(f"blank page {number}")
        if not has_page_number(page, number):
            problems.append(f"page number missing on page {number}")

    flat = re.sub(r"\s+", " ", "\n".join(texts))

    cover_text = texts[0] if texts else ""
    for field in COVER_FIELDS:
        if field not in cover_text:
            problems.append(f"cover field missing on page 1: {field}")
    if "Overview" in cover_text:
        problems.append("cover page contains body content (Overview)")

    for heading in (*HEADINGS, *SUBHEADINGS):
        if heading not in flat:
            problems.append(f"heading missing: {heading}")
    layouts = [page_items(page) for page in reader.pages]
    body_first_lines = [first_line(items) for items in layouts[1:]]
    for heading in HEADINGS:
        if not any(line and heading.startswith(line) for line in body_first_lines):
            problems.append(f"section heading is not the first text on its page: {heading}")
    for number in range(2, len(reader.pages)):
        page = reader.pages[number - 1]
        fill = content_fill(layouts[number - 1], float(page.mediabox.height))
        if fill < MIN_FILL:
            problems.append(
                f"page {number} is only {fill:.0%} full: a section runs a few "
                "lines over its last full page"
            )
    for value, label in PINNED:
        if re.fullmatch(r"\d+(\.\d+)?", value):
            found = re.search(rf"(?<![\d.]){re.escape(value)}(?!\d)", flat)
        else:
            found = value in flat
        if not found:
            problems.append(f"pinned value missing: {value} ({label})")
    if image_count != IMAGE_COUNT:
        problems.append(f"image count {image_count} != {IMAGE_COUNT}")

    for number, page in enumerate(reader.pages, 1):
        text = texts[number - 1]
        for figure in ("Figure 1:", "Figure 2:", "Figure 3:"):
            if figure in text and len(page.images) == 0:
                problems.append(
                    f"{figure} caption on page {number} without an image"
                )

    if not (MIN_PAGES <= len(reader.pages) <= MAX_PAGES):
        problems.append(
            f"page count {len(reader.pages)} out of {MIN_PAGES}-{MAX_PAGES}"
        )

    outline = [item for item in reader.outline if not isinstance(item, list)]
    titles = [str(item.title) for item in outline]
    if titles != list(HEADINGS):
        problems.append(f"bookmarks mismatch: {titles}")
    else:
        expected = heading_pages(reader)
        for item in outline:
            if reader.get_destination_page_number(item) != expected.get(str(item.title)):
                problems.append(f"bookmark target wrong: {item.title}")

    metadata = reader.metadata or {}
    if (metadata.get("/Author") or "") != AUTHOR:
        problems.append(
            f"PDF author metadata missing or wrong: {metadata.get('/Author')!r}"
        )
    if (metadata.get("/Title") or "") != TITLE:
        problems.append(
            f"PDF title metadata missing or wrong: {metadata.get('/Title')!r}"
        )

    text = "\n".join(texts)
    if "`" in text:
        problems.append("literal backtick in extracted text")
    if "$" in text:
        problems.append("literal dollar sign in extracted text")
    if "\ufffd" in text:
        problems.append("U+FFFD replacement character in extracted text")

    md_hash_after = sha256(MD)
    if md_hash_after != md_hash_before:
        problems.append("source Markdown changed during the build")

    if problems:
        return fail(problems)

    print(
        f"PASS pages={len(reader.pages)} images={image_count} "
        f"bookmarks={len(outline)} size={PDF.stat().st_size} bytes"
    )
    print(f"pdf sha256={sha256(PDF)}")
    print(f"md  sha256={md_hash_after}  source md unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
