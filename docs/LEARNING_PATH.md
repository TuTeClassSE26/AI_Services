# Lộ trình học cá nhân (Learning Path) — AI-Services

> Tài liệu ngữ cảnh cho người/Agent. Toàn bộ luật lập lộ trình nằm ở Backend:
> [BackEnd/docs/LEARNING_PATH.md](../../BackEnd/docs/LEARNING_PATH.md) — đọc file đó trước.
> Cập nhật lần cuối: 2026-11-14 (v2: thêm gợi ý câu hỏi và sinh bù câu thiếu).

## 1. Vai trò của AI-Services

Backend đã **lập xong** lộ trình (chiến lược từng bài, buổi, hoạt động, chọn câu, chấm điểm, điều chỉnh). AI-Services chỉ **viết nội dung**:

| Endpoint | Việc AI làm | Việc AI **không** làm |
|---|---|---|
| `POST /api/v1/learning-paths/content` | Flashcard theo bài, tiêu đề + mục tiêu buổi, lời giải thích cho GV | Quyết định yếu/khá/giỏi, số buổi, số câu, ngưỡng |
| `POST /api/v1/learning-paths/hints` | Gợi ý từng bước cho câu quiz, **không lộ đáp án** | Đổi câu hỏi / đáp án |
| `POST /api/v1/learning-paths/questions` | Sinh MCQ cho hoạt động thiếu câu, **qua pipeline gen bài tập có kiểm chứng** | Viết generator mới, trả câu chưa kiểm chứng |

Không nhận bài làm của học sinh. Số liệu duy nhất nhận được là `baselinePercent` (để viết lời giải thích).

## 2. File

```
app/schemas/learning_paths.py            # hợp đồng HTTP (content / hints / questions) + output LLM + job queue (dự phòng)
app/services/learning_path_content.py    # flashcard + text buổi + rationale; guardrail normalize_stage
app/services/learning_path_extras.py     # gợi ý (normalize_hints) + sinh bù câu (build_teacher_request, accept_question)
app/api/v1/learning_paths.py             # 3 route; pipeline câu hỏi import lazy (kéo theo RAG deps)
app/api/v1/router.py                     # prefix /learning-paths
app/pipelines/learning_path_pipeline.py  # bọc content service cho queue (chưa nối consumer)
app/workers/handlers/learning_path_handler.py
tests/unit/test_learning_path_content.py
tests/unit/test_learning_path_extras.py
```

## 3. Hợp đồng (camelCase, `APIModel`)

Mirror C#: `BackEnd/src/TuteClass.Application/Services/LearningPaths/Models/LearningPathAiContracts.cs`
(+ `LearningPathAiContractTests`). **Sửa một bên thì sửa cả bên kia.**

```jsonc
// /content — request
{ "subject": "Toán", "gradeLevel": "10", "learnerTier": "WEAK", "goal": "AUTO",
  "stages": [{ "stageKey": "<StageId>", "lessonName": "…", "chapterName": "…", "strategy": "REMEDIATE",
               "baselinePercent": 42.5, "flashcardCount": 6,
               "knowledge": [{ "nodeId": "<KnowledgeNodeId>", "name": "…", "requirement": "…" }] }],
  "sessions": [{ "sessionKey": "<SessionId>", "stageKey": "<StageId>", "orderIndex": 1, "activityKinds": ["FLASHCARD"] }] }
// /content — response
{ "rationale": "…",
  "stages": [{ "stageKey": "…", "flashcards": [{ "knowledgeNodeId": "…", "front": "…", "back": "…",
                                                "example": null, "commonMistake": "…", "hint": "…" }] }],
  "sessions": [{ "sessionKey": "…", "title": "…", "goal": "…" }] }

// /hints — request / response
{ "subject": "Toán", "gradeLevel": "10",
  "questions": [{ "questionKey": "<activityId:N>:<questionId:N>", "lessonName": "…", "level": "Recognize", "type": "MCQ",
                  "content": "…", "options": ["…"], "correctOptions": ["…"], "hintCount": 2 }] }
{ "items": [{ "questionKey": "…", "hints": ["…", "…"] }] }

// /questions — request / response
{ "subject": "Toán", "grade": 10,
  "slots": [{ "slotKey": "<activityId:N>:Apply", "lessonName": "…", "chapterName": "…", "level": "Apply",
              "targets": [{ "knowledgeNodeId": "…", "knowledgeName": "…", "requirement": "…" }] }] }
{ "slots": [{ "slotKey": "…", "questions": [{ "knowledgeNodeId": "…", "stem": "…",
              "choices": [{ "label": "A", "content": "…" }], "correctLabels": ["B"], "solution": "…" }] }] }
// Mọi endpoint: 503 khi TẤT CẢ phần việc đều lỗi; lỗi một phần → phần đó vắng mặt trong kết quả.
```

