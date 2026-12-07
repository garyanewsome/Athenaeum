import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_WORK = tempfile.mkdtemp()
os.environ["CHROMA_DIR"] = os.path.join(_WORK, "chroma_data")

import sync  # noqa: E402


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class SyncTests(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        self.origin, self.clone = root / "origin", root / "clone"
        self.origin.mkdir()
        git("init", "-q", "-b", "main", cwd=self.origin)
        git("config", "user.email", "t@example.com", cwd=self.origin)
        git("config", "user.name", "t", cwd=self.origin)
        self.write("a.md", "# A\nfirst")
        self.commit("one")
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.clone)], check=True)
        self.state = root / "state"
        self.synced: dict[str, list] = {}
        self.fail: set[str] = set()
        for target, value in (
            (sync, ("VAULT_REPO_PATH", str(self.clone))),
            (sync, ("SYNC_STATE_PATH", str(self.state))),
            (sync, ("embed", self.embed)),
            (sync, ("add_chunks", self.add)),
            (sync, ("delete_by_source", self.delete)),
        ):
            patcher = mock.patch.object(target, value[0], value[1])
            patcher.start()
            self.addCleanup(patcher.stop)

    def write(self, name, text):
        (self.origin / name).write_text(text)

    def commit(self, message):
        git("add", "-A", cwd=self.origin)
        git("commit", "-q", "-m", message, cwd=self.origin)

    def embed(self, text):
        if any(name in text for name in self.fail):
            raise RuntimeError("500")
        return [1.0]

    def add(self, ids, embeddings, documents, metadatas):
        self.synced[metadatas[0]["source"]] = documents

    def delete(self, source):
        self.synced.pop(source, None)

    def test_a_failed_run_is_redone_not_forgotten(self):
        sync.write_state(subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.clone, text=True).strip())
        self.write("b.md", "# B\nbody")
        self.write("c.md", "# C\nbody")
        self.commit("two")
        self.fail = {"# B"}
        self.assertEqual(sync.main(), 1)
        self.assertEqual(sorted(self.synced), ["c.md"])  # the good file still went in
        self.fail = set()
        self.assertEqual(sync.main(), 0)  # the retry sees the same change
        self.assertEqual(sorted(self.synced), ["b.md", "c.md"])
        self.assertEqual(sync.main(), 0)

    def test_a_failed_embedding_keeps_the_old_chunks(self):
        sync.sync_file(self.clone, "a.md")
        before = self.synced["a.md"]
        (self.clone / "a.md").write_text("# A\nchanged")
        self.fail = {"# A"}
        with self.assertRaises(RuntimeError):
            sync.sync_file(self.clone, "a.md")
        self.assertEqual(self.synced["a.md"], before)

    def test_without_a_state_file_it_starts_from_the_pre_pull_head(self):
        self.write("b.md", "# B\nx")
        self.commit("two")
        self.assertEqual(sync.main(), 0)
        self.assertEqual(sorted(self.synced), ["b.md"])
        self.assertTrue(self.state.exists())

    def test_full_sync_embeds_everything(self):
        self.assertEqual(sync.main(full=True), 0)
        self.assertEqual(sorted(self.synced), ["a.md"])

    def test_deleted_file_is_removed(self):
        sync.main(full=True)
        git("rm", "-q", "a.md", cwd=self.origin)
        self.commit("rm")
        self.assertEqual(sync.main(), 0)
        self.assertEqual(self.synced, {})

    def test_unknown_state_commit_falls_back_to_everything(self):
        sync.write_state("0" * 40)
        self.assertEqual(sync.main(), 0)
        self.assertEqual(sorted(self.synced), ["a.md"])


class EmbedRetryTests(unittest.TestCase):
    def test_retries_then_gives_up(self):
        from app import embeddings

        import httpx

        error = httpx.HTTPStatusError("500", request=mock.Mock(), response=mock.Mock())
        ok = mock.Mock()
        ok.json.return_value = {"embedding": [0.5]}
        ok.raise_for_status.return_value = None
        bad = mock.Mock()
        bad.raise_for_status.side_effect = error
        with mock.patch.object(embeddings.httpx, "post", side_effect=[bad, bad, ok]), mock.patch.object(embeddings.time, "sleep") as sleep:
            self.assertEqual(embeddings.embed("x"), [0.5])
        self.assertEqual(sleep.call_count, 2)
        with mock.patch.object(embeddings.httpx, "post", return_value=bad), mock.patch.object(embeddings.time, "sleep"):
            with self.assertRaises(httpx.HTTPStatusError):
                embeddings.embed("x")


if __name__ == "__main__":
    unittest.main()
