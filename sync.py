"""Real vault sync: pull the private GitHub repo, diff against the
last-seen commit (the persistent clone's own git history *is* that
state — no separate tracking file needed), and only re-embed files
that actually changed. Deleted files get their stale chunks removed.

Meant to run on a schedule (K8s CronJob) against a persistent clone
directory (VAULT_REPO_PATH, backed by a PersistentVolume in-cluster).
First run clones fresh and ingests everything; every run after that
is incremental.
"""

import subprocess
from pathlib import Path

from app.chunking import chunk_markdown
from app.config import SYNC_STATE_PATH, VAULT_REPO_PATH, VAULT_REPO_URL
from app.embeddings import embed
from app.store import add_chunks, delete_by_source


def run_git(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def sync_file(repo_root: Path, relative_path: str) -> None:
    """Re-embed one file from scratch (delete-then-readd avoids stale
    leftover chunks if a file shrinks or its structure changes). The new
    embeddings are made first, so a failure leaves the old chunks in place."""
    full_path = repo_root / relative_path
    if not full_path.exists():
        delete_by_source(relative_path)
        print(f"Removed: {relative_path}")
        return

    chunks = chunk_markdown(full_path.read_text(encoding="utf-8"))
    embeddings = [embed(chunk) for chunk in chunks]

    delete_by_source(relative_path)
    if not chunks:
        return
    ids = [f"{relative_path}:{i}" for i in range(len(chunks))]
    metadatas = [{"source": relative_path} for _ in chunks]
    add_chunks(ids=ids, embeddings=embeddings, documents=chunks, metadatas=metadatas)
    print(f"Re-ingested {len(chunks)} chunk(s) from {relative_path}")


def sync_files(repo_path: Path, files: list[str]) -> int:
    """Syncs every file, carrying on past a failure. Returns how many failed."""
    failed = 0
    for relative_path in files:
        try:
            sync_file(repo_path, relative_path)
        except Exception as exc:
            failed += 1
            print(f"FAILED: {relative_path}: {type(exc).__name__}: {exc}")
    return failed


def read_state() -> str | None:
    path = Path(SYNC_STATE_PATH)
    return path.read_text().strip() or None if path.exists() else None


def write_state(commit: str) -> None:
    Path(SYNC_STATE_PATH).write_text(commit + "\n")


def all_markdown(repo_path: Path) -> list[str]:
    return sorted(p.relative_to(repo_path).as_posix() for p in repo_path.rglob("*.md") if ".git" not in p.parts)


def main(full: bool = False) -> int:
    """0 if the index is now up to date, 1 if any file failed (the job then
    retries, and the next run picks the same files up again)."""
    repo_path = Path(VAULT_REPO_PATH)

    if not repo_path.exists():
        print(f"No existing clone: cloning {VAULT_REPO_URL} into {repo_path}")
        run_git("clone", VAULT_REPO_URL, str(repo_path))
        full = True
        old_head = None
    else:
        old_head = run_git("rev-parse", "HEAD", cwd=repo_path)
        run_git("pull", "--ff-only", cwd=repo_path)
    new_head = run_git("rev-parse", "HEAD", cwd=repo_path)

    if full:
        files = all_markdown(repo_path)
        print(f"Full sync of {len(files)} markdown file(s)")
    else:
        # Before this state file existed the last-seen commit was just HEAD
        # before the pull.
        last = read_state() or old_head
        if last == new_head:
            print("No changes since last sync.")
            write_state(new_head)
            return 0
        try:
            changed = run_git("diff", "--name-only", last, new_head, cwd=repo_path)
        except subprocess.CalledProcessError:
            print(f"Can't compare with {last[:7]}; syncing everything")
            changed = "\n".join(all_markdown(repo_path))
        files = [line for line in changed.splitlines() if line.endswith(".md")]
        print(f"{last[:7]}..{new_head[:7]}: {len(files)} changed markdown file(s)")

    failed = sync_files(repo_path, files)
    if failed:
        print(f"{failed} file(s) failed; will be retried")
        return 1
    write_state(new_head)
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main(full="--full" in sys.argv[1:]))
