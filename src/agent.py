"""HTJ Helpdesk Agent implementing s1_03 (max_steps) and s1_04 (seen_actions)."""

from __future__ import annotations

import http.client
import json
import os
import re
import unicodedata
import urllib.error
import urllib.request
from typing import Any, Literal, Optional

from src.schemas import IntentSchema
from src.tools import TOOL_REGISTRY

StoppedReason = Literal[
    "completed",
    "duplicate_action_detected",
    "max_steps_reached",
]

_SKU_PREFIXES = ("DIA", "RING", "WED", "NECK", "EAR")

_ORDER_KEYWORDS = (
    "đơn hàng",
    "kiểm tra đơn",
    "tra cứu đơn",
    "tra đơn",
    "tình trạng đơn",
    "trạng thái đơn",
    "tiến độ đơn",
    "bao giờ giao",
    "khi nào giao",
    "giao hàng",
    "đặt cọc",
    "mã đơn",
    "order",
)

_INVENTORY_KEYWORDS = (
    "còn hàng",
    "tồn kho",
    "sẵn hàng",
    "có sẵn",
    "còn không",
    "còn mẫu",
    "còn viên",
    "showroom có",
    "hiện bên mình còn",
    "kim cương",
    "nhẫn cầu hôn",
    "nhẫn cưới",
    "dây chuyền",
    "bông tai",
    "solitaire",
    "halo",
    "eternity",
    "stud",
    "carat",
    "nước màu",
    "độ tinh khiết",
    "vvs1",
    "vvs2",
    "vs1",
    "vs2",
    "sku",
    "giá bao nhiêu",
)

_GIA_KEYWORDS = (
    "chứng thư gia",
    "giấy kiểm định gia",
    "kiểm định gia",
    "mã gia",
    "mã số gia",
    "gia report",
    "tra cứu gia",
    "thông số 4c",
    "4c",
    "chứng thư kiểm định",
)

_BUYBACK_KEYWORDS = (
    "thu mua",
    "thu đổi",
    "đổi trả",
    "bán lại",
    "nâng cấp",
    "upgrade",
    "lên đời",
    "thu hồi",
    "hoàn trả",
    "chính sách đổi",
)

_BOOKING_KEYWORDS = (
    "đặt lịch",
    "lịch hẹn",
    "đặt hẹn",
    "ghé showroom",
    "qua showroom",
    "đến showroom",
    "xem trực tiếp",
    "đặt chế tác",
    "thiết kế riêng",
    "chế tác theo yêu cầu",
    "làm theo yêu cầu",
    "tư vấn riêng",
    "booking",
)

_PRODUCT_PHRASES = (
    "nhẫn cầu hôn solitaire",
    "nhẫn cầu hôn",
    "nhẫn cưới eternity",
    "nhẫn cưới",
    "dây chuyền kim cương halo",
    "dây chuyền halo",
    "dây chuyền kim cương",
    "dây chuyền",
    "bông tai kim cương stud",
    "bông tai stud",
    "bông tai kim cương",
    "bông tai",
    "kim cương rời",
    "kim cương",
    "solitaire",
    "halo",
    "eternity",
    "stud",
)

_GENERIC_FILLER_TOKENS = frozenset(
    {
        "chào",
        "xin",
        "shop",
        "htj",
        "ơi",
        "anh",
        "chị",
        "em",
        "mình",
        "bên",
        "hiện",
        "nay",
        "giúp",
        "với",
        "nhé",
        "ạ",
        "kiểm",
        "tra",
        "cứu",
        "xem",
        "hỏi",
        "cho",
        "tìm",
        "muốn",
        "cần",
        "có",
        "còn",
        "sẵn",
        "hàng",
        "không",
        "nào",
        "nếu",
        "thì",
        "đồng",
        "thời",
        "ngoài",
        "ra",
        "showroom",
        "tại",
        "của",
        "số",
        "đơn",
        "viên",
        "chiếc",
        "cặp",
        "mẫu",
        "loại",
        "tự",
        "nhiên",
        "định",
        "nước",
        "màu",
        "độ",
        "tinh",
        "khiết",
        "giá",
        "bao",
        "nhiêu",
        "trạng",
        "thái",
        "giao",
        "chứng",
        "thư",
        "thông",
        "tin",
        "gồm",
        "những",
        "sản",
        "phẩm",
        "đó",
        "này",
        "kia",
        "ấy",
        "cái",
        "mã",
    }
)


