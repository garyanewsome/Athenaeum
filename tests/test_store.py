"""The API reads the index while the sync job, a separate process, rewrites it."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chromadb.errors import InternalError

from app import store

ROOT = Path(__file__).resolve().parent.parent

# What sync.py does to the index, run in its own process.
WRITER = """
import random, sys
from app import store
first, notes = int(sys.argv[1]), int(sys.argv[2])
for n in range(first, first + notes):
    source = f"n{n}.md"
    store.delete_by_source(source)
    store.add_chunks(
        ids=[f"{source}:{i}" for i in range(8)],
        embeddings=[[float(n)] + [random.random() for _ in range(15)] for _ in range(8)],
        documents=[source] * 8,
        metadatas=[{"source": source}] * 8,
    )
"""


class TwoProcessTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        patcher = mock.patch.object(store, "CHROMA_DIR", self.directory)
        patcher.start()
        self.addCleanup(patcher.stop)
        store._close()
        self.addCleanup(store._close)
        self.sync(0, 300)

    def sync(self, first, notes):
        subprocess.run(
            [sys.executable, "-c", WRITER, str(first), str(notes)],
            cwd=ROOT, env={**os.environ, "CHROMA_DIR": self.directory}, check=True,
        )

    def test_reading_everything_after_another_process_adds_notes(self):
        self.assertEqual(len(store.all_embeddings()[0]), 2400)
        self.sync(300, 5)
        sources, _ = store.all_embeddings()
        self.assertEqual(len(sources), 2440)
        self.assertIn("n304.md", sources)

    def test_search_sees_what_another_process_added(self):
        probe = [1000.0] + [0.5] * 15
        store.query(probe, top_k=1)
        self.sync(1000, 1)
        self.assertEqual(store.query(probe, top_k=1)[0]["source"], "n1000.md")


class RetryTests(unittest.TestCase):
    def setUp(self):
        for name, value in (("_get_collection", mock.Mock()), ("_close", mock.Mock()), ("RETRY_SECONDS", 0)):
            patcher = mock.patch.object(store, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_reloads_and_retries_an_internal_error(self):
        operation = mock.Mock(side_effect=[InternalError("Error finding id"), "ok"])
        self.assertEqual(store._read(operation), "ok")
        self.assertTrue(store._close.called)

    def test_gives_up_when_it_keeps_failing(self):
        operation = mock.Mock(side_effect=InternalError("Error finding id"))
        with self.assertRaises(InternalError):
            store._read(operation)
        self.assertEqual(operation.call_count, store.READ_ATTEMPTS)


if __name__ == "__main__":
    unittest.main()