## 4. Cách sinh

- **content**: mỗi bài (khác `FINAL_TEST`/`PRE_TEST`, có `knowledge`) = 1 lời gọi `create_structured_completion` → `StageDraft`,
  song song tối đa 4; thêm 1 lời gọi `RationaleDraft`. Giọng văn theo chiến lược (`_STRATEGY_STYLE`):
  REMEDIATE rất đơn giản + lỗi hay gặp + gợi ý; CONSOLIDATE tập trung cách làm/lỗi; EXTEND tóm tắt công thức/mẹo.
- **hints**: lô 10 câu/lời gọi, song song 3. Prompt nhận cả `correctOptions` để **tránh** nó.
- **questions**: mỗi slot → một `TeacherRequest` (chỉ MCQ, một độ khó: Recognize→easy, Understand→medium, Apply→hard,
  `question_plan` theo đúng thứ tự `targets`) → `build_assignment_generation_pipeline(settings).run(...)` (RAG + giải + kiểm chứng).
  Câu thứ `sequence = i` gắn với `targets[i-1]`. Song song tối đa 2 slot.

## 5. Guardrail (lớp 1; Backend còn lớp 2)

| Hàm | Luật |
|---|---|
| `normalize_stage` | Bỏ thẻ node lạ, mặt trước trùng, rỗng; ≤ `flashcardCount`; bỏ `sessionKey` lạ; cắt độ dài (thẻ 600, title 120, goal 300, rationale 1500) |
| `normalize_hints` | Bỏ gợi ý chứa nội dung phương án đúng (≥ 3 ký tự, không phân biệt hoa/khoảng trắng), trùng, rỗng; ≤ `hintCount`; ≤ 300 ký tự |
| `accept_question` | Chỉ `GeneratedMcq` có `verification_status == passed`; `sequence` hợp lệ; ≥ 2 phương án, nhãn không trùng; nhãn đúng ⊂ nhãn có |

## 6. Chưa làm / hướng phát triển

1. **RAG cho flashcard**: lấy chunk `CONCEPT / METHOD / WORKED_EXAMPLE / COMMON_ERROR` (`retrieval/`) theo tên kiến thức,
   đưa vào prompt; trả `retrievedChunkIds` để truy vết.
2. **Queue mode**: Backend ghi `OutboxMessage` `ai.learning_path.generate`; đăng ký `LearningPathHandler(LearningPathPipeline(...))`
   trong `workers/composition.py` + topology; publish kết quả. Cần nhất cho `/questions` (pipeline chậm).
3. Gợi ý cho TRUE_FALSE theo từng mệnh đề; nội dung cho loại hoạt động mới khi Backend thêm kind.
4. Đánh giá chất lượng: bộ mẫu cố định + chấm tự động (tỉ lệ thẻ bị guardrail bỏ, tỉ lệ câu `passed`).

## 7. Chạy test

```bash
.venv/Scripts/python.exe -m pytest tests/unit/test_learning_path_content.py tests/unit/test_learning_path_extras.py -q
```

Test dùng `FakeLLM` / `FakePipeline` (không gọi OpenAI) và một FastAPI app tối giản chỉ gắn router này.
Lưu ý môi trường: `.venv` hiện thiếu `sympy`, `asyncpg` (có trong requirements) nên ~86 test khác của repo không chạy được;
không liên quan tới module này.
