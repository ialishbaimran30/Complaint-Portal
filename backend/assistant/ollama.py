import json
import httpx
from assistant.config import ollama_url, chat_model, embed_model


def embed(texts, query=False):
    prefix = "search_query: " if query else "search_document: "
    response = httpx.post(ollama_url() + "/api/embed", json={"model": embed_model(),
        "input": [prefix + text for text in texts], "truncate": False}, timeout=30, trust_env=False)
    response.raise_for_status()
    vectors = response.json()["embeddings"]
    if len(vectors) != len(texts) or not vectors or not vectors[0]:
        raise ValueError("Ollama returned invalid embeddings")
    return vectors


def answer(guide, language):
    # Only this static guide/canonical question reaches the model. No user text,
    # chat history, complaint/profile data, attachments or SQL results are sent.
    steps = guide["ur" if language == "ur" else "en"]
    question = guide["question_ur" if language == "ur" else "question_en"]
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"], "additionalProperties": False}
    response = httpx.post(ollama_url() + "/api/chat", json={"model": chat_model(), "stream": False, "think": False,
        "format": schema, "options": {"temperature": 0, "num_ctx": 2048, "num_predict": 350},
        "messages": [{"role": "system", "content": "You are Ask UniVoice. Reply only with JSON containing answer. Give concise numbered steps using ONLY the supplied guide. Do not discuss your reasoning, invent facts or actions, add URLs, or claim to access records. "
            + ("Use simple Roman Urdu in Latin letters." if language == "ur" else "Use simple English.") + " /no_think"},
            {"role": "user", "content": question + "\nGUIDE:\n" + "\n".join(steps) + "\n/no_think"}]}, timeout=60, trust_env=False)
    response.raise_for_status()
    content = json.loads(response.json()["message"]["content"])["answer"].strip()
    if not content or len(content) > 3500 or any(marker in content.lower() for marker in ("<think", "http://", "https://", "the user", "i need to", "let me think", "priority", "priorities", "urgent", "urgency", "model score", "classifier", "classification", "override", "ترجیح")):
        raise ValueError("Model did not return a usable guide answer")
    return content
