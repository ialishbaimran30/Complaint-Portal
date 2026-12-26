"""Offline verified-label calibration. JSON artifacts only: no pickle/code loading.

Nothing trains on submission. Predictions, acceptance and escalation are never
labels. An operator must independently verify and anonymize each imported row.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
from priority_ai.context import MIN_URGENT_SCORE, ROUTING_POLICY, urgent_decision

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / ".priority_models"
LANGUAGES = ("en", "ur", "roman_ur")


def root():
    path = Path(os.getenv("PRIORITY_MODELS_PATH", str(ARTIFACTS)))
    return path if path.is_absolute() else ROOT / path


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def version_path(version):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", version) or version == "base":
        raise ValueError("Use a version containing only letters, digits, underscores or hyphens; 'base' is reserved.")
    return root() / version


def anonymize(text):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email removed]", text)
    text = re.sub(r"\b(?:UV-[A-Za-z0-9-]+|\d{4}[A-Za-z]{1,5}\d+|(?:\+?92|0)3\d[\d\s-]{8,12})\b", "[identifier removed]", text)
    return text


def validate_row(row):
    allowed = {"text", "label", "language", "split", "independently_verified", "anonymized", "verifier", "source"}
    if set(row) - allowed:
        raise ValueError("Unexpected fields: dataset must exclude identities, attachments, complaint IDs and private notes.")
    if row.get("label") not in {"URGENT", "STANDARD"} or row.get("language") not in LANGUAGES:
        raise ValueError("Supply URGENT/STANDARD and en/ur/roman_ur.")
    if row.get("split") not in {"train", "validation", "test"}:
        raise ValueError("A frozen train/validation/test split is required.")
    if row.get("independently_verified") is not True or row.get("anonymized") is not True:
        raise ValueError("Independent human verification and anonymization attestations are required.")
    if row.get("source") not in {"independent_human", "independently_verified_audit"} or not re.fullmatch(r"[A-Za-z0-9_-]{2,40}", row.get("verifier", "")):
        raise ValueError("Record a permitted independent source and opaque verifier alias (no identity/email).")
    text = row.get("text", "").strip()
    if not text or len(text) > 20000 or anonymize(text) != text:
        raise ValueError("Remove personal identifiers and provide non-blank anonymized text.")
    return {**row, "text": text}


def import_rows(source, destination):
    rows = [validate_row(json.loads(line)) for line in source.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    by_hash = {}
    if destination.exists():
        for line in destination.read_text(encoding="utf-8").splitlines():
            row = validate_row(json.loads(line)); by_hash[hashlib.sha256(row["text"].casefold().encode()).hexdigest()] = row
    for row in rows:
        key = hashlib.sha256(row["text"].casefold().encode()).hexdigest()
        previous = by_hash.get(key)
        if previous and (previous["label"] != row["label"] or previous["split"] != row["split"]):
            raise ValueError("Conflicting duplicate text/label or cross-split leakage; reconcile offline before import.")
        by_hash[key] = row
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(".tmp")
    temp.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in by_hash.values()), encoding="utf-8")
    temp.replace(destination)
    with destination.with_suffix(".audit.jsonl").open("a", encoding="utf-8") as output:
        output.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "imported": len(rows),
                                "total": len(by_hash), "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}) + "\n")
    return len(by_hash)


def binary_metrics(rows, predictions):
    tp = sum(r["label"] == "URGENT" and p for r, p in zip(rows, predictions))
    fn = sum(r["label"] == "URGENT" and not p for r, p in zip(rows, predictions))
    fp = sum(r["label"] == "STANDARD" and p for r, p in zip(rows, predictions))
    tn = len(rows) - tp - fn - fp
    urgent_f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0
    standard_f1 = 2 * tn / (2 * tn + fp + fn) if 2 * tn + fp + fn else 0
    return {"urgent_recall": tp / (tp + fn) if tp + fn else 0,
            "standard_recall": tn / (tn + fp) if tn + fp else 0, "macro_f1": (urgent_f1 + standard_f1) / 2,
            "confusion_matrix_actual_standard_urgent": [[tn, fp], [fn, tp]], "support": len(rows),
            "false_negatives": [r["text"] for r, p in zip(rows, predictions) if r["label"] == "URGENT" and not p]}


def score(artifact, text):
    text = " ".join(text.casefold().split())
    counts = Counter(text[start:start + n] for n in (3, 4, 5) for start in range(max(0, len(text) - n + 1)))
    vector = {artifact["vocabulary"][gram]: count for gram, count in counts.items() if gram in artifact["vocabulary"]}
    weighted = {index: count * artifact["idf"][index] for index, count in vector.items()}
    norm = math.sqrt(sum(v * v for v in weighted.values())) or 1
    logit = artifact["intercept"] + sum(artifact["coefficients"][index] * value / norm for index, value in weighted.items())
    return 1 / (1 + math.exp(-max(-700, min(700, logit))))


def evaluate(dataset, artifact):
    if hashlib.sha256(dataset.read_bytes()).hexdigest() != artifact["dataset_sha256"]:
        raise ValueError("Evaluation dataset must match the candidate's frozen train/validation/test manifest.")
    rows = [validate_row(json.loads(line)) for line in dataset.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    report = {"version": artifact["version"], "dataset_sha256": artifact["dataset_sha256"], "decision_policy":ROUTING_POLICY, "metrics": {}}
    for split in ("validation", "test"):
        heldout = [r for r in rows if r["split"] == split]
        for language in ("all", *LANGUAGES):
            group = heldout if language == "all" else [r for r in heldout if r["language"] == language]
            report["metrics"][f"{split}/{language}"] = binary_metrics(group, [urgent_decision(score(artifact,r['text']),r['text'],artifact['threshold']) for r in group])
    report["passes"] = all(m["urgent_recall"] >= .95 and m["standard_recall"] >= .75 and m["macro_f1"] >= .85 for m in report["metrics"].values())
    return report


def fit_artifact(training, version, digest, regularization=1):
    """Shared JSON-only character NLP fit for verified and synthetic datasets."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    vectorizer = TfidfVectorizer(analyzer='char', ngram_range=(3, 5), max_features=20000,
        lowercase=True, preprocessor=lambda s: ' '.join(s.casefold().split()))
    classifier = LogisticRegression(class_weight='balanced', random_state=71, max_iter=1000, C=regularization)
    classifier.fit(vectorizer.fit_transform([r['text'] for r in training]), [r['label'] == 'URGENT' for r in training])
    return {'type':'char_ngram_logistic_v1','version':version,'dataset_sha256':digest,'decision_policy':ROUTING_POLICY,
            'vocabulary':{k:int(v) for k,v in vectorizer.vocabulary_.items()},'idf':vectorizer.idf_.tolist(),
            'coefficients':classifier.coef_[0].tolist(),'intercept':float(classifier.intercept_[0]),'threshold':MIN_URGENT_SCORE}


