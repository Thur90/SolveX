from app import classify_complaint
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    classification_report
)

# Independent synthetic test samples
test_data = [
    # Billing
    ("My credit card was charged an extra fee", "Billing"),
    ("The invoice contains an incorrect amount", "Billing"),
    ("I still have not received my money back", "Billing"),
    ("My monthly bill is higher than expected", "Billing"),
    ("The payment was deducted from my bank account", "Billing"),
    ("I received two invoices for one purchase", "Billing"),
    ("There is an unexpected charge on my card", "Billing"),
    ("Please correct the amount on my bill", "Billing"),
    ("My transaction was unsuccessful", "Billing"),
    ("I need a refund for this purchase", "Billing"),

    # Technical
    ("The login page does not open", "Technical"),
    ("The application freezes every time I open it", "Technical"),
    ("I cannot access my online account", "Technical"),
    ("The website displays a blank screen", "Technical"),
    ("An error appears when I submit the form", "Technical"),
    ("The mobile app closes unexpectedly", "Technical"),
    ("The password reset link is broken", "Technical"),
    ("The system does not load properly", "Technical"),
    ("The download button does not work", "Technical"),
    ("I cannot upload a document to the website", "Technical"),

    # Service
    ("My order arrived three days late", "Service"),
    ("Nobody has responded to my request", "Service"),
    ("The support team has not contacted me", "Service"),
    ("The staff were rude during my visit", "Service"),
    ("My appointment was cancelled without notice", "Service"),
    ("The delivery is taking too long", "Service"),
    ("I received poor customer support", "Service"),
    ("My booking has not been confirmed", "Service"),
    ("The staff did not provide the requested assistance", "Service"),
    ("I am still waiting for someone to help me", "Service")
]

# Actual and predicted categories
y_true = [label for text, label in test_data]

y_pred = [
    classify_complaint(text)
    for text, label in test_data
]

# Evaluation results
print("=== SolveX AI Model Evaluation ===")
import csv
from pathlib import Path

with open(Path(__file__).parent / "complaints_dataset.csv",
          encoding="utf-8") as file:
    print("Training Samples:", sum(1 for row in csv.DictReader(file)))
print("Testing Samples:", len(test_data))

print(f"Accuracy: {accuracy_score(y_true, y_pred)*100:.2f}%")

print(f"Precision: {precision_score(y_true, y_pred, average='macro', zero_division=0)*100:.2f}%")

print(f"Recall: {recall_score(y_true, y_pred, average='macro', zero_division=0)*100:.2f}%")

print(f"F1-score: {f1_score(y_true, y_pred, average='macro', zero_division=0)*100:.2f}%")

print("\nClassification Report:")
print(classification_report(
    y_true, y_pred, zero_division=0
))