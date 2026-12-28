import os
import re
import subprocess
import py_compile

OUT_FILE = "review/REVIEW_PACK.txt"

def _run_cmd(cmd):
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        return (res.stdout or "") + (res.stderr or "")
    except Exception as e:
        return f"cmd error ({cmd}): {e}"

def _redact(text):
    text = re.sub(r"ghp_[A-Za-z0-9_]+", "[REDACTED_TOKEN]", text)
    text = re.sub(r"github_pat_[A-Za-z0-9_]+", "[REDACTED_TOKEN]", text)
    text = re.sub(r'("private_key"\s*:\s*")[^"]+(")', r"\1[REDACTED_KEY]\2", text)
    return text

def build_review_pack(test_output=""):
    os.makedirs(os.path.dirname(OUT_FILE), exist_ok=True)
    sections = []

    sections.append("=== 1. GIT LOG SINCE 2026-12-23 ===")
    sections.append(_run_cmd(["git", "log", "--oneline", "--since=2026-12-23"]).strip())

    sections.append("\n=== 2. GIT DIFF --STAT SINCE 2026-12-23 ===")
    sections.append(_run_cmd(["git", "diff", "--stat", "HEAD~5..HEAD"]).strip())

    sections.append("\n=== 3. TARGETED DIFFS (SPECIFIC FUNCTIONS & FILES) ===")
    targets = [
        ("engine.py (momentum eligibility)", ["git", "diff", "-U2", "-L", "175,215:engine.py"]),
        (".github/scripts/run_cron.py", ["git", "diff", "-U1", "HEAD~3..HEAD", "--", ".github/scripts/run_cron.py"]),
        (".github/workflows/refresh_trades.yml", ["git", "diff", "-U1", "HEAD~3..HEAD", "--", ".github/workflows/refresh_trades.yml"]),
        ("paper_store.py (cooldown)", ["git", "diff", "-U1", "-L", "450,530:paper_store.py"]),
        ("feed_builder.py (sort functions)", ["git", "diff", "-U1", "-L", "190,340:feed_builder.py"]),
        ("scan_runner.py (sort)", ["git", "diff", "-U1", "-L", "140,165:scan_runner.py"]),
    ]
    for title, cmd in targets:
        out = _run_cmd(cmd).strip()
        if out:
            sections.append(f"--- {title} ---")
            sections.append("\n".join(out.splitlines()[:35]))

    sections.append("\n=== 4. GREP: SECRETS / ORDER CODE / HEADLESS STREAMLIT ===")
    grep_secrets = _run_cmd(["git", "grep", "-n", "-E", "ghp_|github_pat_|PRIVATE KEY|order="]).strip()
    sections.append("secrets/order grep:\n" + ("\n".join(grep_secrets.splitlines()[:20]) or "none"))
    headless_files = ["engine.py", "paper_engine.py", "scan_runner.py", "feed_builder.py", "momentum_guard.py", "market_health.py", "relative_strength.py", ".github/scripts/run_cron.py"]
    st_hits = []
    for hf in headless_files:
        if os.path.exists(hf):
            with open(hf, "r", encoding="utf-8") as f:
                for ln, line in enumerate(f, 1):
                    if "import streamlit" in line:
                        st_hits.append(f"{hf}:{ln}:{line.strip()}")
    sections.append("headless import streamlit: " + (", ".join(st_hits) if st_hits else "0 hits (CLEAN)"))

    sections.append("\n=== 5. PY_COMPILE & TEST OUTPUT ===")
    comp_errs = []
    for fn in headless_files + ["paper_store.py", "health_report.py", "review_pack.py", "app.py", "audit_view.py"]:
        if os.path.exists(fn):
            try:
                py_compile.compile(fn, doraise=True)
            except Exception as ce:
                comp_errs.append(f"{fn}: {ce}")
    sections.append("py_compile: " + ("ALL OK" if not comp_errs else "; ".join(comp_errs)))
    if test_output:
        sections.append("test_output:\n" + "\n".join(test_output.strip().splitlines()[:25]))

    full_text = _redact("\n".join(sections))
    final_lines = full_text.splitlines()[:250]
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(final_lines) + "\n")
    return OUT_FILE, len(final_lines)

if __name__ == "__main__":
    p, n = build_review_pack()
    print(f"Wrote {p} ({n} lines)")
