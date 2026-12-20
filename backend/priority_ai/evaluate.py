"""Run pinned CPU inference on frozen synthetic examples, without database access."""
import argparse
import json
from pathlib import Path
from priority_ai.classifier import LABELS, VERSION, PriorityClassifier


def metrics(rows):
    matrix = [[sum(r["expected"] == actual and r["predicted"] == predicted for r in rows)
               for predicted in LABELS] for actual in LABELS]
    per_class = {}
    for index, level in enumerate(LABELS):
        tp = matrix[index][index]
        support = sum(matrix[index])
        predicted = sum(row[index] for row in matrix)
        precision, recall = tp / predicted if predicted else 0, tp / support if support else 0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
        per_class[level] = {"precision": precision, "recall": recall, "f1": f1, "support": support}
    return {"per_class": per_class, "macro_f1": sum(c["f1"] for c in per_class.values()) / 4,
            "confusion_matrix_actual_rows_predicted_columns": matrix, "label_order": list(LABELS),
            "critical_false_negatives": [r for r in rows if r["expected"] == "CRITICAL" and r["predicted"] != "CRITICAL"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    directory = Path(__file__).parent
    data = json.loads((directory / "evaluation_data.json").read_text(encoding="utf-8"))
    instance = PriorityClassifier()
    if not instance.load(download=args.download):
        raise SystemExit("Pinned model unavailable: " + str(instance.error))
    results = []
    for language, levels in data["examples"].items():
        for level, texts in levels.items():
            for index, text in enumerate(texts):
                result = instance.infer(text[:100], text, "University concern")
                results.append({"id": f"{language}-{level}-{index + 1}", "language": language, "text": text,
                                "expected": level, "predicted": result["priority_level"],
                                "uncalibrated_score": result["ai_priority_score"], "review_status": result["priority_review_status"]})
    report = {"provenance": data["provenance"], "model_version": VERSION, "size": len(results),
              "overall": metrics(results), "by_language": {language: metrics([r for r in results if r["language"] == language]) for language in data["examples"]},
              "predictions": results}
    (directory / "evaluation_results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Real-model synthetic evaluation", "", data["provenance"], "", f"Model: `{VERSION}`", ""]
    for title, block in [("All languages", report["overall"]), *report["by_language"].items()]:
        lines += [f"## {title}", "", f"Macro F1: {block['macro_f1']:.3f}", "", "| Class | Precision | Recall | F1 | Support |", "|---|---:|---:|---:|---:|"]
        for level, values in block["per_class"].items():
            lines.append(f"| {level} | {values['precision']:.3f} | {values['recall']:.3f} | {values['f1']:.3f} | {values['support']} |")
        lines += ["", "Confusion matrix: actual rows, predicted columns; LOW, MEDIUM, HIGH, CRITICAL.", "", "```", *[str(row) for row in block["confusion_matrix_actual_rows_predicted_columns"]], "```", "", "CRITICAL false negatives:", ""]
        lines += [f"- {r['id']}: predicted {r['predicted']} ({r['uncalibrated_score']:.3f}); {r['text']}" for r in block["critical_false_negatives"]] or ["- None in this small synthetic sample."]
        lines.append("")
    (directory / "EVALUATION.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"size": len(results), "macro_f1": report["overall"]["macro_f1"], "critical_recall": report["overall"]["per_class"]["CRITICAL"]["recall"], "by_language_macro_f1": {k: v["macro_f1"] for k, v in report["by_language"].items()}}, indent=2))


if __name__ == "__main__":
    main()