def _normalize_text(text: str) -> str:
    """Normalize text to NFC lowercase with collapsed whitespace."""
    nfc = unicodedata.normalize("NFC", text).lower().strip()
    return re.sub(r"\s+", " ", nfc)


def _format_vnd(amount: Any) -> str:
    """Format an integer VND amount with dot thousand separators."""
    if isinstance(amount, (int, float)):
        return f"{int(amount):,}".replace(",", ".") + " VNĐ"
    return "Chưa cập nhật"


class HelpdeskAgent:
    """HTJ Helpdesk Agent with step budget (s1_03) and duplicate-action guard (s1_04)."""

    def __init__(
        self,
        max_steps: int = 5,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
    ) -> None:
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps < 1:
            raise ValueError("max_steps phải là số nguyên >= 1.")

        self.max_steps = max_steps

        resolved_key = api_key if api_key is not None else (
            os.getenv("OPENAI_API_KEY") or os.getenv("HTJ_API_KEY")
        )
        if isinstance(resolved_key, str):
            resolved_key = resolved_key.strip() or None
        self.api_key: Optional[str] = resolved_key

        resolved_model = model or os.getenv("OPENAI_MODEL") or os.getenv("HTJ_MODEL") or "gpt-4o-mini"
        self.model: str = resolved_model.strip()

        resolved_base_url = base_url or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        self.base_url: str = resolved_base_url.strip().rstrip("/")

        use_llm_flag = os.getenv("HTJ_USE_LLM", "").strip().lower() in {"1", "true", "yes"}
        self._use_llm: bool = bool(self.api_key) and use_llm_flag

    @staticmethod
    def normalize_action(tool_name: str, args: dict[str, Any]) -> tuple[str, str]:
        """Return a canonical action key (tool_name, sorted JSON args)."""
        normalized_args = json.dumps(args or {}, sort_keys=True, ensure_ascii=False)
        return (str(tool_name), normalized_args)

    @staticmethod
    def _extract_order_id(user_query: str) -> Optional[str]:
        """Extract HTJ order ID while avoiding confusion with product SKUs."""
        # Prefer explicit numeric order patterns such as HTJ-2026-001.
        match = re.search(r"\b(HTJ-\d{4}-\d{2,})\b", user_query, flags=re.IGNORECASE)
        if match:
            return match.group(1).upper()

        # Fallback when explicitly preceded by order-related words.
        order_ctx = re.search(
            r"(?:đơn(?:\s+hàng)?|mã\s+đơn|order(?:\s+id)?)\s*(?:là|:|#)?\s*(HTJ-[A-Z0-9]+(?:-[A-Z0-9]+)*)\b",
            user_query,
            flags=re.IGNORECASE,
        )
        if order_ctx:
            candidate = order_ctx.group(1).upper()
            parts = candidate.split("-")
            if len(parts) >= 2 and parts[1] not in _SKU_PREFIXES:
                return candidate
        return None

    @staticmethod
    def _extract_phone(user_query: str) -> Optional[str]:
        """Extract and normalize Vietnamese phone number if present."""
        sanitized = re.sub(
            r"\b(?:GIA-\d+|HTJ-[A-Z0-9-]+)\b",
            " ",
            user_query,
            flags=re.IGNORECASE,
        )
        match = re.search(
            r"(?<![\dA-Za-z-])(0\d(?:[\s.-]?\d){8,9})(?![\dA-Za-z-])",
            sanitized,
        )
        if not match:
            return None
        cleaned = re.sub(r"[\s.-]+", "", match.group(1))
        return cleaned if 9 <= len(cleaned) <= 11 else None

    @staticmethod
    def _extract_sku_codes(user_query: str) -> list[str]:
        """Extract HTJ product SKU codes from the query."""
        pattern = r"\b(HTJ-(?:DIA|RING|WED|NECK|EAR)-[A-Z0-9-]+)\b"
        found = re.findall(pattern, user_query, flags=re.IGNORECASE)
        return list(dict.fromkeys(code.upper() for code in found))

    @staticmethod
    def _extract_gia_codes(user_query: str) -> list[str]:
        """Extract GIA report numbers such as GIA-6482910345."""
        found = re.findall(r"\b(GIA-\d{5,})\b", user_query, flags=re.IGNORECASE)
        return list(dict.fromkeys(code.upper() for code in found))

    @classmethod
    def _is_pure_attribute_clause(cls, clause: str) -> bool:
        """Return True if a comma-separated clause only refines 4C/showroom specs."""
        if not clause:
            return False
        if any(
            re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", clause)
            for phrase in _PRODUCT_PHRASES
        ):
            return False
        if re.search(r"\b(?:gia-\d{5,}|htj-[a-z0-9-]+)\b", clause, flags=re.IGNORECASE):
            return False
        if any(k in clause for k in ("đơn hàng", "mã đơn", "kiểm tra đơn", "tra đơn")):
            return False
        return bool(
            re.search(r"(?:nước(?:\s+màu)?|màu)\s+[defgh]\b", clause)
            or re.search(r"(?:độ\s+)?tinh\s+khiết\b", clause)
            or re.search(r"\b(?:vvs1|vvs2|vs1|vs2|si1|si2|if|fl)\b", clause)
            or re.search(r"(?<!\d)\d+(?:[.,]\d+)?\s*(?:carat|ct)\b", clause)
            or re.search(r"(?:giác\s+cắt|cut)\s+[a-z]+\b", clause)
            or any(loc in clause for loc in ("quận 1", "hoàn kiếm", "hà nội", "tp.hcm"))
        )

    @classmethod
    def _split_inventory_clauses(cls, norm_query: str) -> list[str]:
        """Split query into product clauses while keeping comma-separated 4C attributes together."""
        major_segments = re.split(
            r"(?:;|\bhoặc\b|\bhay\s+là\b|\bhay\b|\bđồng\s+thời\b|\bngoài\s+ra\b|\bvà\s+xem\b)",
            norm_query,
        )
        merged: list[str] = []
        for segment in major_segments:
            segment = segment.strip()
            if not segment:
                continue
            comma_parts = re.split(r"(?<!\d),(?!\d)", segment)
            seg_clauses: list[str] = []
            for raw_part in comma_parts:
                part = raw_part.strip()
                if not part:
                    continue
                if seg_clauses and cls._is_pure_attribute_clause(part):
                    prev = seg_clauses[-1]
                    prev_is_pure_order = any(
                        k in prev for k in ("đơn hàng", "mã đơn", "kiểm tra đơn", "tra đơn")
                    ) and not any(
                        k in prev
                        for k in ("carat", "ct", "nước", "kim cương", "nhẫn", "dây chuyền", "bông tai")
                    )
                    if not prev_is_pure_order:
                        seg_clauses[-1] = f"{prev} {part}"
                        continue
                seg_clauses.append(part)
            merged.extend(seg_clauses)
        return merged

    @classmethod
    def _extract_inventory_keywords(cls, user_query: str, allow_fallback: bool = True) -> list[str]:
        """Extract clean search keywords compatible with src.tools.lookup_inventory."""
        keywords: list[str] = []

        # 1. Exact identifiers take highest priority.
        for code in cls._extract_gia_codes(user_query) + cls._extract_sku_codes(user_query):
            if code not in keywords:
                keywords.append(code)

        norm_query = _normalize_text(user_query)
        # Split alternatives/clauses while preserving comma-separated 4C modifiers on the same item.
        clauses = cls._split_inventory_clauses(norm_query)

        for clause in clauses:
            clause = clause.strip()
            if not clause:
                continue

            # Skip pure order clauses when building inventory keywords.
            if any(k in clause for k in ("đơn hàng", "mã đơn", "kiểm tra đơn", "tra đơn")) and not any(
                k in clause for k in ("carat", "ct", "nước", "kim cương", "nhẫn", "dây chuyền", "bông tai")
            ):
                continue

            parts: list[str] = []

            # Product / jewelry line phrase.
            for phrase in _PRODUCT_PHRASES:
                if re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", clause):
                    parts.append(phrase)
                    break

            # Carat (supports 0.50, 0,50, 0.5ct, 3.00 carat).
            carat_match = re.search(r"(?<!\d)(\d+(?:[.,]\d+)?)\s*(?:carat|ct)\b", clause)
            if carat_match:
                carat_val = carat_match.group(1).replace(",", ".")
                parts.append(f"{carat_val} carat")

            # Color grade (e.g., "nước D", "màu E").
            color_match = re.search(r"(?:nước(?:\s+màu)?|màu)\s+([defgh])\b", clause)
            if color_match:
                parts.append(f"nước {color_match.group(1).upper()}")

            # Clarity grade (IF, VVS1, VVS2, VS1, VS2, SI1, SI2, FL).
            clarity_match = re.search(r"\b(vvs1|vvs2|vs1|vs2|si1|si2|fl)\b", clause)
            if clarity_match:
                parts.append(clarity_match.group(1).upper())
            else:
                has_clarity_if = bool(
                    re.search(r"(?:độ\s+tinh\s+khiết|tinh\s+khiết)\s+if\b", clause)
                    or (re.search(r"\bIF\b", user_query) and re.search(r"\bif\b", clause))
                )
                if has_clarity_if:
                    parts.append("IF")

            # Showroom filter if explicitly requested.
            for loc in ("quận 1", "hoàn kiếm", "hà nội", "tp.hcm"):
                if loc in clause:
                    parts.append(loc)

            if parts:
                candidate = " ".join(parts)
                # Avoid a redundant bare "kim cương" if a GIA/SKU code was already extracted for the same item.
                if candidate == "kim cương" and keywords:
                    continue
                if candidate not in keywords:
                    keywords.append(candidate)

        if not keywords and allow_fallback:
            # Fallback: retain meaningful tokens excluding order IDs, phones, and generic filler.
            cleaned_query = re.sub(
                r"\bhtj-\d{4}-\d{2,}\b",
                " ",
                norm_query,
                flags=re.IGNORECASE,
            )
            cleaned_query = re.sub(
                r"(?<![\dA-Za-z-])0\d(?:[\s.-]?\d){8,9}(?![\dA-Za-z-])",
                " ",
                cleaned_query,
            )
            raw_tokens = re.findall(r"[0-9a-zA-ZÀ-ỹ]+(?:[.\-][0-9a-zA-ZÀ-ỹ]+)*", cleaned_query)
            filtered = [
                tok
                for tok in raw_tokens
                if tok not in _GENERIC_FILLER_TOKENS
                and len(tok) >= 2
                and not re.fullmatch(r"htj-\d{4}-\d{2,}", tok, flags=re.IGNORECASE)
                and not re.fullmatch(r"0\d(?:[.-]?\d){8,9}", tok)
            ]
            if filtered:
                keywords.append(" ".join(filtered[:5]))

        return keywords

    def _call_llm_json(self, system_prompt: str, user_prompt: str) -> Optional[dict[str, Any]]:
        """Optionally call an OpenAI-compatible chat endpoint via urllib.request."""
        if not self._use_llm or not self.api_key:
            return None

        endpoint = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                body = json.loads(response.read().decode("utf-8"))
            if not isinstance(body, dict):
                return None
            choices = body.get("choices")
            if not isinstance(choices, list) or not choices:
                return None
            first_choice = choices[0]
            if not isinstance(first_choice, dict):
                return None
            message = first_choice.get("message")
            if not isinstance(message, dict):
                return None
            content = message.get("content")
            if not isinstance(content, str):
                return None
            parsed = json.loads(content)
            return parsed if isinstance(parsed, dict) else None
        except (
            urllib.error.URLError,
            http.client.HTTPException,
            TimeoutError,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            OSError,
        ):
            return None

    def classify_intent(self, user_query: str) -> IntentSchema:
        """Classify user query into one of the 6 HTJ intents and extract order_id/phone."""
        if not isinstance(user_query, str):
            raise TypeError("user_query phải là chuỗi str.")

        order_id = self._extract_order_id(user_query)
        phone = self._extract_phone(user_query)

        if self._use_llm:
            llm_data = self._call_llm_json(
                system_prompt=(
                    "Bạn là bộ phân loại ý định cho HTJ Helpdesk. "
                    "Trả về duy nhất JSON gồm các trường: intent "
                    "(check_order | check_inventory | gia_certification | buyback_exchange | custom_booking | other), "
                    "order_id (string hoặc null), phone (string hoặc null)."
                ),
                user_prompt=user_query,
            )
            if llm_data is not None:
                try:
                    llm_order_id = llm_data.get("order_id")
                    if llm_order_id is None or (
                        isinstance(llm_order_id, str)
                        and (
                            not llm_order_id.strip()
                            or re.match(
                                r"^HTJ-(?:DIA|RING|WED|NECK|EAR)-",
                                llm_order_id.strip(),
                                flags=re.IGNORECASE,
                            )
                        )
                    ):
                        llm_data["order_id"] = order_id

                    llm_phone = llm_data.get("phone")
                    if llm_phone is None or (isinstance(llm_phone, str) and not llm_phone.strip()):
                        llm_data["phone"] = phone

                    return IntentSchema.model_validate(llm_data)
                except Exception:
                    pass

        norm = _normalize_text(user_query)

        has_order_kw = any(kw in norm for kw in _ORDER_KEYWORDS)
        has_explicit_availability_kw = any(
            kw in norm
            for kw in (
                "còn hàng",
                "tồn kho",
                "sẵn hàng",
                "có sẵn",
                "còn không",
                "còn mẫu",
                "còn viên",
                "showroom có",
                "giá bao nhiêu",
            )
        )
        has_price_or_stock_kw = has_explicit_availability_kw or any(
            re.search(rf"(?<!\w){re.escape(k)}(?!\w)", norm)
            for k in ("còn", "còn hàng", "tồn kho", "sẵn", "giá", "bao nhiêu tiền")
        )
        has_inventory_kw = any(kw in norm for kw in _INVENTORY_KEYWORDS) or bool(
            self._extract_sku_codes(user_query)
        )
        has_gia_kw = any(kw in norm for kw in _GIA_KEYWORDS) or bool(
            self._extract_gia_codes(user_query)
        )
        has_buyback_kw = any(kw in norm for kw in _BUYBACK_KEYWORDS)
        has_booking_kw = any(kw in norm for kw in _BOOKING_KEYWORDS)

        # Determine primary intent deterministically.
        if has_buyback_kw and not has_order_kw:
            intent = "buyback_exchange"
        elif has_booking_kw and not has_explicit_availability_kw and not has_order_kw:
            intent = "custom_booking"
        elif has_order_kw or order_id is not None:
            intent = "check_order"
        elif has_buyback_kw:
            intent = "buyback_exchange"
        elif has_booking_kw and not has_explicit_availability_kw:
            intent = "custom_booking"
        elif has_gia_kw and not has_price_or_stock_kw:
            intent = "gia_certification"
        elif has_inventory_kw and (
            has_explicit_availability_kw
            or any(k in norm for k in ("còn", "sẵn", "giá", "nhẫn", "dây chuyền", "bông tai", "carat", "ct"))
            or bool(self._extract_sku_codes(user_query))
        ):
            intent = "check_inventory"
        elif has_gia_kw:
            intent = "gia_certification"
        elif has_inventory_kw:
            intent = "check_inventory"
        elif has_booking_kw:
            intent = "custom_booking"
        elif phone is not None:
            intent = "check_order"
        else:
            intent = "other"

        return IntentSchema.model_validate(
            {
                "intent": intent,
                "order_id": order_id,
                "phone": phone,
            }
        )

    def _has_inventory_subintent(self, user_query: str, intent_obj: IntentSchema) -> bool:
        """Detect whether a non-inventory primary query also asks about product availability."""
        norm = _normalize_text(user_query)
        if intent_obj.intent in ("check_inventory", "gia_certification"):
            return True
        if self._extract_sku_codes(user_query) or self._extract_gia_codes(user_query):
            return True
        return any(
            kw in norm
            for kw in (
                "còn hàng",
                "tồn kho",
                "sẵn hàng",
                "có sẵn",
                "showroom có",
                "carat",
                "nước màu",
                "tinh khiết",
                "nhẫn cầu hôn",
                "nhẫn cưới",
                "dây chuyền",
                "bông tai",
                "solitaire",
            )
        )

    def _build_action_queue(self, user_query: str, intent_obj: IntentSchema) -> list[tuple[str, dict[str, Any]]]:
        """Build deterministic sequence of tool actions needed for the query."""
        queue: list[tuple[str, dict[str, Any]]] = []
        seen_planned: set[tuple[str, str]] = set()

        def enqueue(tool_name: str, args: dict[str, Any]) -> None:
            key = self.normalize_action(tool_name, args)
            if key not in seen_planned:
                seen_planned.add(key)
                queue.append((tool_name, args))

        if intent_obj.intent == "check_order":
            if intent_obj.order_id is not None or intent_obj.phone is not None:
                enqueue(
                    "lookup_order",
                    {"order_id": intent_obj.order_id, "phone": intent_obj.phone},
                )
            if self._has_inventory_subintent(user_query, intent_obj):
                for kw in self._extract_inventory_keywords(user_query, allow_fallback=False):
                    enqueue("lookup_inventory", {"keyword": kw})

        elif intent_obj.intent in ("check_inventory", "gia_certification"):
            if intent_obj.order_id is not None or intent_obj.phone is not None:
                enqueue(
                    "lookup_order",
                    {"order_id": intent_obj.order_id, "phone": intent_obj.phone},
                )
            allow_fallback = intent_obj.intent == "check_inventory"
            for kw in self._extract_inventory_keywords(user_query, allow_fallback=allow_fallback):
                enqueue("lookup_inventory", {"keyword": kw})

        else:
            # buyback_exchange / custom_booking / other: only call tools if verifiable entities exist.
            if intent_obj.order_id is not None or intent_obj.phone is not None:
                enqueue(
                    "lookup_order",
                    {"order_id": intent_obj.order_id, "phone": intent_obj.phone},
                )
            explicit_codes = self._extract_gia_codes(user_query) + self._extract_sku_codes(user_query)
            for code in explicit_codes:
                enqueue("lookup_inventory", {"keyword": code})

        return queue

    def _plan_next_action(
        self,
        user_query: str,
        intent_obj: IntentSchema,
        step: int,
        observations: list[dict[str, Any]],
        planned_queue: list[tuple[str, dict[str, Any]]],
    ) -> dict[str, Any]:
        """Decide the next action (tool call or final_answer) for the current step."""
        if planned_queue:
            tool_name, args = planned_queue.pop(0)
            return {"type": "tool", "tool_name": tool_name, "args": args}

        if (
            intent_obj.intent == "check_order"
            and self._has_inventory_subintent(user_query, intent_obj)
            and not any(obs.get("tool_name") == "lookup_inventory" for obs in observations)
        ):
            order_skus: list[str] = []
            for obs in observations:
                if obs.get("tool_name") != "lookup_order":
                    continue
                result = obs.get("result") or {}
                for order in result.get("orders") or []:
                    sku = order.get("sku")
                    if isinstance(sku, str) and sku.strip() and sku.strip() not in order_skus:
                        order_skus.append(sku.strip())
            if order_skus:
                for sku in order_skus:
                    planned_queue.append(("lookup_inventory", {"keyword": sku}))
                tool_name, args = planned_queue.pop(0)
                return {"type": "tool", "tool_name": tool_name, "args": args}

        answer = self._synthesize_answer(
            user_query=user_query,
            intent_obj=intent_obj,
            observations=observations,
            stopped_reason="completed",
        )
        return {"type": "final_answer", "answer": answer}

    def _format_order_summary(self, result: dict[str, Any]) -> list[str]:
        """Format order lookup observation into Vietnamese response lines."""
        lines: list[str] = []
        if result.get("error"):
            lines.append(f"- Tra cứu đơn hàng: {result['error']}")
            return lines

        orders = result.get("orders") or []
        if not result.get("found") or not orders:
            query_info = result.get("query") or {}
            details = []
            if query_info.get("order_id"):
                details.append(f"mã đơn {query_info['order_id']}")
            if query_info.get("phone"):
                details.append(f"SĐT {query_info['phone']}")
            target = " và ".join(details) if details else "thông tin đã cung cấp"
            lines.append(
                f"- Không tìm thấy đơn hàng khớp với {target} trong hệ thống HTJ. "
                "Quý khách vui lòng kiểm tra lại mã đơn hoặc số điện thoại đặt hàng."
            )
            return lines

        for order in orders:
            total_vnd = _format_vnd(order.get("total_price_vnd"))
            deposit_vnd = _format_vnd(order.get("deposit_vnd"))
            lines.append(
                f"- Đơn hàng {order.get('order_id')} (Khách hàng: {order.get('customer_name')}, "
                f"SĐT: {order.get('phone')}):\n"
                f"  • Sản phẩm: {order.get('product_name')} (SKU: {order.get('sku')}, "
                f"Mã GIA: {order.get('gia_report_number')})\n"
                f"  • Trạng thái: {order.get('status')} | Dự kiến giao/nhận: {order.get('expected_delivery')}\n"
                f"  • Tổng giá trị: {total_vnd} | Đã thanh toán/cọc: {deposit_vnd}\n"
                f"  • Ghi chú: {order.get('note')}"
            )
        return lines

    def _format_inventory_summary(self, inventory_obs: list[dict[str, Any]]) -> list[str]:
        """Format one or more inventory lookup observations into deduplicated Vietnamese lines."""
        lines: list[str] = []
        seen_skus: set[str] = set()
        matched_items: list[dict[str, Any]] = []
        missing_keywords: list[str] = []

        for obs in inventory_obs:
            result = obs["result"]
            kw = obs["args"].get("keyword", result.get("keyword", ""))
            if result.get("error"):
                lines.append(f"- Tra cứu tồn kho ({kw}): {result['error']}")
                continue
            items = result.get("items") or []
            if not result.get("found") or not items:
                if kw:
                    missing_keywords.append(str(kw))
                continue
            for item in items:
                sku = str(item.get("sku", ""))
                if sku and sku not in seen_skus:
                    seen_skus.add(sku)
                    matched_items.append(item)

        if matched_items:
            lines.append(f"- Tìm thấy {len(matched_items)} sản phẩm phù hợp tại HTJ:")
            for item in matched_items:
                stock = int(item.get("stock") or 0)
                stock_text = (
                    f"Còn {stock} sản phẩm"
                    if stock > 0
                    else "Hiện tạm hết hàng tại showroom (tồn kho: 0)"
                )
                carat = item.get("carat")
                carat_text = (
                    f"{carat:.2f}ct"
                    if isinstance(carat, (int, float)) and not isinstance(carat, bool)
                    else "Chưa cập nhật"
                )
                lines.append(
                    f"  • {item.get('name')} (SKU: {item.get('sku')})\n"
                    f"    Thông số 4C: {carat_text} | Nước {item.get('color')} | "
                    f"{item.get('clarity')} | Giác cắt {item.get('cut')} | GIA: {item.get('gia_report_number')}\n"
                    f"    Giá bán: {_format_vnd(item.get('price_vnd'))} | {stock_text} | Showroom: {item.get('showroom')}"
                )

        if missing_keywords:
            missing_desc = ", ".join(f"'{kw}'" for kw in missing_keywords)
            lines.append(
                f"- Hiện chưa tìm thấy sản phẩm có sẵn trong tồn kho khớp với yêu cầu {missing_desc}. "
                "HTJ hỗ trợ đặt tìm nguồn viên kim cương kiểm định GIA theo thông số riêng hoặc đặt lịch tư vấn 1-1 tại showroom (custom_booking)."
            )

        return lines

    def _synthesize_answer(
        self,
        user_query: str,
        intent_obj: IntentSchema,
        observations: list[dict[str, Any]],
        stopped_reason: StoppedReason,
    ) -> str:
        """Synthesize a grounded Vietnamese response from verified observations."""
        sections: list[str] = []

        order_obs = [obs for obs in observations if obs["tool_name"] == "lookup_order"]
        inventory_obs = [obs for obs in observations if obs["tool_name"] == "lookup_inventory"]

        if order_obs:
            sections.append("Thông tin đơn hàng HTJ:")
            for obs in order_obs:
                sections.extend(self._format_order_summary(obs["result"]))
        elif intent_obj.intent == "check_order":
            sections.append(
                "Để kiểm tra trạng thái đơn hàng HTJ, quý khách vui lòng cung cấp mã đơn hàng "
                "(ví dụ: HTJ-2026-001) hoặc số điện thoại đã dùng khi đặt hàng."
            )

        if inventory_obs:
            sections.append("Thông tin tồn kho & sản phẩm HTJ:")
            sections.extend(self._format_inventory_summary(inventory_obs))
        elif intent_obj.intent == "check_inventory":
            sections.append(
                "Quý khách vui lòng cho biết thêm thông số mong muốn (ví dụ: số carat, nước màu D/E/F/G, "
                "mã SKU hoặc dòng nhẫn/trang sức) để HTJ kiểm tra tồn kho chính xác."
            )

        if intent_obj.intent == "gia_certification" and not inventory_obs:
            sections.append(
                "Thông tin kiểm định GIA tại HTJ:\n"
                "- Tất cả kim cương tự nhiên rời và trang sức chủ đạo tại HTJ đều đi kèm chứng thư kiểm định quốc tế GIA "
                "(đầy đủ thông số 4C: Carat, Color, Clarity, Cut và mã số khắc laser trên cạnh viên).\n"
                "- Quý khách có thể cung cấp mã số GIA (ví dụ: GIA-6482910345) hoặc mã SKU để HTJ tra cứu thông số chi tiết."
            )

        if intent_obj.intent == "buyback_exchange":
            sections.append(
                "Chính sách thu mua & thu đổi/nâng cấp tại HTJ:\n"
                "- HTJ hỗ trợ thu mua lại và nâng cấp (upgrade) kim cương tự nhiên GIA cũng như trang sức HTJ theo quy định hiện hành.\n"
                "- Quý khách vui lòng mang sản phẩm kèm hóa đơn và chứng thư GIA gốc tới showroom HTJ để chuyên viên kiểm định lại tình trạng thực tế và báo mức giá thu đổi chính xác."
            )

        if intent_obj.intent == "custom_booking":
            sections.append(
                "Đặt lịch hẹn Showroom & Chế tác theo yêu cầu tại HTJ:\n"
                "- HTJ hỗ trợ đặt lịch xem kim cương trực tiếp 1-1 và thiết kế chế tác riêng tại Showroom Flagship Quận 1 (TP.HCM) hoặc Showroom Hoàn Kiếm (Hà Nội).\n"
                "- Quý khách vui lòng cho biết họ tên, số điện thoại, chi nhánh và khung giờ mong muốn để chuyên viên xác nhận lịch hẹn."
            )

        if intent_obj.intent == "other" and not observations:
            sections.append(
                "Xin chào quý khách! HTJ Helpdesk sẵn sàng hỗ trợ:\n"
                "1. Tra cứu trạng thái đơn hàng (theo mã đơn HTJ hoặc SĐT).\n"
                "2. Kiểm tra tồn kho kim cương GIA & trang sức (nhẫn cầu hôn, nhẫn cưới, dây chuyền, bông tai).\n"
                "3. Thông tin chứng thư kiểm định GIA, chính sách thu đổi/nâng cấp và đặt lịch hẹn showroom."
            )

        if stopped_reason == "max_steps_reached":
            sections.append(
                f"(Lưu ý hệ thống: Đã đạt giới hạn tối đa {self.max_steps} bước xử lý; "
                "nếu quý khách cần tra cứu thêm chi tiết, vui lòng gửi câu hỏi bổ sung.)"
            )
        elif stopped_reason == "duplicate_action_detected":
            sections.append(
                "(Lưu ý hệ thống: Đã dừng thao tác lặp để đảm bảo an toàn xử lý và tổng hợp dữ liệu hiện có.)"
            )

        return "\n".join(sections).strip()

    def run(self, user_query: str) -> dict[str, Any]:
        """Execute the bounded HTJ Helpdesk Agent loop for a customer query."""
        intent_obj = self.classify_intent(user_query)

        seen_actions: set[tuple[str, str]] = set()
        seen_actions_ordered: list[tuple[str, str]] = []
        trace: list[dict[str, Any]] = []
        observations: list[dict[str, Any]] = []
        planned_queue = self._build_action_queue(user_query, intent_obj)

        steps_used = 0
        stopped_reason: StoppedReason = "max_steps_reached"
        final_answer: Optional[str] = None

        for step in range(1, self.max_steps + 1):
            steps_used = step
            decision = self._plan_next_action(
                user_query=user_query,
                intent_obj=intent_obj,
                step=step,
                observations=observations,
                planned_queue=planned_queue,
            )

            if decision.get("type") == "final_answer":
                final_answer = str(decision.get("answer") or "").strip()
                trace.append(
                    {
                        "step": step,
                        "action": "final_answer",
                        "status": "completed",
                        "tool_name": None,
                        "args": None,
                        "normalized_args": None,
                        "duplicate_blocked": False,
                        "result": final_answer,
                    }
                )
                stopped_reason = "completed"
                break

            tool_name = str(decision.get("tool_name") or "")
            args = dict(decision.get("args") or {})
            action_key = self.normalize_action(tool_name, args)

            if action_key in seen_actions:
                blocked_result = {
                    "blocked": True,
                    "reason": "Hành động trùng lặp đã bị chặn bởi seen_actions (s1_04).",
                }
                trace.append(
                    {
                        "step": step,
                        "action": "duplicate_blocked",
                        "status": "duplicate_blocked",
                        "tool_name": tool_name,
                        "args": args,
                        "normalized_args": action_key[1],
                        "duplicate_blocked": True,
                        "result": blocked_result,
                    }
                )
                stopped_reason = "duplicate_action_detected"
                break

            seen_actions.add(action_key)
            seen_actions_ordered.append(action_key)

            tool_fn = TOOL_REGISTRY.get(tool_name)
            if tool_fn is None:
                tool_result: dict[str, Any] = {
                    "found": False,
                    "error": f"Tool không tồn tại trong TOOL_REGISTRY: {tool_name}",
                }
                step_status = "tool_error"
            else:
                tool_result = tool_fn(**args)
                step_status = "executed"

            observations.append(
                {
                    "step": step,
                    "tool_name": tool_name,
                    "args": args,
                    "result": tool_result,
                }
            )
            trace.append(
                {
                    "step": step,
                    "action": "tool_call",
                    "status": step_status,
                    "tool_name": tool_name,
                    "args": args,
                    "normalized_args": action_key[1],
                    "duplicate_blocked": False,
                    "result": tool_result,
                }
            )

        if final_answer is None:
            final_answer = self._synthesize_answer(
                user_query=user_query,
                intent_obj=intent_obj,
                observations=observations,
                stopped_reason=stopped_reason,
            )

        return {
            "query": user_query,
            "intent": intent_obj,
            "steps_used": steps_used,
            "max_steps": self.max_steps,
            "stopped_reason": stopped_reason,
            "seen_actions": seen_actions_ordered,
            "trace": trace,
            "answer": final_answer,
        }
