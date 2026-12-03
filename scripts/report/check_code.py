"""
Check that this checkout contains exactly the frozen experiment code (code_sha256 3c5b363d651e1bb6, tag m2-freeze).
Lists every file that differs from, is missing in, or is extra compared with results/logs/code_files.sha256.
A file changed after the freeze on purpose is listed in results/logs/post_freeze_changes.tsv (path, sha256 of the
new version, deviation number); it is reported as documented and not counted, as long as its content still matches.

Run from the repository root:  python scripts/report/check_code.py
"""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "analysis" / "week5"))
import runmeta  # noqa: E402


def files():
    out = {}
    for d in runmeta.CODE_DIRS:
        p = ROOT / d
        cand = [p] if p.is_file() else ([f for f in p.rglob("*") if f.is_file()] if p.is_dir() else [])
        for f in cand:
            rel = f.relative_to(ROOT)
            if "__pycache__" in f.parts or ".build" in f.parts or f.suffix == ".pyc" or "report" in rel.parts[:2]:
                continue
            out[rel.as_posix()] = hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return out


def main():
    ref_file = ROOT / "results" / "logs" / "code_files.sha256"
    now = files()
    if "--write" in sys.argv:
        ref_file.write_text("".join(f"{h}  {p}\n" for p, h in sorted(now.items())))
        print(f"wrote {ref_file.relative_to(ROOT)} ({len(now)} files)")
        return
    ref = dict(reversed(line.split("  ", 1)) for line in ref_file.read_text().splitlines())
    ref = {p.strip(): h for p, h in ref.items()}
    post = {}
    post_file = ROOT / "results" / "logs" / "post_freeze_changes.tsv"
    if post_file.exists():
        for line in post_file.read_text().splitlines():
            if line.strip() and not line.startswith("#"):
                path, h, dev = line.split("\t")[:3]
                post[path] = (h, dev)
    bad = 0
    for p in sorted(set(ref) | set(now)):
        if p in post and now.get(p) == post[p][0]:
            print(f"changed after freeze, documented in DEVIATIONS {post[p][1]}: {p}")
            continue
        if p not in now:
            print("missing ", p); bad += 1
        elif p not in ref:
            print("extra   ", p); bad += 1
        elif ref[p] != now[p]:
            print("differs ", p); bad += 1
    print(f"code_sha256 {runmeta.code_sha256()[:16]} (frozen: 3c5b363d651e1bb6); {bad} file(s) differ")


if __name__ == "__main__":
    main()
