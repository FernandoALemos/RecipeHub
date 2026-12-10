"""Public demo data. Not tied to any account and not written to MongoDB."""

SAMPLE_LIST_CARDS = [
    {
        "name": "Weekly Groceries",
        "source_label": "Generated from Sample Week Plan",
        "date_label": "December 7 – 13, 2026",
        "progress_label": "In Progress",
        "progress_kind": "progress",
        "purchased": 5,
        "total": 12,
        "percent": 42,
    },
    {
        "name": "Weekend Shopping",
        "source_label": "Manual shopping list",
        "date_label": "December 12, 2026",
        "progress_label": "Not Started",
        "progress_kind": "idle",
        "purchased": 0,
        "total": 6,
        "percent": 0,
    },
]

SAMPLE_CHECKLIST = {
    "name": "Weekly Groceries",
    "items": [
        {"name": "Whole Milk", "amount": "1 L", "purchased": False, "category": "Dairy"},
        {"name": "Flour 0000", "amount": "500 g", "purchased": True, "category": "Pantry"},
        {"name": "Banana", "amount": "6 units", "purchased": False, "category": "Fruits & Vegetables"},
        {"name": "Egg", "amount": "12 units", "purchased": False, "category": "Dairy"},
        {"name": "Butter", "amount": "200 g", "purchased": True, "category": "Dairy"},
    ],
}
