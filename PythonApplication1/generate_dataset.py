import csv
from pathlib import Path

complaints = {
    "Billing": [
        "I was billed for a cancelled subscription",
        "My debit card shows an unauthorized transaction",
        "The discount was not applied to my invoice",
        "I was charged an additional processing fee",
        "My refund is still outstanding",
        "The subscription fee was deducted twice",
        "My account balance is incorrect",
        "The receipt shows an incorrect price",
        "I was charged after cancelling my membership",
        "My bank transfer was rejected"
    ],

    "Technical": [
        "The portal displays a server error",
        "The software stops responding after startup",
        "The verification code does not work",
        "The browser cannot connect to the platform",
        "The application crashes during registration",
        "The search function returns an error",
        "The dashboard fails to display information",
        "The website buttons are not responding",
        "The system rejects my valid credentials",
        "The application cannot establish a connection"
    ],

    "Service": [
        "The representative was unprofessional",
        "My delivery missed the scheduled date",
        "The support agent ignored my questions",
        "The technician missed the appointment",
        "The product arrived in poor condition",
        "The company cancelled my reservation",
        "The staff provided incorrect information",
        "My maintenance request remains unresolved",
        "The representative refused to assist me",
        "The service quality was below expectations"
    ]
}

contexts = [
    "",
    "This happened yesterday.",
    "This happened last week.",
    "Please investigate this matter.",
    "I would appreciate your assistance.",
    "I contacted your company about this.",
    "This has caused inconvenience.",
    "Please review my complaint.",
    "I need help with this matter.",
    "I would like this matter resolved."
]

dataset_path = Path(__file__).parent / "complaints_dataset.csv"

with open(dataset_path, "w", newline="", encoding="utf-8") as file:
    writer = csv.writer(file)
    writer.writerow(["description", "category"])

    total = 0

    for category, texts in complaints.items():
        for text in texts:
            for context in contexts:
                description = f"{text}. {context}".strip()
                writer.writerow([description, category])
                total += 1

print("Dataset created successfully!")
print("Billing Samples: 100")
print("Technical Samples: 100")
print("Service Samples: 100")
print("Total Samples:", total)