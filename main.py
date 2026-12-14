"""Entrypoint script running 3 HTJ Helpdesk sample queries and saving UTF-8 output."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from src.agent import HelpdeskAgent

SAMPLE_CASES: list[dict[str, str]] = [
    {
        "title": "Tra cứu đơn hàng có thật (check_order)",
        "query": (
            "Chào HTJ, kiểm tra giúp mình đơn hàng HTJ-2026-001 "
            "với SĐT 0901234567 hiện đang ở trạng thái nào và bao giờ giao?"
        ),
    },
    {
        "title": "Tra cứu tồn kho có thật (check_inventory)",
        "query": (
            "Shop ơi hiện bên mình còn viên kim cương tự nhiên 0.50 carat nước D "
            "kiểm định GIA hoặc nhẫn cầu hôn Solitaire nào sẵn hàng không?"
        ),
    },
    {
        "title": "Tra cứu kết hợp nhiều bước & không có dữ liệu tồn kho (check_order + check_inventory)",
        "query": (
            "Kiểm tra giúp anh đơn HTJ-2026-002 của số 0912345678, đồng thời xem "
            "showroom có sẵn viên kim cương 3.00 carat nước D độ tinh khiết IF không?"
        ),
    },
]


def _serialize_intent(intent_obj: Any) -> str:
    """Serialize IntentSchema instance or dict to readable UTF-8 JSON."""
    if hasattr(intent_obj, "model_dump"):
        data = intent_obj.model_dump()
    elif isinstance(intent_obj, dict):
        data = intent_obj
    else:
        return str(intent_obj)
    return json.dumps(data, ensure_ascii=False)


def _format_trace_result_summary(entry: dict[str, Any]) -> str:
    """Create a concise single-line summary for a trace step result."""
    action = entry.get("action")
    result = entry.get("result")
    if action == "final_answer":
        return "Đã tổng hợp câu trả lời tiếng Việt."
    if isinstance(result, dict):
        if result.get("blocked"):
            return f"Blocked ({result.get('reason', 'duplicate')})"
        if result.get("error"):
            return f"Error: {result['error']}"
        found = result.get("found")
        count = result.get("count")
        return f"found={found}, count={count}"
    return str(result)


def format_case_output(index: int, title: str, result: dict[str, Any]) -> str:
    """Format a single HelpdeskAgent run result into a readable Vietnamese report block."""
    query = str(result.get("query", ""))
    intent_obj = result.get("intent")
    steps_used = result.get("steps_used", 0)
    max_steps = result.get("max_steps", 0)
    stopped_reason = result.get("stopped_reason", "")
    seen_actions = result.get("seen_actions") or []
    trace = result.get("trace") or []
    answer = str(result.get("answer", ""))

    lines: list[str] = [
        "=" * 80,
        f"KỊCH BẢN {index}: {title}",
        "=" * 80,
        f"Câu hỏi: {query}",
        f"IntentSchema: {_serialize_intent(intent_obj)}",
        f"steps_used / max_steps: {steps_used} / {max_steps}",
        f"stopped_reason: {stopped_reason}",
        "",
        "Chi tiết từng bước (Trace):",
    ]

    for entry in trace:
        step = entry.get("step")
        action = entry.get("action")
        status = entry.get("status")
        tool_name = entry.get("tool_name") or "None (final_answer)"
        normalized_args = entry.get("normalized_args")
        args_display = normalized_args if normalized_args is not None else "None"
        duplicate_blocked = entry.get("duplicate_blocked", False)
        summary = _format_trace_result_summary(entry)

        lines.append(
            f"  - Step {step}: action={action} | status={status} | "
            f"Tool={tool_name} | Normalized Args={args_display} | "
            f"duplicate_blocked={duplicate_blocked} | Result={summary}"
        )

    lines.append("")
    lines.append("Seen Actions:")
    if seen_actions:
        for action_idx, (tool_name, normalized_args) in enumerate(seen_actions, start=1):
            lines.append(f"  {action_idx}. ({tool_name!r}, {normalized_args!r})")
    else:
        lines.append("  (Không có tool nào được gọi)")

    lines.extend(
        [
            "",
            "Câu trả lời hoàn chỉnh:",
            answer,
            "",
        ]
    )
    return "\n".join(lines)


def run_sample_suite(output_path: Path = Path("runs/buoi1.txt")) -> str:
    """Run all 3 HTJ sample cases with HelpdeskAgent and save UTF-8 output to disk."""
    resolved_output = Path(output_path)
    agent = HelpdeskAgent(max_steps=5)

    sections: list[str] = [
        "HTJ HELPDESK AGENT - LAB BUỔI 1 (KẾT QUẢ CHẠY 3 CÂU HỎI MẪU)",
        f"Cấu hình Agent: max_steps={agent.max_steps}, cơ chế chống lặp s1_04=seen_actions",
        "",
    ]

    for index, case in enumerate(SAMPLE_CASES, start=1):
        result = agent.run(case["query"])
        sections.append(format_case_output(index, case["title"], result))

    full_report = "\n".join(sections).rstrip() + "\n"
    resolved_output.parent.mkdir(parents=True, exist_ok=True)
    resolved_output.write_text(full_report, encoding="utf-8")
    return full_report


def main() -> None:
    """Configure UTF-8 stdout, execute the sample suite, and print the report."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    output_path = Path("runs/buoi1.txt")
    report = run_sample_suite(output_path=output_path)
    print(report)
    print(f"Đã ghi kết quả UTF-8 vào: {output_path}")


if __name__ == "__main__":
    main()
