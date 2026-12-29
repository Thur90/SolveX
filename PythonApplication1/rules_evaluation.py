import csv
from pathlib import Path

from app import (
    classify_complaint,
    analyze_sentiment,
    analyze_priority,
    assign_department
)

# Description, expected sentiment, priority, department
test_data = [
    ("My payment failed and I need help urgently.",
     "Negative", "Urgent", "Finance"),

    ("I am angry about the incorrect billing amount.",
     "Negative", "High", "Finance"),

    ("There is a problem with my refund.",
     "Negative", "Medium", "Finance"),

    ("Please send me a copy of my invoice.",
     "Neutral", "Low", "Finance"),

    ("Thank you for the excellent payment support.",
     "Positive", "Low", "Finance"),

    ("The website has a critical error.",
     "Negative", "Urgent", "IT"),

    ("I am disappointed because the app keeps crashing.",
     "Negative", "High", "IT"),

    ("The login system has a problem.",
     "Negative", "Medium", "IT"),

    ("Please explain how to access the website.",
     "Neutral", "Low", "IT"),

    ("The application is working perfectly.",
     "Positive", "Low", "IT"),

    ("My service is delayed and I need help immediately.",
     "Negative", "Urgent", "Customer Service"),

    ("I am unhappy with the customer service.",
     "Negative", "High", "Customer Service"),

    ("There is a delay in my delivery.",
     "Negative", "Medium", "Customer Service"),

    ("Please confirm my appointment date.",
     "Neutral", "Low", "Customer Service"),

    ("The support team was very helpful.",
     "Positive", "Low", "Customer Service"),

    ("My payment was deducted twice.",
     "Negative", "Medium", "Finance"),

    ("The system displays a blank screen.",
     "Negative", "Medium", "IT"),

    ("Nobody has responded to my service request.",
     "Negative", "Medium", "Customer Service"),

    ("I am not happy with the billing service.",
     "Negative", "Medium", "Finance"),

    ("The website is working well now.",
     "Positive", "Low", "IT")
]

sentiment_pass = 0
priority_pass = 0
department_pass = 0

results = []

print("=== SolveX Rule-Based Evaluation ===")

for i, sample in enumerate(test_data, 1):

    text, expected_s, expected_p, expected_d = sample

    category = classify_complaint(text)

    actual_s = analyze_sentiment(text)
    actual_p = analyze_priority(text)
    actual_d = assign_department(category)

    s_result = actual_s == expected_s
    p_result = actual_p == expected_p
    d_result = actual_d == expected_d

    sentiment_pass += int(s_result)
    priority_pass += int(p_result)
    department_pass += int(d_result)

    results.append([
        i, text,
        expected_s, actual_s,
        "Pass" if s_result else "Fail",
        expected_p, actual_p,
        "Pass" if p_result else "Fail",
        expected_d, actual_d,
        "Pass" if d_result else "Fail"
    ])

total = len(test_data)

print("\nTotal Test Samples:", total)

for name, passed in [
    ("Sentiment Analysis", sentiment_pass),
    ("Priority Detection", priority_pass),
    ("Department Assignment", department_pass)
]:
    print(f"\n{name}")
    print("Pass:", passed)
    print("Fail:", total - passed)
    print(f"Agreement: {passed / total * 100:.2f}%")

# Save detailed results
output = Path(__file__).parent / "rules_test_results.csv"

with open(output, "w", newline="", encoding="utf-8") as file:

    writer = csv.writer(file)

    writer.writerow([
        "Test ID", "Description",
        "Expected Sentiment", "Actual Sentiment",
        "Sentiment Result",
        "Expected Priority", "Actual Priority",
        "Priority Result",
        "Expected Department", "Actual Department",
        "Department Result"
    ])

    writer.writerows(results)

print("\nResults saved successfully!")