"""A map of the vault: which notes sit near each other in meaning.

Each note's position is the average of its chunk embeddings. A note is joined to
its few nearest neighbours when they're similar enough ("semantic" edges), and
to the notes it links with [[wikilinks]] ("link" edges). Computed on request:
a few hundred notes is milliseconds of numpy."""

import re
from pathlib import Path

import numpy as np

WIKILINK = re.compile(r"\[\[([^\]|#]+)")
DEFAULT_EXCLUDE = (
    "00 System",  # daily notes and templates: look alike, say little
    "01 Naradi",  # Naradi's own generated notes
    "10 Development/Work Logs",
    "10 Development/Overnight Reports",
)


def _excluded(source: str, exclude) -> bool:
    return any(source == folder or source.startswith(folder.rstrip("/") + "/") for folder in exclude)


def note_vectors(sources: list[str], embeddings) -> dict[str, np.ndarray]:
    """Average each note's chunk embeddings, scaled to unit length."""
    sums: dict[str, np.ndarray] = {}
    counts: dict[str, int] = {}
    for source, vector in zip(sources, embeddings):
        vector = np.asarray(vector, dtype=float)
        sums[source] = sums.get(source, 0) + vector
        counts[source] = counts.get(source, 0) + 1
    result = {}
    for source, total in sums.items():
        mean = total / counts[source]
        norm = np.linalg.norm(mean)
        if norm > 0:
            result[source] = mean / norm
    return result


def wikilinks(repo_path: Path, sources: list[str]) -> list[tuple[str, str]]:
    """(from, to) for every [[link]] that names another note in `sources`."""
    by_name = {}
    for source in sources:
        by_name.setdefault(Path(source).stem.casefold(), source)
    found = []
    for source in sources:
        try:
            text = (repo_path / source).read_text(encoding="utf-8")
        except OSError:
            continue
        for target in WIKILINK.findall(text):
            other = by_name.get(Path(target.strip()).stem.casefold())
            if other and other != source:
                found.append((source, other))
    return found


def build(vectors: dict[str, np.ndarray], links=(), neighbours: int = 3, min_similarity: float = 0.6) -> dict:
    names = sorted(vectors)
    edges: dict[tuple[str, str], dict] = {}
    if len(names) > 1:
        matrix = np.stack([vectors[n] for n in names])
        similarity = matrix @ matrix.T
        np.fill_diagonal(similarity, -1)
        for row, name in enumerate(names):
            for column in np.argsort(similarity[row])[::-1][:neighbours]:
                score = float(similarity[row, column])
                if score < min_similarity:
                    break
                pair = tuple(sorted((name, names[column])))
                edges[pair] = {"a": pair[0], "b": pair[1], "kind": "semantic", "weight": round(score, 3)}
    for source, target in links:
        if source in vectors and target in vectors:
            pair = tuple(sorted((source, target)))
            # A link outranks a similarity between the same two notes.
            edges[pair] = {"a": pair[0], "b": pair[1], "kind": "link", "weight": 1.0}
    degree: dict[str, int] = {}
    for edge in edges.values():
        degree[edge["a"]] = degree.get(edge["a"], 0) + 1
        degree[edge["b"]] = degree.get(edge["b"], 0) + 1
    nodes = [
        {"id": n, "title": Path(n).stem, "folder": str(Path(n).parent) if Path(n).parent != Path(".") else "", "degree": degree.get(n, 0)}
        for n in names
    ]
    return {"nodes": nodes, "edges": sorted(edges.values(), key=lambda e: (e["a"], e["b"]))}


def exclude_filter(vectors: dict, exclude=DEFAULT_EXCLUDE) -> dict:
    return {s: v for s, v in vectors.items() if not _excluded(s, exclude)}
