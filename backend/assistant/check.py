"""Live local-only synthetic connection check: python -m assistant.check."""
import importlib.metadata
from uuid import uuid4
import httpx
from dotenv import load_dotenv
from assistant import config, ollama


def main():
    load_dotenv(config.ROOT / ".env", override=False)
    import chromadb
    from chromadb.config import Settings
    print("ChromaDB", importlib.metadata.version("chromadb"), "import OK", flush=True)
    response = httpx.get(config.ollama_url() + "/api/tags", timeout=10, trust_env=False)
    response.raise_for_status()
    names = {model["name"] for model in response.json()["models"]}
    print("Installed Ollama models:", ", ".join(sorted(names)), flush=True)
    for model in (config.chat_model(), config.embed_model()):
        if model not in names and model + ":latest" not in names:
            raise RuntimeError(f"Required model is missing: {model}; run ollama pull {model}")
    failures = []
    try:
        print("Checking constrained chat...", flush=True)
        answer = ollama.answer({"question_en": "How do I file a complaint?", "en": [
            "Open Dashboard, select File a complaint, choose a category and submit the required details."]}, "en")
        print("Chat OK:", answer, flush=True)
    except Exception as error:
        failures.append("chat")
        print("Chat FAILED:", type(error).__name__, str(error), flush=True)
    snippets = ["To file a complaint, open Dashboard, select File a complaint, choose a category and submit the required details.",
                "To edit a profile, open My Account and Edit Profile, fill the required name and phone, then save changes."]
    vectors = ollama.embed(snippets)
    query = ollama.embed(["How do I file a complaint?"], query=True)
    client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
    name = "univoice_connection_" + uuid4().hex
    collection = client.create_collection(name, embedding_function=None, metadata={"hnsw:space": "cosine"})
    try:
        collection.add(ids=["filing", "profile"], documents=snippets, embeddings=vectors)
        result = collection.query(query_embeddings=query, n_results=2)
        assert result["ids"][0][0] == "filing", result["ids"]
        print("Embedding/retrieval OK:", len(vectors[0]), "dimensions;", result["ids"][0], flush=True)
    finally:
        client.delete_collection(name)
    if failures:
        raise SystemExit("Local check incomplete: " + ", ".join(failures))
    print("PASS: local chat, /api/embed and temporary Chroma retrieval.", flush=True)


if __name__ == "__main__":
    main()
