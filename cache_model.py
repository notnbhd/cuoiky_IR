"""Download and cache both the embedding model and the reranker model.

Run this ONCE while you have internet access so that both models
are available locally for offline use.
"""

from sentence_transformers import CrossEncoder, SentenceTransformer

from config import EMBED_MODEL_NAME, RERANKER_MODEL_NAME

def main() -> None:
    # --- Cache the embedding model ---
    print(f"Caching embedding model: {EMBED_MODEL_NAME} ...")
    embedder = SentenceTransformer(EMBED_MODEL_NAME)
    embedder.encode(["ping"], normalize_embeddings=True)
    print("  ✓ Embedding model cached.\n")

    # --- Cache the reranker model ---
    print(f"Caching reranker model: {RERANKER_MODEL_NAME} ...")
    reranker = CrossEncoder(RERANKER_MODEL_NAME, max_length=512)
    reranker.predict([("ping", "pong")])
    print("  ✓ Reranker model cached.\n")

    print("All models cached successfully. You can now run offline.")


if __name__ == "__main__":
    main()
