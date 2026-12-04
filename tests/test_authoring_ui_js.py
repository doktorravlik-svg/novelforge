"""Syntax-check the inline standalone authoring UI JavaScript with Node."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
html = (ROOT / "novelforge_runtime" / "web" / "index.html").read_text(encoding="utf-8")
scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.DOTALL)
assert scripts, "authoring UI has no inline script"
with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as stream:
    stream.write("\n".join(scripts))
    path = stream.name
try:
    subprocess.run(["node", "--check", path], check=True, capture_output=True, text=True)
finally:
    Path(path).unlink(missing_ok=True)
print("Standalone authoring UI JavaScript syntax passed")
