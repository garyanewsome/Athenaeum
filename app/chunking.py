import re

MAX_CHUNK_CHARS = 1500


def _pieces(text: str) -> list[str]:
    """Pieces no longer than the limit: by blank line, then line by line, then
    (for one huge line) at the last space before the limit. Lists written with
    single newlines (a Kanban board) used to stay one enormous chunk, which the
    embedding model refuses."""
    pieces = []
    for paragraph in text.split("\n\n"):
        if len(paragraph) <= MAX_CHUNK_CHARS:
            pieces.append(paragraph)
            continue
        for line in paragraph.split("\n"):
            while len(line) > MAX_CHUNK_CHARS:
                cut = line.rfind(" ", 0, MAX_CHUNK_CHARS)
                cut = cut if cut > MAX_CHUNK_CHARS // 2 else MAX_CHUNK_CHARS
                pieces.append(line[:cut].rstrip())
                line = line[cut:].lstrip()
            pieces.append(line)
    return pieces


def chunk_markdown(text: str) -> list[str]:
    """Split on markdown headers first (keeps notes' own structure), then
    further split any section that's still too long, never past the limit."""
    sections = re.split(r"\n(?=#{1,6} )", text.strip())

    chunks = []
    for section in sections:
        section = section.strip()
        if not section:
            continue
        if len(section) <= MAX_CHUNK_CHARS:
            chunks.append(section)
            continue

        current = ""
        for piece in _pieces(section):
            # Pieces from one paragraph were split on single newlines, so they
            # are joined back with one; whole paragraphs with a blank line.
            joined = f"{current}\n{piece}" if current else piece
            if len(joined) <= MAX_CHUNK_CHARS:
                current = joined
            else:
                if current:
                    chunks.append(current)
                current = piece
        if current:
            chunks.append(current)

    return chunks
