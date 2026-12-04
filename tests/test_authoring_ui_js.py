"""Syntax-check the inline standalone authoring UI JavaScript with Node."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
html = (ROOT / "novelforge_runtime" / "web" / "index.html").read_text(encoding="utf-8")
scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.DOTALL)
assert scripts, "authoring UI has no inline script"
assert "function agentReportMarkdown" in html, "Agent Reports must have a portable Markdown export"
assert "function copyAgentReport" in html, "Agent Reports must support copying"
assert "function downloadAgentReport" in html, "Agent Reports must support Markdown download"
assert "agentReportCompareA" in html and "agentReportCompareB" in html, "Saved reports must have two comparison selectors"
assert "async function compareAgentReports" in html, "Saved reports must support side-by-side comparison"
assert "agentReportActionsMarkup" in html, "Both ephemeral and saved reports must expose export actions"
assert 'id="continuity-requires"' in html and 'id="continuity-arrivals"' in html, "Continuity editor must expose structured declaration groups"
assert "function collectContinuityForm" in html, "Structured continuity declarations must serialize to the existing API payload"
assert "function validateContinuityValue" in html, "Advanced JSON import must reject unsupported or malformed declarations"
assert 'id="agentRoleProgressPreview"' in html and "agent-roles/status" in html, "Agent Roles must expose live progress polling"
assert 'id="locationTimelineOutput"' in html and "/api/continuity/locations" in html, "Character Location Timeline must be available"
assert 'id="eventLinksOutput"' in html and "/api/continuity/events" in html, "Event Linking must be available"
assert 'id="impactOutput"' in html and "/api/impact" in html, "Impact / Stale Analysis must be available"
assert 'data-continuity-add="event_links"' in html, "Event links must be editable as continuity declarations"
assert 'id="applyContinuityJson"' in html, "Advanced JSON must remain available and importable"
with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as stream:
    stream.write("\n".join(scripts))
    path = stream.name
try:
    result = subprocess.run(["node", "--check", path], capture_output=True, text=True)
    if result.returncode:
        raise AssertionError(result.stderr or result.stdout or "Node syntax check failed")
finally:
    Path(path).unlink(missing_ok=True)
print("Standalone authoring UI JavaScript syntax passed")
