import csv
from pathlib import Path
from app import classify_complaint

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    classification_report,
    confusion_matrix,
    ConfusionMatrixDisplay
)

import matplotlib.pyplot as plt

# Dataset paths
base_path = Path(__file__).parent

training_path = base_path / "complaints_dataset.csv"
testing_path = base_path / "final_test_dataset.csv"

# Load training dataset
with open(training_path, encoding="utf-8") as file:
    training_data = list(csv.DictReader(file))

# Load independent testing dataset
with open(testing_path, encoding="utf-8-sig") as file:
    reader = csv.DictReader(file)
    reader.fieldnames = [
        name.strip() for name in reader.fieldnames
    ]
    testing_data = list(reader)

# Actual and predicted categories
y_true = [row["category"] for row in testing_data]

y_pred = [
    classify_complaint(row["description"])
    for row in testing_data
]

# Calculate evaluation metrics
accuracy = accuracy_score(y_true, y_pred)

precision = precision_score(
    y_true, y_pred, average="macro", zero_division=0
)

recall = recall_score(
    y_true, y_pred, average="macro", zero_division=0
)

f1 = f1_score(
    y_true, y_pred, average="macro", zero_division=0
)

# Display results
print("=== SolveX Final AI Model Evaluation ===")
print("Dataset Type: Synthetic Labelled Data")
print("Training Samples:", len(training_data))
print("Testing Samples:", len(testing_data))

print(f"Accuracy: {accuracy * 100:.2f}%")
print(f"Precision: {precision * 100:.2f}%")
print(f"Recall: {recall * 100:.2f}%")
print(f"F1-score: {f1 * 100:.2f}%")

print("\nClassification Report:")
print(classification_report(
    y_true, y_pred, zero_division=0
))

# Correct and incorrect predictions
correct = sum(a == b for a, b in zip(y_true, y_pred))

print("Correct Predictions:", correct)
print("Incorrect Predictions:", len(y_true) - correct)

# Save individual predictions
with open(
    base_path / "final_predictions.csv",
    "w", newline="", encoding="utf-8"
) as file:

    writer = csv.writer(file)

    writer.writerow([
        "Description",
        "Actual Category",
        "Predicted Category",
        "Result"
    ])

    for row, actual, predicted in zip(
        testing_data, y_true, y_pred
    ):
        writer.writerow([
            row["description"],
            actual,
            predicted,
            "Correct" if actual == predicted else "Incorrect"
        ])

# Save evaluation metrics
with open(
    base_path / "final_evaluation_results.csv",
    "w", newline="", encoding="utf-8"
) as file:

    writer = csv.writer(file)

    writer.writerow(["Metric", "Result"])
    writer.writerow(["Training Samples", len(training_data)])
    writer.writerow(["Testing Samples", len(testing_data)])
    writer.writerow(["Accuracy (%)", round(accuracy * 100, 2)])
    writer.writerow(["Precision (%)", round(precision * 100, 2)])
    writer.writerow(["Recall (%)", round(recall * 100, 2)])
    writer.writerow(["F1-score (%)", round(f1 * 100, 2)])

# Confusion Matrix
labels = ["Billing", "Service", "Technical"]

cm = confusion_matrix(
    y_true, y_pred, labels=labels
)

print("\nConfusion Matrix:")
print(cm)

display = ConfusionMatrixDisplay(
    confusion_matrix=cm,
    display_labels=labels
)

display.plot(cmap="Blues")

plt.title("SolveX - Final Confusion Matrix")
plt.tight_layout()

plt.savefig(
    base_path / "final_confusion_matrix.png",
    dpi=300
)

print("\nEvaluation files saved successfully!")

plt.show()