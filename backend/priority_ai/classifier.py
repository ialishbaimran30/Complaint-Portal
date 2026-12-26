"""Bounded local inference: bundled lightweight model or optional pinned NLI."""
import asyncio
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from priority_ai.context import ROUTING_POLICY, MIN_URGENT_SCORE, serious_context

MODEL_ID = "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli"
REVISION = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"
VERSION = f"{MODEL_ID}@{REVISION};context-v3;{ROUTING_POLICY}"
LABELS = {
    "LOW": "a routine issue with limited disruption",
    "MEDIUM": "an issue that needs attention without immediate intervention",
    "HIGH": "a serious disruption or significant risk requiring urgent review",
    "CRITICAL": "an immediate safety threat requiring immediate human attention",
}


def pending(reason,title='',description=''):
    text=title.strip()+'\n'+description.strip()
    return {"priority_level": None, "ai_priority_score": None, "ai_priority_reason": reason,
            "ai_classified_at": None, "priority_review_status": "pending", "model_version": 'univoice-char-logreg-synthetic-v3;'+ROUTING_POLICY if os.getenv('PRIORITY_CLASSIFIER_BACKEND','lightweight')=='lightweight' else VERSION,
            "escalation_route": "urgent" if serious_context(text) else "standard"}


def select_result(scores, title, category):
    import math
    if set(scores) != set(LABELS) or any(not math.isfinite(value) or not 0 <= value <= 1 for value in scores.values()):
        return pending("Invalid AI scores; human priority review required.",title)
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    level, score = ranked[0]
    uncertain = score < float(os.getenv("PRIORITY_MIN_SCORE", ".55")) or score - ranked[1][1] < float(os.getenv("PRIORITY_MIN_MARGIN", ".10"))
    mandatory_review = os.getenv("PRIORITY_REQUIRE_HUMAN_REVIEW", "false").lower() == "true"
    review = mandatory_review or uncertain or level in {"HIGH", "CRITICAL"}
    reason = f"{category}: contextual comparison selected {level} ({LABELS[level]}). Submitted text excerpt: {title[:100]!r}. Uncalibrated model score."
    if review:
        reason += " Human priority review required" + (" because the score or margin is uncertain." if uncertain else ".")
    return {"priority_level": level, "ai_priority_score": float(score), "ai_priority_reason": reason,
            "ai_classified_at": datetime.now(timezone.utc), "priority_review_status": "pending" if review else "auto_classified", "model_version": VERSION,
            "escalation_route": "urgent" if level in {"HIGH", "CRITICAL"} and score>=MIN_URGENT_SCORE else "standard"}


class PriorityClassifier:
    def __init__(self):
        self.model = self.tokenizer = None
        self.lightweight = None
        self.attempted = False
        self.error = None
        self.load_lock = threading.Lock()
        self.slot = threading.BoundedSemaphore(1)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="univoice-priority")

    def load(self, download=False):
        with self.load_lock:
            if self.attempted:
                return self.model is not None
            self.attempted = True
            if os.getenv("PRIORITY_MODEL_ENABLED", "true").lower() != "true":
                self.error = "disabled"
                return False
            try:
                if os.getenv('PRIORITY_CLASSIFIER_BACKEND','lightweight') == 'lightweight':
                    from priority_ai.lightweight import load_model
                    self.lightweight = self.model = load_model()
                    return True
                import torch
                from transformers import AutoTokenizer, AutoModelForSequenceClassification
                torch.set_num_threads(max(1, int(os.getenv("PRIORITY_CPU_THREADS", "2"))))
                self.tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=REVISION, trust_remote_code=False, local_files_only=not download)
                self.model = AutoModelForSequenceClassification.from_pretrained(MODEL_ID, revision=REVISION,
                    trust_remote_code=False, local_files_only=not download, use_safetensors=True).to("cpu").eval()
            except Exception as error:
                self.model = self.tokenizer = None
                self.error = type(error).__name__
            return self.model is not None

    def infer(self, title, description, category):
        if self.lightweight is not None:
            from priority_ai.lightweight import predict
            return predict(title,description,category,self.lightweight)
        import torch
        text = title.strip() + "\n\n" + description.strip()
        tokens = self.tokenizer(text, add_special_tokens=False)["input_ids"]
        if len(tokens) > 2048:
            return pending("Submitted text exceeds the bounded model input budget; human priority review required.",title,description)
        # Overlapping chunks preserve long Urdu narratives without silently
        # dropping a threat at the end. Hypotheses always receive full token room.
        chunks = [self.tokenizer.decode(tokens[start:start + 320]) for start in range(0, len(tokens), 256)]
        hypotheses = [f"This university complaint describes {description}." for description in LABELS.values()]
        entailment = next(index for name, index in self.model.config.label2id.items() if name.lower().startswith("entail"))
        logits = []
        with torch.inference_mode():
            for chunk in chunks:
                batch = self.tokenizer([chunk] * 4, hypotheses, return_tensors="pt", padding=True, truncation="only_first", max_length=512)
                logits.append(self.model(**batch).logits[:, entailment])
        values = torch.stack(logits).max(dim=0).values.softmax(dim=0).tolist()
        result = select_result(dict(zip(LABELS, values)), title, category)
        if serious_context(text):
            result.update(escalation_route='urgent',priority_review_status='pending')
        from priority_ai.context import apply_context
        result = apply_context(result, title, description)
        from priority_ai.learning import apply_active_candidate
        return apply_active_candidate(result, title, description)

    async def classify(self, title, description, category):
        if not title.strip() or not description.strip():
            raise ValueError("Title and description must be non-blank")
        if self.model is None:
            return pending("Local AI priority model unavailable; human priority review required.",title,description)
        if not self.slot.acquire(blocking=False):
            return pending("AI priority inference is busy; human priority review required.",title,description)
        def run():
            try:
                return self.infer(title, description, category)
            finally:
                self.slot.release()
        future = self.executor.submit(run)
        try:
            return await asyncio.wait_for(asyncio.shield(asyncio.wrap_future(future)), timeout=float(os.getenv("PRIORITY_TIMEOUT_SECONDS", "10")))
        except asyncio.TimeoutError:
            return pending("AI priority inference timed out; human priority review required.",title,description)
        except Exception:
            return pending("AI priority inference failed; human priority review required.",title,description)


classifier = PriorityClassifier()


if __name__ == "__main__":
    instance = PriorityClassifier()
    if not instance.load(download=True):
        raise SystemExit("Model download/load failed: " + str(instance.error))
    print("CPU model ready:", instance.lightweight['version'] if instance.lightweight else VERSION)
