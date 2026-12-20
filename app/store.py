"""The Chroma index, shared on disk between two processes: the long-running API
reads it while the hourly vault-sync job rewrites it. An open client doesn't
notice another process's writes: get() raises "Error finding id" and searches
keep answering from the old index. So reads reopen the client when the database
file has changed, and once more if Chroma still fails."""

import os
import threading
import time

import chromadb
from chromadb.errors import InternalError

from app.config import CHROMA_DIR, COLLECTION_NAME

READ_ATTEMPTS = 3
RETRY_SECONDS = 1.0

_lock = threading.RLock()  # a reload must not close the client under another request
_client = None
_collection = None
_opened_at = None


def _index_version():
    try:
        stat = os.stat(os.path.join(CHROMA_DIR, "chroma.sqlite3"))
    except FileNotFoundError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _close() -> None:
    global _client, _collection
    if _client is not None:
        _client.close()
    _client = _collection = None


def _get_collection():
    global _client, _collection, _opened_at
    if _collection is None:
        _opened_at = _index_version()  # before opening, so a write during it isn't missed
        _client = chromadb.PersistentClient(path=CHROMA_DIR)
        _collection = _client.get_or_create_collection(COLLECTION_NAME)
    return _collection


def _read(operation):
    with _lock:
        if _index_version() != _opened_at:
            _close()
        for attempt in range(1, READ_ATTEMPTS + 1):
            try:
                return operation(_get_collection())
            except InternalError:
                _close()
                if attempt == READ_ATTEMPTS:
                    raise
                time.sleep(RETRY_SECONDS)  # the sync may be mid-write


def add_chunks(ids: list[str], embeddings: list[list[float]], documents: list[str], metadatas: list[dict]) -> None:
    with _lock:
        _get_collection().add(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)


def delete_by_source(source: str) -> None:
    with _lock:
        _get_collection().delete(where={"source": source})


def query(embedding: list[float], top_k: int = 5) -> list[dict]:
    result = _read(lambda c: c.query(query_embeddings=[embedding], n_results=top_k))
    matches = []
    for document, metadata, distance in zip(
        result["documents"][0], result["metadatas"][0], result["distances"][0]
    ):
        matches.append({"text": document, "source": metadata.get("source"), "distance": distance})
    return matches


def all_embeddings() -> tuple[list[str], list[list[float]]]:
    """Every chunk's note path and embedding."""
    result = _read(lambda c: c.get(include=["embeddings", "metadatas"]))
    sources, embeddings = [], []
    for metadata, embedding in zip(result["metadatas"], result["embeddings"]):
        if metadata and metadata.get("source"):
            sources.append(metadata["source"])
            embeddings.append(embedding)
    return sources, embeddings
