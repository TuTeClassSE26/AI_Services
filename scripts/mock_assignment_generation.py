"""Mock the teacher form and the Backend call for assignment generation.

The .NET API and the web app do not own this feature yet. This script builds
the same JSON a teacher form would submit, posts it to the running AI preview
route, and prints the paper the Backend would hand back.

From AI_Services, with ai-api already listening on port 8000:

    python scripts/mock_assignment_generation.py

A smaller default paper (2 multiple-choice items and 1 essay, Chương 2) keeps
the run short. Override the mix with the flags below.
"""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
PREVIEW_PATH = "/api/v1/assignment-generation/preview"


def _payload(args: argparse.Namespace) -> dict[str, object]:
    question_count = args.mcq + args.true_false + args.essay
    return {
        "subject": args.subject,
        "grade": args.grade,
        "chapter": args.chapter,
        "topics": [args.topic],
        "questionCount": question_count,
        "questionDistribution": {
            "mcq": args.mcq,
            "trueFalse": args.true_false,
            "essay": args.essay,
        },
        "difficultyDistribution": _difficulty(args.difficulty),
        "totalScore": float(question_count),
    }


def _difficulty(level: str) -> dict[str, float]:
    weights = {"easy": 0.0, "medium": 0.0, "hard": 0.0}
    weights[level] = 1.0
    return weights


def _post(base_url: str, payload: dict[str, object], timeout: float) -> dict[str, object]:
    url = base_url.rstrip("/") + PREVIEW_PATH
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise SystemExit(f"AI API trả {error.code} từ {url}\n{detail}") from error
    except urllib.error.URLError as error:
        raise SystemExit(
            f"Không gọi được {url} ({error.reason}). "
            "Chạy `docker compose up -d ai-api` trong thư mục AI_Services."
        ) from error
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise SystemExit("AI API không trả một object JSON.")
    return parsed


def _field(item: dict[str, object], *names: str) -> object:
    for name in names:
        if name in item:
            return item[name]
    return None


def _print_paper(result: dict[str, object], *, verbose: bool) -> None:
    questions = result.get("questions")
    if not isinstance(questions, list):
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"\nĐề mock: {len(questions)} câu\n")
    for item in questions:
        if not isinstance(item, dict):
            continue
        kind = _field(item, "questionType", "question_type")
        status = _field(item, "verificationStatus", "verification_status")
        reasons = _field(item, "rejectReasons", "reject_reasons") or []
        print(f"Câu {_field(item, 'sequence')} [{kind}] {status} — {_field(item, 'score')} điểm")
        print(f"Đề: {_field(item, 'stem')}")
        if reasons:
            print("Lý do xem lại: " + "; ".join(str(reason) for reason in reasons))
        _print_mcq(item, verbose=verbose)
        _print_true_false(item, verbose=verbose)
        _print_essay(item, verbose=verbose)
        print()


def _print_mcq(item: dict[str, object], *, verbose: bool) -> None:
    choices = item.get("choices")
    if not isinstance(choices, list):
        return
    labels = _field(item, "correctLabels", "correct_labels") or []
    key = {str(label) for label in labels} if isinstance(labels, list) else set()
    model = _field(item, "modelAnswer", "model_answer") or ""
    for choice in choices:
        if not isinstance(choice, dict):
            continue
        label = str(choice.get("label", ""))
        mark = " *" if label in key else ""
        print(f"  {label}.{mark} {choice.get('content', '')}")
    print(f"Key đã kiểm: {', '.join(str(label) for label in labels) or '(trống)'}")
    print(f"Model chọn: {model or '(trống)'}")
    if verbose and item.get("solution"):
        print("Lời giải model:")
        print(item["solution"])


def _print_true_false(item: dict[str, object], *, verbose: bool) -> None:
    statements = item.get("statements")
    if not isinstance(statements, list):
        return
    for statement in statements:
        if not isinstance(statement, dict):
            continue
        verdict = _field(statement, "isCorrect", "is_correct")
        model = _field(statement, "modelIsCorrect", "model_is_correct")
        print(
            f"  {statement.get('id')}: {statement.get('content')} "
            f"[đã kiểm={verdict}, model={model}]"
        )
    if verbose and item.get("solution"):
        print("Lời giải model:")
        print(item["solution"])


def _print_essay(item: dict[str, object], *, verbose: bool) -> None:
    method = _field(item, "solutionMethod", "solution_method")
    if not isinstance(method, dict):
        return
    answer = _field(item, "finalAnswer", "final_answer") or ""
    name = _field(method, "methodName", "method_name") or ""
    checkpoints = method.get("checkpoints")
    count = len(checkpoints) if isinstance(checkpoints, list) else 0
    print(f"Phương pháp: {name} ({count} mốc)")
    print(f"Đáp án cuối: {answer or '(trống)'}")
    if verbose and isinstance(checkpoints, list):
        for checkpoint in checkpoints:
            if not isinstance(checkpoint, dict):
                continue
            order = _field(checkpoint, "stepOrder", "step_order")
            outcome = _field(checkpoint, "expectedOutcome", "expected_outcome")
            print(f"  {order}. {checkpoint.get('name')}: {outcome}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Mock giáo viên và Backend để gọi tạo đề.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--subject", default="Toán")
    parser.add_argument("--grade", type=int, default=10)
    parser.add_argument("--chapter", default="Chương 2")
    parser.add_argument("--topic", default="Chương 2")
    parser.add_argument("--difficulty", choices=("easy", "medium", "hard"), default="medium")
    parser.add_argument("--mcq", type=int, default=2)
    parser.add_argument("--true-false", type=int, default=0)
    parser.add_argument("--essay", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--out", type=Path, default=None, help="Ghi JSON đầy đủ ra file này.")
    parser.add_argument("--verbose", action="store_true", help="In cả lời giải và từng mốc barem.")
    args = parser.parse_args()
    if args.mcq + args.true_false + args.essay < 1:
        raise SystemExit("Cần ít nhất một câu trắc nghiệm, đúng/sai, hoặc tự luận.")

    payload = _payload(args)
    print("Giáo viên gửi:")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    result = _post(args.base_url, payload, args.timeout)
    _print_paper(result, verbose=args.verbose)
    if args.out is not None:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Đã ghi {args.out}")


if __name__ == "__main__":
    main()