def train(dataset, version):
    rows = [validate_row(json.loads(line)) for line in dataset.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if len({" ".join(r["text"].casefold().split()) for r in rows}) != len(rows):
        raise ValueError("Duplicate or cross-split text detected.")
    counts = Counter((r["split"], r["language"], r["label"]) for r in rows)
    gaps = [f"{split}/{language}/{label}: {counts[split, language, label]}/{minimum}" for split, minimum in
            [("train", 20), ("validation", 5), ("test", 5)] for language in LANGUAGES for label in ("URGENT", "STANDARD")
            if counts[split, language, label] < minimum]
    if gaps:
        raise ValueError("Insufficient independently verified data (at least 180 balanced examples required): " + "; ".join(gaps))
    directory = version_path(version)
    digest = hashlib.sha256(dataset.read_bytes()).hexdigest()
    if (directory / "model.json").exists():
        existing = json.loads((directory / "model.json").read_text(encoding="utf-8"))
        if existing["dataset_sha256"] != digest:
            raise ValueError("Versions are immutable; choose a new version for changed data.")
        return json.loads((directory / "evaluation.json").read_text(encoding="utf-8"))
    training = [r for r in rows if r["split"] == "train"]
    artifact = fit_artifact(training, version, digest)
    report = {"version": version, "dataset_sha256": digest, "decision_policy":ROUTING_POLICY, "counts": {"/".join(k): v for k, v in counts.items()}, "metrics": {}}
    for split in ("validation", "test"):
        heldout = [r for r in rows if r["split"] == split]
        for language in ("all", *LANGUAGES):
            group = heldout if language == "all" else [r for r in heldout if r["language"] == language]
            report["metrics"][f"{split}/{language}"] = binary_metrics(group, [urgent_decision(score(artifact,r['text']),r['text'],artifact['threshold']) for r in group])
    # Fixed promotion gates; never tune on the test split. No inference outcome is a label.
    report["passes"] = all(m["urgent_recall"] >= .95 and m["standard_recall"] >= .75 and m["macro_f1"] >= .85 for m in report["metrics"].values())
    write_json(directory / "model.json", artifact)
    write_json(directory / "evaluation.json", report)
    return report


def promote(version, rollback=False):
    registry_path = root() / "registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8")) if registry_path.exists() else {"active": "base", "history": []}
    if version != "base":
        directory = version_path(version)
        report = json.loads((directory / "evaluation.json").read_text(encoding="utf-8"))
        artifact = json.loads((directory / "model.json").read_text(encoding="utf-8"))
        if artifact.get("version") != version or artifact.get("dataset_sha256") != report.get("dataset_sha256"):
            raise ValueError("Candidate evaluation does not match the immutable model/data version.")
        if not report.get("passes"):
            raise ValueError("Candidate did not pass held-out evaluation gates; current model remains active.")
        if report.get('decision_policy')!=ROUTING_POLICY:
            raise ValueError('Re-evaluate this candidate under the current routing policy before promotion.')
    if rollback and version not in {"base", *[entry["to"] for entry in registry["history"]]}:
        raise ValueError("Rollback target must have been explicitly promoted previously.")
    registry["history"].append({"at": datetime.now(timezone.utc).isoformat(), "from": registry["active"], "to": version,
                                "action": "rollback" if rollback else "promote"})
    registry["active"] = version
    write_json(registry_path, registry)
    return registry


