import time

import httpx

from app.config import OLLAMA_HOST, EMBED_MODEL

# Ollama sometimes answers 500 while it swaps models on the GPU; a pause and
# another try nearly always works.
RETRY_PAUSES = (3, 10, 30)


def embed(text: str) -> list[float]:
    for pause in (*RETRY_PAUSES, None):
        try:
            response = httpx.post(
                f"{OLLAMA_HOST}/api/embeddings",
                json={"model": EMBED_MODEL, "prompt": text},
                timeout=60.0,
            )
            response.raise_for_status()
            return response.json()["embedding"]
        except (httpx.HTTPStatusError, httpx.TransportError):
            if pause is None:
                raise
            time.sleep(pause)
