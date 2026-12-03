import json
import math


SQLITE_INTEGER_LIMIT = 2**63 - 1


def _integer(value):
    number = int(value)
    if not -SQLITE_INTEGER_LIMIT - 1 <= number <= SQLITE_INTEGER_LIMIT:
        raise ValueError("JSON integer is outside the supported range")
    return number


def _decimal(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("JSON numbers must be finite")
    return number


def _object(pairs):
    result = {}
    for key, value in pairs:
        key.encode("utf-8")
        if key in result:
            raise ValueError("JSON object fields must be unique")
        result[key] = value
    return result


def load_json(data):
    value = json.loads(data, parse_int=_integer, parse_float=_decimal, parse_constant=_decimal,
                       object_pairs_hook=_object)
    stack = [iter((value,))]
    while stack:
        for item in stack[-1]:
            if isinstance(item, str):
                item.encode("utf-8")
            elif isinstance(item, (dict, list)):
                if len(stack) > 64:
                    raise ValueError("JSON request is nested too deeply")
                stack.append(iter(item.values() if isinstance(item, dict) else item))
                break
        else:
            stack.pop()
    return value