@lru_cache(maxsize=1)
def active_model():
    registry = root() / "registry.json"
    if not registry.exists():
        return None
    version = json.loads(registry.read_text(encoding="utf-8"))["active"]
    return None if version == "base" else json.loads((version_path(version) / "model.json").read_text(encoding="utf-8"))


def apply_active_candidate(result, title, description):
    try:
        artifact = active_model()
        if not artifact or result.get("priority_level") is None:
            return result
        value = score(artifact, title + "\n" + description)
        text=title+'\n'+description
        uncertain = .35 <= value <= .65
        urgent=urgent_decision(value,text,artifact['threshold'])
        return {**result, "escalation_route": "urgent" if urgent else "standard",
                "priority_review_status": "pending" if uncertain else "calibrated",
                "model_version": result["model_version"] + ";" + artifact["version"],
                "ai_priority_reason": result["ai_priority_reason"] + f" Verified-label calibration layer: {artifact['version']}; uncalibrated score {value:.4f}."}
    except Exception:
        return {**result, "priority_review_status": "pending",
                "ai_priority_reason": result["ai_priority_reason"] + " Promoted calibration unavailable; original contextual decision retained for internal review."}


def collect(identity, output):
    """Operator-only, local draft export. All names still require manual removal.

    An audited override is only a proposed label until independently verified.
    No audit notes, reviewer identities, attachments or student profile are read.
    """
    from auth import SessionLocal
    from complaints import Complaint
    from priority_ai.models import PriorityAudit
    from sqlalchemy import select
    with SessionLocal() as db:
        complaint = db.get(Complaint, identity)
        if complaint is None:
            raise ValueError("Complaint not found")
        audit = db.scalar(select(PriorityAudit).where(PriorityAudit.complaint_id == identity).order_by(PriorityAudit.id.desc()).limit(1))
        draft = {"text": anonymize(complaint.title + "\n" + complaint.description),
                 "label": ("URGENT" if audit.new_priority in {"HIGH", "CRITICAL", "URGENT"} else "STANDARD") if audit else "",
                 "language": "", "split": "", "independently_verified": False, "anonymized": False,
                 "verifier": "", "source": "independently_verified_audit" if audit else "independent_human"}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(draft, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Draft only: manually remove names/locations identifying people and verify urgency independently before import.")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    imp = commands.add_parser("import"); imp.add_argument("source", type=Path); imp.add_argument("--dataset", type=Path, required=True)
    fit = commands.add_parser("train"); fit.add_argument("--dataset", type=Path, required=True); fit.add_argument("--version", required=True)
    ev = commands.add_parser("evaluate"); ev.add_argument("--version", required=True); ev.add_argument("--dataset", type=Path, required=True)
    for name in ("promote", "rollback"):
        child = commands.add_parser(name); child.add_argument("--version", required=True)
    draft = commands.add_parser("collect"); draft.add_argument("--complaint-id", type=int, required=True); draft.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "collect":
            collect(args.complaint_id, args.output); return
        if args.command == "import":
            print("Verified examples:", import_rows(args.source, args.dataset)); return
        if args.command == "train":
            result = train(args.dataset, args.version)
        elif args.command == "evaluate":
            directory = version_path(args.version)
            result = evaluate(args.dataset, json.loads((directory / "model.json").read_text(encoding="utf-8")))
            write_json(directory / "evaluation.json", result)
        else:
            result = promote(args.version, rollback=args.command == "rollback")
        print(json.dumps(result, ensure_ascii=True, indent=2))
    except (ValueError, FileNotFoundError) as error:
        raise SystemExit(str(error))


if __name__ == "__main__":
    main()
