"""Copy the shared stylesheets into app/static/vendor/ and record where each came from.

The Food Dataset does not write its own tokens, components or bars: it ships a copy of
  - pocket-nutrition-design   foundations/tokens.css             (the values: palette, then roles)
                              foundations/blocks.css             (the blocks every site shares)
                              foundations/pocket-nutrition.css   (the other components)
  - pocket-nutrition-website  src/components/site-nav/site-nav.css and site-footer/site-footer.css
                              (the group bar, site bar and footer every site shares)
The copies live in app/static/vendor/ because the Docker build only sees this repository.
SOURCES.json records each file's source commit and SHA-256; tests/test_vendored_css.py fails when a
copy is edited by hand.

Usage, from this repository, with the sibling clones next to it:
    python scripts/sync_design.py          # refresh the copies from the committed sources
    python scripts/sync_design.py --check  # exit 1 when a sibling clone has a newer version

A clone that is not next to this repository (a worktree, another folder) is named by an environment
variable: PN_DESIGN_DIR for pocket-nutrition-design, PN_WEBSITE_DIR for pocket-nutrition-website.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "app" / "static" / "vendor"
MANIFEST = VENDOR / "SOURCES.json"
FILES = {
    "tokens.css": ("pocket-nutrition-design", "foundations/tokens.css"),
    "blocks.css": ("pocket-nutrition-design", "foundations/blocks.css"),
    "pocket-nutrition.css": ("pocket-nutrition-design", "foundations/pocket-nutrition.css"),
    "site-nav.css": ("pocket-nutrition-website", "src/components/site-nav/site-nav.css"),
    "site-footer.css": ("pocket-nutrition-website", "src/components/site-footer/site-footer.css"),
}
# Where a source repository is when it is not the sibling folder of that name.
REPO_ENV = {
    "pocket-nutrition-design": "PN_DESIGN_DIR",
    "pocket-nutrition-website": "PN_WEBSITE_DIR",
}


def source_repo(repo_name: str) -> Path:
    """The clone a file is copied from: the folder its environment variable names, or the sibling."""
    override = os.environ.get(REPO_ENV.get(repo_name, ""), "")
    return Path(override).expanduser().resolve() if override else ROOT.parent / repo_name


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def committed_source(repo_name: str, path: str) -> tuple[bytes, str]:
    """The file as committed at the source clone's HEAD, refusing uncommitted edits."""
    repo = source_repo(repo_name)
    if not repo.is_dir():
        sys.exit(f"missing clone of {repo_name}: {repo} (set {REPO_ENV.get(repo_name, 'its folder')} to point elsewhere)")
    if git(repo, "status", "--porcelain", "--", path):
        sys.exit(f"{repo_name}/{path} has uncommitted changes: commit them first")
    commit = git(repo, "log", "-1", "--format=%H", "--", path)
    data = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"], check=True, capture_output=True).stdout
    return data, commit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="report drift without writing")
    args = parser.parse_args()

    manifest: dict[str, dict[str, str]] = {}
    drift = []
    for name, (repo_name, path) in FILES.items():
        data, commit = committed_source(repo_name, path)
        target = VENDOR / name
        if args.check:
            if not target.exists() or target.read_bytes() != data:
                drift.append(f"{name} differs from {repo_name}@{commit[:7]}:{path}")
            continue
        VENDOR.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        manifest[name] = {"repository": repo_name, "path": path, "commit": commit, "sha256": sha256(data)}
    if args.check:
        for line in drift:
            print(line)
        return 1 if drift else 0
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"synced {len(manifest)} files into {VENDOR.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
