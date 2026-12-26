{
    "name": "Staff Bridge",
    "version": "20.0.1.0.2",
    "summary": "Keeps the staff list in Community in step with contacts in Enterprise",
    "author": "Kavalo",
    "website": "https://www.kavalo.ai",
    "license": "LGPL-3",
    "category": "Human Resources",
    "depends": ["hr", "hr_attendance"],
    "data": [
        "security/ir.access.csv",
        "data/cron.xml",
        "views/settings.xml",
        "views/queue.xml",
    ],
    "application": True,
}
