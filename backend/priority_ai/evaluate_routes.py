"""Real CPU-model evaluation of internal binary routes, including required examples."""
import json
from pathlib import Path
from priority_ai.classifier import PriorityClassifier, VERSION
from priority_ai.learning import binary_metrics


def main():
    folder = Path(__file__).parent
    source = json.loads((folder / "evaluation_data.json").read_text(encoding="utf-8"))
    language_codes = {"English": "en", "Urdu": "ur", "Roman Urdu": "roman_ur"}
    rows = [{"text": text, "language": language_codes[language], "label": "URGENT" if level in {"HIGH", "CRITICAL"} else "STANDARD", "required": False}
            for language, levels in source["examples"].items() for level, texts in levels.items() for text in texts]
    required = {"en": [("Urgent need of projector", "URGENT"), ("The projector needs routine maintenance next month", "STANDARD"), ("This is not urgent; please check the projector next week", "STANDARD")],
                "ur": [("پروجیکٹر کی فوری ضرورت ہے", "URGENT"), ("پروجیکٹر کی اگلے مہینے دیکھ بھال چاہیے", "STANDARD"), ("فوری نہیں، پروجیکٹر اگلے ہفتے دیکھ لیں", "STANDARD")],
                "roman_ur": [("Projector abhi chahiye", "URGENT"), ("Projector ki agle mahine maintenance kar dein", "STANDARD"), ("Urgent nahi, projector agle hafte check kar dein", "STANDARD")]}
    rows += [{"text": text, "language": language, "label": label, "required": True} for language, examples in required.items() for text, label in examples]
    classifier = PriorityClassifier()
    if not classifier.load():
        raise SystemExit("Pinned model unavailable: " + str(classifier.error))
    predictions = []
    for row in rows:
        result = classifier.infer(row["text"][:100], row["text"], "University concern")
        predictions.append({**row, "predicted": result["escalation_route"].upper(),
                            "review_status": result["priority_review_status"], "uncalibrated_model_score": result["ai_priority_score"]})
    report = {"provenance": "57 synthetic examples: 48 previously frozen four-class examples mapped to two routes, plus 9 required contextual projector examples (3/language). No operational labels or private data. Projector cases are specification checks, not held-out generalization evidence.",
              "version": VERSION, "size": len(rows), "predictions": predictions, "metrics": {}}
    for language in ("all", *language_codes.values()):
        group = predictions if language == "all" else [r for r in predictions if r["language"] == language]
        report["metrics"][language] = binary_metrics(group, [r["predicted"] == "URGENT" for r in group])
    report["required_examples_passed"] = all(r["label"] == r["predicted"] for r in predictions if r["required"])
    (folder / "route_evaluation_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Internal route evaluation", "", report["provenance"], "", f"Model policy: `{VERSION}`", "", f"Required projector cases passed: {report['required_examples_passed']}", "",
             "| Language | Size | Urgent recall | Standard recall | Macro F1 |", "|---|---:|---:|---:|---:|"]
    for language, values in report["metrics"].items():
        lines.append(f"| {language} | {values['support']} | {values['urgent_recall']:.3f} | {values['standard_recall']:.3f} | {values['macro_f1']:.3f} |")
    for language, values in report["metrics"].items():
        lines += ["", f"## {language}", "", "Confusion matrix: actual rows and predicted columns STANDARD, URGENT.", "", "```", *[str(row) for row in values["confusion_matrix_actual_standard_urgent"]], "```", "", "Urgent false negatives:"]
        lines += ["- " + text for text in values["false_negatives"]] or ["- None in this synthetic sample."]
    (folder / "ROUTE_EVALUATION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"required_examples_passed": report["required_examples_passed"], "metrics": report["metrics"]}, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
