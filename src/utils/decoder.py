"""Latin-1 to UTF-8 string decoder for Meta (FB/IG) exported JSON files."""

from typing import Any


def decode_meta_string(val: Any) -> Any:
    if isinstance(val, str):
        try:
            return val.encode("latin1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return val
    if isinstance(val, list):
        return [decode_meta_string(item) for item in val]
    if isinstance(val, dict):
        return {k: decode_meta_string(v) for k, v in val.items()}
    return val
