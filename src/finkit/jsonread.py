"""JSON reading."""

import json
from typing import Any

from finkit.readfile import cut


class DuplicateKeyError(ValueError):
    pass


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise DuplicateKeyError(f"duplicate key {ascii(cut(key))}")
        out[key] = value
    return out


def parse_json(text: str, name: str) -> Any:
    try:
        return json.loads(text, object_pairs_hook=_pairs)
    except json.JSONDecodeError as e:
        raise ValueError(f"{name}: not valid JSON, {e.msg}") from None
    except RecursionError:
        raise ValueError(f"{name}: not valid JSON, nested too deep") from None
    except DuplicateKeyError as e:
        raise ValueError(f"{name}: not valid JSON, {e}") from None
    except ValueError:
        raise ValueError(f"{name}: not valid JSON, number too long") from None
