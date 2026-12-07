import tempfile
import unittest
from pathlib import Path

import numpy as np

from app import graph


def unit(*values):
    v = np.array(values, dtype=float)
    return v / np.linalg.norm(v)


class GraphTests(unittest.TestCase):
    def test_note_vector_is_the_normalised_mean_of_its_chunks(self):
        vectors = graph.note_vectors(["a.md", "a.md", "b.md"], [[1, 0], [0, 1], [0, 2]])
        self.assertAlmostEqual(float(np.linalg.norm(vectors["a.md"])), 1.0)
        np.testing.assert_allclose(vectors["a.md"], unit(1, 1))
        np.testing.assert_allclose(vectors["b.md"], unit(0, 1))

    def test_nearest_neighbours_only_above_the_threshold(self):
        vectors = {"a.md": unit(1, 0), "b.md": unit(1, 0.1), "c.md": unit(0, 1)}
        result = graph.build(vectors, neighbours=2, min_similarity=0.6)
        self.assertEqual([(e["a"], e["b"], e["kind"]) for e in result["edges"]], [("a.md", "b.md", "semantic")])
        degree = {n["id"]: n["degree"] for n in result["nodes"]}
        self.assertEqual(degree, {"a.md": 1, "b.md": 1, "c.md": 0})

    def test_a_link_replaces_a_similarity_edge(self):
        vectors = {"a.md": unit(1, 0), "b.md": unit(1, 0.1)}
        result = graph.build(vectors, links=[("b.md", "a.md")])
        self.assertEqual([(e["kind"], e["weight"]) for e in result["edges"]], [("link", 1.0)])

    def test_links_to_unknown_notes_are_ignored(self):
        result = graph.build({"a.md": unit(1, 0)}, links=[("a.md", "gone.md")])
        self.assertEqual(result["edges"], [])

    def test_wikilinks_resolve_by_name_with_aliases_and_headings(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "x").mkdir()
            (root / "x" / "One.md").write_text("see [[two|the other]] and [[Three#Part]] and [[Missing]] and [[One]]")
            (root / "Two.md").write_text("")
            (root / "y").mkdir()
            (root / "y" / "Three.md").write_text("")
            found = graph.wikilinks(root, ["x/One.md", "Two.md", "y/Three.md"])
        self.assertEqual(sorted(found), [("x/One.md", "Two.md"), ("x/One.md", "y/Three.md")])

    def test_excluded_folders(self):
        vectors = {"00 System/Daily Notes/a.md": unit(1, 0), "10 Development/Work Logs/b.md": unit(1, 0), "Music/c.md": unit(1, 0), "00 Systems/d.md": unit(1, 0)}
        self.assertEqual(sorted(graph.exclude_filter(vectors)), ["00 Systems/d.md", "Music/c.md"])


if __name__ == "__main__":
    unittest.main()
