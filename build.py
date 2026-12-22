from pathlib import Path
import base64
import json
import math
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PROJECTS = ("fraud", "credit", "ledger")
SOURCE = ROOT / "src"

def load_report(project):
    directory = ROOT / project
    subprocess.run([sys.executable, "-B", "build.py"], cwd=directory, check=True)
    report = json.loads((directory / "report.json").read_text(encoding="utf-8-sig"))
    views = report["views"]
    ids = {view["id"] for view in views}
    if len(ids) != len(views) or report["control"]["default"] not in ids:
        raise ValueError(f"{project}: invalid scenario IDs or default")
    if not all(re.fullmatch(r"[a-zA-Z0-9_-]+", value) for value in ids):
        raise ValueError(f"{project}: scenario IDs must be safe in a URL")
    for view in views:
        chart = view["chart"]
        if not math.isfinite(chart["max"]) or chart["max"] <= 0:
            raise ValueError(f"{project}: invalid chart scale")
        if not all(0 <= row["value"] <= chart["max"] for row in chart["rows"]):
            raise ValueError(f"{project}: chart value falls outside the displayed scale")
        table = view["table"]
        if not table["columns"] or any(len(row) != len(table["columns"]) for row in table["rows"]):
            raise ValueError(f"{project}: table shape does not match its columns")
    return report

def main():
    reports = {project: load_report(project) for project in PROJECTS}
    embedded = json.dumps(reports, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    embedded = embedded.replace("<", "\\u003c")
    font = base64.b64encode((SOURCE / "instrument-sans.woff2").read_bytes()).decode("ascii")
    license_text = (SOURCE / "OFL.txt").read_text(encoding="utf-8")
    font_css = "/*\n" + license_text + "\n*/\n"
    font_css += "@font-face {font-family:'Instrument Sans';font-weight:400 700;font-display:swap;"
    font_css += "src:url(data:font/woff2;base64," + font + ") format('woff2');}"
    css = (SOURCE / "style.css").read_text(encoding="utf-8-sig").replace("/* FONT */", font_css, 1)
    page = (SOURCE / "template.html").read_text(encoding="utf-8-sig")
    page = page.replace("/* STYLES */", css, 1).replace("<!-- REPORTS -->", embedded, 1)
    page = page.replace("/* APPLICATION */", (SOURCE / "app.js").read_text(encoding="utf-8-sig"), 1)
    (ROOT / "index.html").write_text(page, encoding="utf-8")
    print("Built index.html. The preview runs without a network connection.")

if __name__ == "__main__":
    main()

