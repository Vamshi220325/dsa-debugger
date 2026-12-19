"""Build docs/DSA-Debugger-Guide.pdf from GUIDE.md and INTERVIEW_QUESTIONS.md.

    pip install markdown playwright && playwright install chromium
    (set CHROMIUM_PATH to use an already-installed Chrome/Chromium)
    python docs/build_pdf.py
"""

import os
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

DOCS = Path(__file__).parent
CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; font-size: 10.5pt;
       line-height: 1.5; color: #1e293b; }
h1 { font-size: 20pt; color: #312e81; border-bottom: 2px solid #c7d2fe; padding-bottom: 4px; margin-top: 28px; }
h1:first-of-type { margin-top: 0; }
h2 { font-size: 14pt; color: #3730a3; margin-top: 22px; }
h3 { font-size: 11.5pt; color: #1e293b; margin-top: 16px; }
h1, h2, h3 { break-after: avoid; }
p, li { orphans: 3; widows: 3; }
code { font-family: Menlo, Consolas, monospace; font-size: 9pt; background: #f1f5f9; padding: 1px 4px; border-radius: 3px; }
pre { background: #0f172a; color: #e2e8f0; padding: 10px 12px; border-radius: 6px; font-size: 8.5pt;
      line-height: 1.4; white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; color: inherit; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9.5pt; break-inside: avoid; }
th, td { border: 1px solid #cbd5e1; padding: 5px 7px; text-align: left; vertical-align: top; }
th { background: #eef2ff; }
blockquote { border-left: 4px solid #6366f1; margin: 10px 0; padding: 4px 12px; background: #eef2ff; }
hr { border: none; border-top: 1px solid #e2e8f0; margin: 18px 0; }
.cover { height: 250mm; display: flex; flex-direction: column; justify-content: center; text-align: center; }
.cover h1 { border: none; font-size: 34pt; }
.cover p { font-size: 13pt; color: #475569; }
.break { break-before: page; }
"""


def main() -> None:
    md = markdown.Markdown(extensions=["tables", "fenced_code", "toc"])
    guide = md.convert((DOCS / "GUIDE.md").read_text())
    md.reset()
    questions = md.convert((DOCS / "INTERVIEW_QUESTIONS.md").read_text())
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="cover"><h1>DSA Debugger</h1>
<p>An AI agent that finds, proves and explains bugs in competitive-programming solutions</p>
<p>Complete guide · Architecture · Concepts · Interview questions</p></div>
<div class="break">{guide}</div><div class="break">{questions}</div></body></html>"""
    (DOCS / "guide.html").write_text(html)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
        page = browser.new_page()
        page.set_content(html, wait_until="load")
        page.pdf(path=str(DOCS / "DSA-Debugger-Guide.pdf"), format="A4", print_background=True,
                 display_header_footer=True, header_template="<span></span>",
                 footer_template='<div style="font-size:8pt;color:#94a3b8;width:100%;text-align:center">'
                                 '<span class="pageNumber"></span> / <span class="totalPages"></span></div>',
                 margin={"top": "16mm", "bottom": "18mm", "left": "15mm", "right": "15mm"})
        browser.close()
    (DOCS / "guide.html").unlink()
    print("wrote", DOCS / "DSA-Debugger-Guide.pdf")


if __name__ == "__main__":
    main()
