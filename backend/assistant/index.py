"""python -m assistant.index: refresh only the curated help-guide collection."""
from assistant import config, ollama
from assistant.guides import document, fingerprint, load_guides

COLLECTION = "univoice_public_help_v1"


def client():
    import chromadb
    from chromadb.config import Settings
    return chromadb.PersistentClient(path=str(config.chroma_path()), settings=Settings(anonymized_telemetry=False))


def reindex(guides=None, store=None):
    guides = load_guides() if guides is None else guides
    store = client() if store is None else store
    collection = store.get_or_create_collection(COLLECTION, embedding_function=None,
        metadata={"hnsw:space": "cosine", "embed_model": config.embed_model()})
    if collection.metadata.get("embed_model") != config.embed_model():
        store.delete_collection(COLLECTION)
        collection = store.create_collection(COLLECTION, embedding_function=None,
            metadata={"hnsw:space": "cosine", "embed_model": config.embed_model()})
    previous = collection.get(include=["metadatas"])
    old = dict(zip(previous["ids"], previous["metadatas"]))
    changed = [guide for guide in guides if old.get(guide["id"], {}).get("hash") != fingerprint(guide)]
    # Finish all external embedding work before changing the stored index.
    vectors = ollama.embed([document(guide) for guide in changed]) if changed else []
    if changed:
        collection.upsert(ids=[guide["id"] for guide in changed], documents=[document(guide) for guide in changed],
            embeddings=vectors, metadatas=[{"role": guide["role"], "topic": guide["topic"], "hash": fingerprint(guide)} for guide in changed])
    stale = set(old) - {guide["id"] for guide in guides}
    if stale:
        collection.delete(ids=sorted(stale))
    return {"updated": len(changed), "removed": len(stale), "total": len(guides)}


def retrieve(role, guide):
    # Do not create an index while serving requests: a missing index uses fallback.
    if not config.chroma_path().exists():
        return False
    collection = client().get_collection(COLLECTION, embedding_function=None)
    if collection.metadata.get("embed_model") != config.embed_model():
        return False
    # Include one canonical public step so adjacent account/escalation guides
    # remain distinguishable as the manifest grows. Never embed user input.
    vectors = ollama.embed([guide["question_en"] + "\n" + guide["en"][0]], query=True)
    result = collection.query(query_embeddings=vectors, n_results=3, where={"role": role}, include=["metadatas"])
    # Trust only a current manifest ID/hash; never feed arbitrary index documents
    # to the model, even if a local collection was accidentally contaminated.
    return any(id_ == guide["id"] and meta.get("role") == role and meta.get("hash") == fingerprint(guide)
        for id_, meta in zip(result["ids"][0], result["metadatas"][0]))


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(config.ROOT / ".env", override=False)
    print(reindex())
