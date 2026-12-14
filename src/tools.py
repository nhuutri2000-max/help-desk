"""Lookup tools for HTJ Helpdesk Agent reading local mock JSON data."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable, Optional

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

_STOPWORDS = frozenset(
    {
        "viên",
        "mẫu",
        "loại",
        "chiếc",
        "cặp",
        "sản",
        "phẩm",
        "còn",
        "có",
        "hàng",
        "sẵn",
        "không",
        "nào",
        "cho",
        "hỏi",
        "tìm",
        "muốn",
        "xem",
        "với",
        "tại",
        "của",
        "bên",
        "mình",
        "shop",
        "ơi",
        "nước",
        "màu",
        "độ",
        "tinh",
        "khiết",
        "kiểm",
        "định",
        "carat",
        "tự",
        "nhiên",
    }
)


def _normalize_text(value: str) -> str:
    """Normalize Unicode to NFC, lowercase, and collapse whitespace."""
    nfc = unicodedata.normalize("NFC", value).lower().strip()
    return re.sub(r"\s+", " ", nfc)


def _normalize_order_id(order_id: Optional[str]) -> Optional[str]:
    """Normalize an HTJ order ID to uppercase without surrounding whitespace."""
    if order_id is None:
        return None
    cleaned = unicodedata.normalize("NFC", str(order_id)).strip().upper()
    return cleaned if cleaned else None


def _normalize_phone(phone: Optional[str]) -> Optional[str]:
    """Normalize a phone number by stripping spaces, dots, hyphens, and parentheses."""
    if phone is None:
        return None
    cleaned = re.sub(r"[\s.\-()]+", "", str(phone).strip())
    return cleaned if cleaned else None


def _safe_load_json(filename: str) -> tuple[list[dict[str, Any]], Optional[str]]:
    """Load a JSON array of objects from DATA_DIR using UTF-8 encoding."""
    file_path = DATA_DIR / filename
    try:
        raw_text = file_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], f"Không tìm thấy tệp dữ liệu: {filename}."
    except (OSError, UnicodeDecodeError) as exc:
        return [], f"Không thể đọc tệp dữ liệu {filename}: {exc}"

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        return [], f"Dữ liệu JSON không hợp lệ trong {filename}: {exc.msg}."

    if not isinstance(payload, list):
        return [], f"Cấu trúc JSON trong {filename} phải là danh sách."

    records = [item for item in payload if isinstance(item, dict)]
    return records, None


def _load_json(filename: str) -> list[dict[str, Any]]:
    """Load a JSON list from DATA_DIR, returning an empty list on read/parse error."""
    records, _ = _safe_load_json(filename)
    return records


def _build_inventory_searchable_text(item: dict[str, Any]) -> str:
    """Build normalized searchable string covering all relevant inventory fields."""
    parts: list[str] = []
    for field in ("sku", "name", "category", "gia_report_number", "color", "clarity", "cut", "showroom"):
        val = item.get(field)
        if val is not None:
            parts.append(str(val))

    color = item.get("color")
    if color:
        parts.append(f"nước {color}")
        parts.append(f"màu {color}")

    carat = item.get("carat")
    if isinstance(carat, (int, float)):
        carat_variants = {
            f"{carat:.2f}",
            f"{carat:.2f}ct",
            f"{carat:.1f}",
            f"{carat:.1f}ct",
            f"{carat:g}",
            f"{carat:g}ct",
        }
        parts.extend(sorted(carat_variants))

    return _normalize_text(" ".join(parts))


def _token_matches(token: str, searchable_text: str) -> bool:
    """Match a single normalized token against searchable text without false positives."""
    if re.fullmatch(r"\d+(?:\.\d+)?(?:ct)?", token):
        pattern = rf"(?<![\w.]){re.escape(token)}(?![\w.])"
        return re.search(pattern, searchable_text) is not None
    if "-" in token:
        pattern = rf"(?<!\w){re.escape(token)}"
        return re.search(pattern, searchable_text) is not None
    pattern = rf"(?<!\w){re.escape(token)}(?!\w)"
    return re.search(pattern, searchable_text) is not None


def _phrase_matches(phrase: str, searchable_text: str) -> bool:
    """Match a multi-token normalized phrase on word boundaries."""
    if not phrase:
        return False
    prefix = r"(?<![\w.])" if re.match(r"\w", phrase[0]) else ""
    suffix = r"(?![\w.])" if re.match(r"\w", phrase[-1]) else ""
    pattern = rf"{prefix}{re.escape(phrase)}{suffix}"
    return re.search(pattern, searchable_text) is not None


def lookup_order(order_id: Optional[str] = None, phone: Optional[str] = None) -> dict[str, Any]:
    """Look up HTJ customer orders by order_id and/or phone number."""
    norm_order_id = _normalize_order_id(order_id)
    norm_phone = _normalize_phone(phone)

    if norm_order_id is None and norm_phone is None:
        return {
            "found": False,
            "count": 0,
            "query": {"order_id": None, "phone": None},
            "orders": [],
            "error": "Cần cung cấp mã đơn hàng (order_id) hoặc số điện thoại (phone).",
        }

    orders, load_error = _safe_load_json("orders.json")
    if load_error is not None:
        return {
            "found": False,
            "count": 0,
            "query": {"order_id": norm_order_id, "phone": norm_phone},
            "orders": [],
            "error": load_error,
        }

    matched: list[dict[str, Any]] = []
    for order in orders:
        record_order_id = _normalize_order_id(order.get("order_id"))
        record_phone = _normalize_phone(order.get("phone"))

        if norm_order_id is not None and record_order_id != norm_order_id:
            continue
        if norm_phone is not None and record_phone != norm_phone:
            continue
        matched.append(order)

    return {
        "found": len(matched) > 0,
        "count": len(matched),
        "query": {"order_id": norm_order_id, "phone": norm_phone},
        "orders": matched,
    }


def lookup_inventory(keyword: str) -> dict[str, Any]:
    """Search HTJ diamonds and jewelry inventory by SKU, GIA number, specs, or Vietnamese keywords."""
    if not isinstance(keyword, str) or not keyword.strip():
        return {
            "found": False,
            "count": 0,
            "keyword": keyword if isinstance(keyword, str) else "",
            "items": [],
            "error": "Từ khóa tìm kiếm không được để trống.",
        }

    items, load_error = _safe_load_json("inventory.json")
    if load_error is not None:
        return {
            "found": False,
            "count": 0,
            "keyword": keyword,
            "items": [],
            "error": load_error,
        }

    norm_kw = _normalize_text(keyword)
    token_source_kw = re.sub(
        r"(?<![\w.])(\d+(?:\.\d+)?)\s*(?:carat|ct)(?!\w)",
        r"\1ct",
        norm_kw,
    )
    raw_tokens = re.findall(r"[0-9a-zA-ZÀ-ỹ]+(?:[.\-][0-9a-zA-ZÀ-ỹ]+)*", token_source_kw)
    meaningful_tokens = [tok for tok in raw_tokens if tok not in _STOPWORDS]
    tokens_to_match = meaningful_tokens if meaningful_tokens else raw_tokens

    matched: list[dict[str, Any]] = []
    for item in items:
        searchable_text = _build_inventory_searchable_text(item)
        direct_phrase_match = (
            len(raw_tokens) > 1
            and len(norm_kw) >= 2
            and _phrase_matches(norm_kw, searchable_text)
        )
        token_match = bool(tokens_to_match) and all(
            _token_matches(tok, searchable_text) for tok in tokens_to_match
        )
        if direct_phrase_match or token_match:
            matched.append(item)

    return {
        "found": len(matched) > 0,
        "count": len(matched),
        "keyword": keyword.strip(),
        "items": matched,
    }


TOOL_REGISTRY: dict[str, Callable[..., dict[str, Any]]] = {
    "lookup_order": lookup_order,
    "lookup_inventory": lookup_inventory,
}
