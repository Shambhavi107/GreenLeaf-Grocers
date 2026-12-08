from datetime import date, timedelta


def report_date_range(start_value, end_value):
    today = date.today()
    default_end = today.isoformat()
    default_start = (today - timedelta(days=29)).isoformat()
    start_text = start_value or default_start
    end_text = end_value or default_end
    try:
        start = date.fromisoformat(start_text)
        end = date.fromisoformat(end_text)
    except (TypeError, ValueError):
        raise ValueError("Choose valid start and end dates.") from None
    if start > end:
        raise ValueError("The start date must be on or before the end date.")
    return start.isoformat(), end.isoformat()
