"""The web UI must render search results as text, never as HTML.

Tutorial titles, LLM output and URLs come from the open web, so the page
script has to escape them before it builds HTML. This runs the page's own
script in Node with a stand-in `document` and feeds it hostile data.
"""

import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "src" / "trendbot" / "ui" / "app.py"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def page_script() -> str:
    """Read the inline <script> from HTML_TEMPLATE without importing FastAPI."""
    tree = ast.parse(APP.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "HTML_TEMPLATE" for t in node.targets
        ):
            html = node.value.value
            return re.search(r"<script>(.*)</script>", html, re.S).group(1)
    raise AssertionError("HTML_TEMPLATE not found")


def render(call: str) -> dict:
    """Run the page script, then `call`, and return what was written to innerHTML."""
    harness = (
        "const out = {};\n"
        "const document = { getElementById: id => ({ set innerHTML(v) { out[id] = v; } }) };\n"
        + page_script()
        + "\n"
        + call
        + "\nconsole.log(JSON.stringify(out));"
    )
    result = subprocess.run(["node", "-e", harness], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


XSS = '<img src=x onerror="alert(1)">'

HOSTILE_PACKAGE = {
    "tutorial": {"title": XSS, "platform": XSS, "niche": XSS, "url": "javascript:alert(1)"},
    "score": {"final_score": 0.5, "recency": 0.1, "engagement": 0.2, "authority": 0.3},
    "why_trending": XSS,
    "concepts": [{"hook": XSS, "angle": XSS}],
    "lyrics": {"full_text": XSS},
    "suno_prompt": {
        "style_prompt": XSS,
        "negative_prompt": XSS,
        "short_version_lyrics": XSS,
        "full_version_lyrics": XSS,
    },
    "viral_packaging": {
        "suggested_title": XSS,
        "ten_second_hook_script": XSS,
        "tiktok_caption": XSS,
        "hashtags": [XSS],
    },
}


def test_results_escape_every_untrusted_field():
    html = render(f"renderPackages([{json.dumps(HOSTILE_PACKAGE)}]);")["results"]
    assert "<img" not in html
    assert "&lt;img src=x onerror=&quot;alert(1)&quot;&gt;" in html
    assert "javascript:" not in html


def test_results_keep_normal_links_and_scores():
    pkg = json.loads(json.dumps(HOSTILE_PACKAGE))
    pkg["tutorial"]["url"] = "https://youtube.com/watch?v=abc&t=1"
    html = render(f"renderPackages([{json.dumps(pkg)}]);")["results"]
    assert 'href="https://youtube.com/watch?v=abc&amp;t=1"' in html
    assert "width:50%" in html
    assert "Score: 0.500" in html


def test_status_messages_are_escaped():
    out = render(f"setStatus({json.dumps(XSS)}, 'error');")
    assert "<img" not in out["status"]
    assert "&lt;img" in out["status"]
