"""The dashboard's only way to data: the HTTP API. Nothing here (or anywhere in `dashboard/`) talks to MongoDB."""
import os
from typing import Any, Optional

import httpx

API_URL = os.getenv("API_URL", "http://localhost:8000")


class ApiError(RuntimeError):
    pass


def get(path: str, **params: Any) -> Any:
    query = {k: v for k, v in params.items() if v is not None}
    try:
        response = httpx.get(API_URL + path, params=query, timeout=60)
    except httpx.HTTPError as error:
        raise ApiError(f"cannot reach the API at {API_URL}: {error}") from error
    if response.status_code == 404:
        raise ApiError(response.json().get("detail", "not found"))
    response.raise_for_status()
    return response.json()


def try_get(path: str, **params: Any) -> Optional[Any]:
    """`get`, but None when the API says the thing does not exist."""
    try:
        return get(path, **params)
    except ApiError as error:
        if "cannot reach" in str(error):
            raise
        return None
