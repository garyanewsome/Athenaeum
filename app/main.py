from fastapi import FastAPI, Query
from pydantic import BaseModel

from pathlib import Path

from app import graph as vault_graph
from app.browse import list_notes
from app.config import VAULT_REPO_PATH
from app.embeddings import embed
from app.store import all_embeddings, query
from app.tasks import scan_open_tasks

app = FastAPI(title="Athenaeum")


class SearchRequest(BaseModel):
    query: str
    top_k: int = 5


class SearchMatch(BaseModel):
    text: str
    source: str | None
    distance: float


class SearchResponse(BaseModel):
    matches: list[SearchMatch]


class BrowseRequest(BaseModel):
    folder: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/search", response_model=SearchResponse)
def search(request: SearchRequest):
    query_embedding = embed(request.query)
    matches = query(query_embedding, top_k=request.top_k)
    return {"matches": matches}


@app.post("/browse")
def browse(request: BrowseRequest):
    return list_notes(request.folder)


@app.get("/tasks")
def tasks(extra: list[str] = Query(default=[])):
    return scan_open_tasks(extra)


@app.get("/graph")
def graph(
    neighbours: int = Query(default=3, ge=1, le=10),
    min_similarity: float = Query(default=0.6, ge=0, le=1),
    exclude: list[str] = Query(default=list(vault_graph.DEFAULT_EXCLUDE)),
):
    sources, embeddings = all_embeddings()
    vectors = vault_graph.exclude_filter(vault_graph.note_vectors(sources, embeddings), exclude)
    links = vault_graph.wikilinks(Path(VAULT_REPO_PATH), list(vectors))
    return vault_graph.build(vectors, links, neighbours, min_similarity)
