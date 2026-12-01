import re
from datetime import timedelta

from utils.datetime_utils import parse_time_string, resolve_local_datetime


PRIORITIES = ("high", "medium", "low")
CATEGORIES = ("Work", "Meeting", "Personal", "Recreational", "Meal")


def positive_integer(value, field, maximum=timedelta.max.days):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,9}", value):
        value = int(value)
    if type(value) is not int or not 0 < value <= maximum:
        raise ValueError(f"{field} must be a positive integer no greater than {maximum}")
    return value


def validate_metadata(data):
    if "title" in data and (
        not isinstance(data["title"], str) or not data["title"].strip()
    ):
        raise ValueError("title must be non-empty text")
    if "notes" in data and (
        not isinstance(data["notes"], str) or len(data["notes"]) > 200
    ):
        raise ValueError("Notes must be text of 200 characters or less")
    if "priority" in data and data["priority"] not in PRIORITIES:
        raise ValueError("Invalid priority value")
    if "category" in data and data["category"] not in CATEGORIES:
        raise ValueError("Invalid category value")
    if "locked" in data and type(data["locked"]) is not bool:
        raise ValueError("locked must be a boolean")


def validate_preferred_time(value):
    if value is None:
        return
    if not isinstance(value, dict) or type(value.get("enabled", False)) is not bool:
        raise ValueError("preferred_time must be an object with a boolean enabled field")
    if value.get("enabled"):
        parse_time_string(value.get("start"))
        parse_time_string(value.get("end"))


def validate_optional_timestamp(value):
    if value is not None and value != "":
        if not isinstance(value, str):
            raise ValueError("A timestamp must be text")
        return resolve_local_datetime(value)
