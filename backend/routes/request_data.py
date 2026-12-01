from flask import request
from werkzeug.exceptions import BadRequest


def json_object(*, optional=False):
    if optional and not request.get_data(cache=True):
        return {}
    data = request.get_json()
    if not isinstance(data, dict):
        raise BadRequest("Request body must be an object")
    return data
