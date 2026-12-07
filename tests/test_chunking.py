import unittest

from app.chunking import MAX_CHUNK_CHARS, chunk_markdown


class ChunkingTests(unittest.TestCase):
    def test_short_sections_stay_whole(self):
        self.assertEqual(chunk_markdown("# A\none\n\n## B\ntwo"), ["# A\none", "## B\ntwo"])

    def test_a_long_list_with_single_newlines_is_split(self):
        text = "## Done\n" + "\n".join(f"- [x] card {i} " + "word " * 20 for i in range(300))
        chunks = chunk_markdown(text)
        self.assertGreater(len(chunks), 3)
        self.assertTrue(all(len(c) <= MAX_CHUNK_CHARS for c in chunks))
        self.assertIn("card 0 ", chunks[0])
        self.assertIn("card 299 ", chunks[-1])

    def test_one_enormous_line_is_split_at_spaces(self):
        chunks = chunk_markdown("## X\n" + ("lorem ipsum " * 600))
        self.assertTrue(all(len(c) <= MAX_CHUNK_CHARS for c in chunks))
        words = " ".join(chunks).replace("## X", "").split()
        self.assertEqual(words, ("lorem ipsum " * 600).split())

    def test_an_unbroken_string_is_cut_at_the_limit(self):
        chunks = chunk_markdown("x" * (MAX_CHUNK_CHARS * 2 + 10))
        self.assertTrue(all(len(c) <= MAX_CHUNK_CHARS for c in chunks))
        self.assertEqual("".join(chunks), "x" * (MAX_CHUNK_CHARS * 2 + 10))

    def test_paragraphs_are_packed_together(self):
        text = "## S\n" + "\n\n".join(["para " * 100] * 8)
        chunks = chunk_markdown(text)
        self.assertTrue(all(len(c) <= MAX_CHUNK_CHARS for c in chunks))
        self.assertGreater(len(chunks), 1)

    def test_the_real_backlog_note_fits(self):
        from pathlib import Path

        note = Path.home() / "GitHub/obsidian-vault/10 Development/Backlog.md"
        if not note.exists():
            self.skipTest("vault not on this machine")
        self.assertTrue(all(len(c) <= MAX_CHUNK_CHARS for c in chunk_markdown(note.read_text())))


if __name__ == "__main__":
    unittest.main()
