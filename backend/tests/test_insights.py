from datetime import datetime, timedelta

import insights
from database import db


def test_generate_insights_uses_the_isolated_database():
    start = datetime.now() - timedelta(days=1)
    db.create_event({
        "title": "Planning",
        "priority": "high",
        "type": "event",
        "category": "Work",
        "start": start.isoformat(),
        "end": (start + timedelta(hours=1)).isoformat(),
    })

    result = insights.generate_insights()

    assert result["category_balance"]["categories"]["Work"]["count"] == 1
    assert result["category_balance"]["total_hours"] == 1.0
