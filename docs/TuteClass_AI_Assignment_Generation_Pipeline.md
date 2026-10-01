# TuteClass – AI Assignment Generation Pipeline

> **Mục tiêu tài liệu:** Mô tả chi tiết luồng **AI tạo bài tập / đề kiểm tra** trong TuteClass.
>
> **Phạm vi V1:**
> - Hỗ trợ tạo câu hỏi **Trắc nghiệm (MCQ)**.
> - Hỗ trợ tạo câu hỏi **Đúng / Sai (TRUE_FALSE)**.
> - Hỗ trợ tạo câu hỏi **Tự luận (ESSAY)**.
> - Sử dụng **RAG** để lấy kiến thức phù hợp từ Knowledge Base.
> - Sinh đáp án, lời giải, rubric và dữ liệu phục vụ chấm bài.
> - Có bước **verification** trước khi giáo viên duyệt.
> - **Chưa triển khai tạo hình ở V1**, nhưng schema được thiết kế sẵn để bổ sung sau.
>
> **Lưu ý quan trọng:**
> - Luồng **AI tạo bài tập** áp dụng cho cả MCQ, TRUE_FALSE và ESSAY.
> - Luồng **AI hỗ trợ chấm bài bằng reasoning** chỉ áp dụng cho ESSAY.
> - MCQ và TRUE_FALSE sau khi giáo viên duyệt đáp án sẽ được Backend chấm bằng logic deterministic.

---

# 1. Mục tiêu của tính năng

Giáo viên không cần tự viết toàn bộ câu hỏi. Giáo viên chỉ cần mô tả yêu cầu, ví dụ:

```text
Môn: Toán
Lớp: 10
Chương: Phương trình và hệ phương trình
Chủ đề: Phương trình bậc hai

Số câu: 10
Cấu trúc:
- 4 câu trắc nghiệm
- 3 câu đúng/sai
- 3 câu tự luận

Độ khó:
- 30% dễ
- 50% trung bình
- 20% khó

Tổng điểm: 10
```

Hệ thống sẽ:

```text
Teacher Request
      ↓
Assignment Blueprint
      ↓
Question Blueprint
      ↓
RAG Retrieval
      ↓
Question Generation
      ↓
Answer / Reference Generation
      ↓
Verification
      ↓
Quality / Duplicate Check
      ↓
Teacher Review
      ↓
Publish
```

Mục tiêu của AI là:

- hỗ trợ giáo viên tạo đề nhanh;
- bám theo kiến thức/chương/dạng bài;
- tạo nhiều loại câu hỏi;
- tạo đáp án chính xác;
- tạo lời giải hợp lý;
- tạo rubric cho câu tự luận;
- tránh câu hỏi trùng lặp;
- không publish trực tiếp mà luôn cho giáo viên review.

---

# 2. Vị trí của tính năng trong TuteClass

TuteClass có thể có ba cách tạo Assignment:

```text
                     CREATE ASSIGNMENT
                            │
            ┌───────────────┼─────────────────┐
            │               │                 │
            ▼               ▼                 ▼
        Upload File      AI Generate      Manual Create
            │               │                 │
            ▼               ▼                 ▼
       Exam Import      RAG + Generator      Teacher
            │               │                 │
            └───────────────┼─────────────────┘
                            ↓
                     Teacher Review
                            ↓
                       Assignment
                            ↓
                         Publish
```

Ba luồng này nên hội tụ về cùng data model:

```text
Assignment
    ↓
AssignmentQuestion
    ↓
Question-specific data
    ↓
Answer / Reference Knowledge
```

Nhờ vậy hệ thống chấm bài không cần biết câu hỏi được tạo từ:
- file upload;
- AI generation;
- giáo viên tạo thủ công.

---

# 3. Ba loại câu hỏi hỗ trợ trong V1

## 3.1. MCQ

MCQ là câu hỏi trắc nghiệm có nhiều lựa chọn.

Ví dụ:

```text
Nghiệm của phương trình:
x² - 5x + 6 = 0
là:
```

```text
A. x = 1, 6
B. x = 2, 3
C. x = -2, -3
D. Vô nghiệm
```

Đáp án:

```text
B
```

MCQ cần có:

```text
Stem
Choices
Correct Answer
Explanation
Difficulty
Score
Metadata
```

---

## 3.2. TRUE_FALSE

Một câu có thể có nhiều statement.

Ví dụ:

```text
Cho phương trình:
x² - 5x + 6 = 0
```

Xác định đúng/sai:

```text
a. Tổng hai nghiệm bằng 5.
b. Tích hai nghiệm bằng -6.
c. Phương trình có hai nghiệm phân biệt.
d. Một nghiệm của phương trình là 1.
```

Answer Key:

```text
a = TRUE
b = FALSE
c = TRUE
d = FALSE
```

TRUE_FALSE nên có schema riêng, không nên ép thành MCQ A/B/C/D.

---

## 3.3. ESSAY

Ví dụ:

```text
Giải phương trình:
x² - 5x + 6 = 0
```

ESSAY cần tạo nhiều thông tin hơn:

```text
Question
Final Answer
Valid Solution Methods
Key Reasoning Steps
Rubric
Common Errors
Reference Knowledge
```

Các dữ liệu này sẽ được dùng lại khi học sinh làm bài.

---

# 4. Kiến trúc tổng thể

```text
Teacher
   ↓
Create Assignment with AI
   ↓
Teacher Request
   ↓
Assignment Blueprint Generator
   ↓
Assignment Blueprint
   ↓
Question Blueprint Generator
   ↓
Question Blueprints
   ↓
RAG Retrieval
   ↓
Question Generator
   ↓
Question-specific Answer Generator
   ↓
Question Verifier
   ↓
Quality / Duplicate Gate
   ↓
Teacher Review
   ↓
Assignment
   ↓
Publish
```

Sau publish:

```text
Student Submit
      ↓
Question Type?
      │
 ┌────┼──────────────┐
 │    │              │
 ▼    ▼              ▼
MCQ  TRUE_FALSE     ESSAY
 │    │              │
 ▼    ▼              ▼
BE   BE          AI Essay Grader
 │    │              │
 └────┴───────┬──────┘
              ↓
         Final Grade
```

---

# 5. Bước 1 – Teacher Request

Teacher Request là yêu cầu ban đầu của giáo viên.

Không nên chỉ nhận:

```text
"Tạo cho tôi 10 câu Toán 10."
```

Nên có structured input.

Ví dụ:

```json
{
  "subject": "math",
  "grade": 10,
  "chapter": "Phương trình và hệ phương trình",
  "topics": [
    "quadratic_equation"
  ],
  "question_count": 10,
  "question_distribution": {
    "mcq": 4,
    "true_false": 3,
    "essay": 3
  },
  "difficulty_distribution": {
    "easy": 0.3,
    "medium": 0.5,
    "hard": 0.2
  },
  "total_score": 10
}
```

Có thể cho giáo viên tùy chọn:

```text
Subject
Grade
Chapter
Lesson
Topic
Number of questions
Question types
Difficulty
Total score
Learning objectives
Excluded topics
```

---

# 6. Bước 2 – Assignment Blueprint

Không nên:

```text
Teacher Request
       ↓
LLM sinh thẳng 10 câu
```

Nên:

```text
Teacher Request
       ↓
Blueprint Generator
       ↓
Assignment Blueprint
```

Blueprint giống như **ma trận đề**.

Ví dụ:

```json
{
  "assignment": {
    "subject": "math",
    "grade": 10,
    "chapter": "quadratic_equation",
    "total_score": 10
  },
  "questions": [
    {
      "sequence": 1,
      "question_type": "mcq",
      "topic": "quadratic_equation",
      "problem_type": "solve_quadratic_equation",
      "difficulty": "easy",
      "score": 0.5
    },
    {
      "sequence": 2,
      "question_type": "mcq",
      "topic": "quadratic_equation",
      "problem_type": "viete_application",
      "difficulty": "medium",
      "score": 0.5
    },
    {
      "sequence": 5,
      "question_type": "true_false",
      "topic": "quadratic_equation",
      "problem_type": "root_properties",
      "difficulty": "medium",
      "score": 1
    },
    {
      "sequence": 8,
      "question_type": "essay",
      "topic": "quadratic_equation",
      "problem_type": "solve_quadratic_equation",
      "difficulty": "medium",
      "score": 1.5
    }
  ]
}
```

Blueprint giúp:

- kiểm soát số lượng từng loại;
- kiểm soát difficulty;
- tránh 10 câu cùng một dạng;
- phân bố topic;
- phân bố problem type;
- kiểm soát điểm;
- dễ regenerate riêng một câu.

---

# 7. Bước 3 – Question Blueprint

Assignment Blueprint được tách thành từng Question Blueprint.

Ví dụ:

```json
{
  "sequence": 8,
  "question_type": "essay",
  "subject": "math",
  "grade": 10,
  "topic": "quadratic_equation",
  "problem_type": "solve_quadratic_equation",
  "difficulty": "medium",
  "score": 1.5,
  "requires_visual": false,
  "generation_constraints": {
    "avoid_parameter_problem": true,
    "expected_methods": [
      "factorization",
      "discriminant"
    ]
  }
}
```

Question Blueprint là contract đưa cho:

```text
RAG
+
Question Generator
```

---

# 8. Chuẩn bị sẵn cho Visual nhưng chưa triển khai

V1 chưa sinh hình.

Nhưng schema nên có:

```json
{
  "requires_visual": false,
  "visual_type": null,
  "visual_asset_id": null,
  "visual_spec": null
}
```

Nếu một dạng bài hiện tại bắt buộc có hình, ví dụ:

```text
geometry_diagram
electric_circuit
force_diagram
graph_reading
```

V1 có thể:

```text
mark as unsupported
```

hoặc không chọn problem type đó.

Sau này chỉ cần thêm:

```text
Question Generated
      ↓
requires_visual?
      ↓
Visual Generation
      ↓
Visual Verification
```

mà không phải thay toàn bộ pipeline.

---

# 9. Bước 4 – RAG Retrieval

Question Generator không nên chỉ dựa vào knowledge có sẵn trong LLM.

RAG cung cấp:

```text
METHOD
CONCEPT
WORKED_EXAMPLE
COMMON_ERROR
```

từ Knowledge Base.

Pipeline:

```text
Question Blueprint
      ↓
Query Builder
      ↓
Metadata Filter
      ↓
Hybrid Search
      ↓
Rerank
      ↓
Diversity Selection
      ↓
Generation Context
```

---

# 10. Metadata Filter

Ví dụ Question Blueprint:

```json
{
  "subject": "math",
  "grade": 10,
  "topic": "quadratic_equation",
  "problem_type": "solve_quadratic_equation"
}
```

Filter:

```text
subject = math
grade = 10
topic = quadratic_equation
```

Nếu grade không chắc:

```text
không hard filter grade
```

---

# 11. Hybrid Retrieval

Không nên chỉ dùng vector similarity.

Nên kết hợp:

```text
Vector Search
+
Lexical Search
+
Metadata Filter
```

Sau đó:

```text
Merge
↓
Rerank
```

Điều này đặc biệt quan trọng với Toán–Lý–Hóa vì có:

```text
H2SO4
H2SO3

m/s
m/s²

x²
x³
```

semantic embedding có thể xem khá gần nhưng nghiệp vụ khác nhau.

---

# 12. Diversity Selection

Không muốn context chứa:

```text
Delta
Delta
Delta
Delta
```

Nên chọn context đa dạng.

Ví dụ:

```text
1 METHOD: Delta
1 METHOD: Factorization

1 WORKED_EXAMPLE: Delta
1 WORKED_EXAMPLE: Factorization

1 COMMON_ERROR
```

---

# 13. RAG cho từng Question Type

## MCQ

Ưu tiên:

```text
CONCEPT
METHOD
WORKED_EXAMPLE
COMMON_ERROR
```

COMMON_ERROR có thể hỗ trợ tạo distractor.

## TRUE_FALSE

Ưu tiên:

```text
CONCEPT
METHOD
COMMON_ERROR
```

để tạo các statement đúng/sai có ý nghĩa.

## ESSAY

Ưu tiên:

```text
METHOD
WORKED_EXAMPLE
CONCEPT
```

để tạo:

```text
Question
Reference Solution
Alternative Methods
Rubric
```

---

# 14. Bước 5 – Question Generator

Question Generator nhận:

```text
Question Blueprint
+
Retrieved Context
+
Generation Rules
```

Output khác nhau theo loại câu.

---

# 15. MCQ Generator

Ví dụ output:

```json
{
  "question_type": "mcq",
  "stem": "Nghiệm của phương trình x² - 5x + 6 = 0 là:",
  "choices": [
    {
      "label": "A",
      "content": "x = 1, 6"
    },
    {
      "label": "B",
      "content": "x = 2, 3"
    },
    {
      "label": "C",
      "content": "x = -2, -3"
    },
    {
      "label": "D",
      "content": "Vô nghiệm"
    }
  ],
  "correct_answers": ["B"],
  "explanation": "...",
  "difficulty": "easy",
  "score": 0.5
}
```

---

# 16. Distractor Generation

Distractor không nên là đáp án sai vô nghĩa.

Không nên:

```text
A. x = 2,3
B. Việt Nam
C. con mèo
D. 1000
```

Nên dựa vào:

```text
COMMON_ERROR
```

Ví dụ lỗi thường gặp:

```text
sai dấu
quên nghiệm
tính Delta sai
nhầm hệ số
```

Generator có thể tạo distractor:

```text
A. x = 1,6
B. x = 2,3
C. x = -2,-3
D. x = 2
```

---

# 17. TRUE_FALSE Generator

Schema:

```json
{
  "question_type": "true_false",
  "stem": "Cho phương trình x² - 5x + 6 = 0.",
  "statements": [
    {
      "id": "a",
      "content": "Tổng hai nghiệm bằng 5.",
      "is_correct": true,
      "explanation": "Theo Viète, x1 + x2 = 5."
    },
    {
      "id": "b",
      "content": "Tích hai nghiệm bằng -6.",
      "is_correct": false,
      "explanation": "Theo Viète, x1x2 = 6."
    }
  ],
  "difficulty": "medium",
  "score": 1
}
```

Mỗi statement cần:

```text
truth value
+
explanation
```

---

# 18. ESSAY Generator

Ví dụ:

```json
{
  "question_type": "essay",
  "stem": "Giải phương trình x² - 5x + 6 = 0.",
  "difficulty": "medium",
  "score": 2,
  "requires_visual": false
}
```

Sau khi sinh question, hệ thống chạy:

```text
Reference Generator
```

---

# 19. Bước 6 – Answer / Reference Generation

Mỗi question type có cách sinh answer khác nhau.

---

# 20. MCQ Answer Generation

Output:

```text
Correct Answer
+
Explanation
```

Ví dụ:

```json
{
  "correct_answers": ["B"],
  "explanation": "Ta có (x-2)(x-3)=0 nên x=2 hoặc x=3."
}
```

---

# 21. TRUE_FALSE Answer Generation

Mỗi statement có:

```text
TRUE/FALSE
+
reason
```

---

# 22. ESSAY Reference Generation

Reference Knowledge nên chứa:

```text
Expected Final Answer
Valid Methods
Key Steps
Rubric
Common Errors
```

Ví dụ:

```json
{
  "expected_answers": [
    "x = 2",
    "x = 3"
  ],
  "methods": [
    {
      "method": "factorization",
      "steps": [
        "Factor x² - 5x + 6 into (x-2)(x-3)",
        "Apply zero product property",
        "Conclude x=2 or x=3"
      ]
    },
    {
      "method": "discriminant",
      "steps": [
        "Identify a=1, b=-5, c=6",
        "Calculate Delta=1",
        "Apply quadratic formula",
        "Conclude x=2 or x=3"
      ]
    }
  ],
  "rubric": [
    {
      "criterion": "Use a valid solving method",
      "score": 0.5
    },
    {
      "criterion": "Perform transformations correctly",
      "score": 0.5
    },
    {
      "criterion": "Calculate roots correctly",
      "score": 0.5
    },
    {
      "criterion": "Provide complete conclusion",
      "score": 0.5
    }
  ]
}
```

---

# 23. Không sinh nhiều lời giải chỉ để khác cách viết

Không nên:

```text
Method A = Delta
Method B = Delta viết dài hơn
Method C = Delta đổi wording
```

Nên:

```text
Method A = Delta
Method B = Factorization
Method C = Viète
```

nếu cả ba thực sự phù hợp.

---

# 24. Bước 7 – Question Verification

Question Generator không được phép tạo xong rồi publish.

Phải có:

```text
Generated Question
      ↓
Verifier
```

---

# 25. MCQ Verifier

Cần kiểm:

```text
Question có đủ dữ kiện không?
Có đúng đáp án không?
Có nhiều đáp án đúng ngoài ý muốn không?
Có đáp án tương đương nhau không?
Distractor có hợp lý không?
Question có ambiguity không?
```

Ví dụ lỗi:

```text
A. x = 2,3
B. x = 3,2
```

A và B là cùng một đáp án.

Verifier phải reject.

---

# 26. Independent Solving

Nên cho verifier tự giải câu hỏi độc lập.

```text
Generator
→ correct answer = B
```

Verifier:

```text
Solve independently
→ correct answer = B
```

Pass.

Nếu:

```text
Generator = B
Verifier = C
```

thì:

```text
CONFLICT
→ reject / regenerate / teacher review
```

---

# 27. TRUE_FALSE Verifier

Mỗi statement cần verify độc lập.

Ví dụ:

```text
"Tổng hai nghiệm bằng 5"
```

Verifier:

```text
x1 + x2 = -b/a = 5
→ TRUE
```

---

# 28. ESSAY Verifier

Cần kiểm:

```text
Final Answer
Method validity
Step consistency
Rubric consistency
Difficulty
Question solvability
```

Đối với STEM có thể bổ sung tool/rule verification.

---

# 29. Verification riêng theo môn

## Math

```text
substitute root
symbolic equivalence
condition checking
extraneous root checking
numeric checking
```

## Physics

```text
formula
unit
dimension
numeric result
assumption
```

## Chemistry

```text
reaction balancing
element conservation
mole ratio
molar mass
unit
reaction condition
```

---

# 30. Bước 8 – Quality Gate

Sau verification vẫn nên có Quality Gate.

Kiểm:

```text
Question có trùng không?
Question có quá giống KB example không?
Question có duplicate trong cùng Assignment không?
Difficulty có phù hợp không?
Stem có rõ ràng không?
LaTeX có hợp lệ không?
Đủ metadata không?
```

---

# 31. Duplicate Check

Generated Question được search ngược:

```text
Generated Question
       ↓
Embedding
       ↓
Search Existing Questions / KB
       ↓
Similarity
```

Nếu quá giống:

```text
regenerate
```

Không chỉ chống copy từ Knowledge Base mà còn tránh:

```text
Q1 ≈ Q2 ≈ Q3
```

trong cùng một đề.

---

# 32. Không copy trực tiếp WORKED_EXAMPLE

RAG example chỉ để hiểu:

```text
dạng bài
phương pháp
difficulty
reasoning style
```

Không nên chỉ đổi vài con số trong bài mẫu rồi coi đó là câu mới.

Cần có diversity ở:

```text
problem structure
required reasoning
difficulty
constraints
method
```

---

# 33. Difficulty Verification

Difficulty không chỉ dựa vào LLM nói:

```text
"đây là hard"
```

Có thể kiểm bằng các feature:

```text
number of reasoning steps
number of concepts involved
algebra complexity
number of conditions
method complexity
```

V1 có thể dùng LLM + heuristics.

Sau này có benchmark thực tế để calibrate.

---

# 34. Bước 9 – Teacher Review

AI không publish thẳng.

Teacher Review là bắt buộc.

UI nên cho:

```text
View Question
View Correct Answer
View Explanation
View Reference Solution
View Rubric
View Difficulty
```

Actions:

```text
Accept
Edit
Delete
Regenerate
Regenerate Answer
Regenerate Question
```

---

# 35. Review MCQ

Teacher thấy:

```text
Stem
A
B
C
D

Correct Answer
Explanation
```

Có thể sửa:

```text
choice
answer
score
difficulty
```

---

# 36. Review TRUE_FALSE

Teacher thấy:

```text
Stem

Statement A – TRUE
Statement B – FALSE
Statement C – TRUE
Statement D – FALSE
```

và explanation của từng statement.

---

# 37. Review ESSAY

Teacher thấy:

```text
Question
Final Answer
Methods
Key Steps
Rubric
Common Errors
```

Teacher có thể:

```text
sửa lời giải
sửa rubric
sửa điểm
xóa method
thêm method
```

---

# 38. Bước 10 – Publish

Sau Teacher Review:

```text
Approved Questions
       ↓
Assignment
       ↓
AssignmentQuestions
       ↓
Publish
```

Không dùng draft AI trực tiếp.

Chỉ lưu/publish phiên bản giáo viên đã approve.

---

# 39. Chấm MCQ sau Publish

Không cần LLM.

```text
Student Answers
      ↓
BE
      ↓
Compare Correct Answers
      ↓
Score
```

---

# 40. Chấm TRUE_FALSE sau Publish

BE so từng statement.

```text
Student Statements
      ↓
BE
      ↓
Compare Truth Key
      ↓
Score
```

Scoring rule có thể cấu hình theo business rule của hệ thống.

---

# 41. Chấm ESSAY sau Publish

ESSAY mới dùng AI Grader.

```text
Student Solution
      +
Teacher-approved Reference Knowledge
      ↓
AI Essay Grader
      ↓
Method Detection
      ↓
Step Alignment
      ↓
Rubric Evaluation
      ↓
Suggested Score
      ↓
Teacher Review
      ↓
Final Score
```

---

# 42. Data Model khuyến nghị

## AssignmentQuestion

```text
id
assignment_id
sequence
question_type
stem
difficulty
max_score

requires_visual
visual_type
visual_asset_id
visual_spec
```

Các field visual nullable trong V1.

---

# 43. MCQ Data

```text
AssignmentQuestion
     ↓
AssignmentQuestionOptions
```

Option:

```text
id
question_id
label
content
is_correct
```

---

# 44. TRUE_FALSE Data

Nên có table riêng:

```text
QuestionStatements
```

Ví dụ:

```text
id
question_id
sequence
content
is_correct
explanation
```

---

# 45. ESSAY Data

```text
AssignmentQuestion
      ↓
ReferenceKnowledge
      ↓
SolutionMethods
      ↓
Rubric
```

---

# 46. Question Generation Job

Generation có thể lâu nên dùng asynchronous job.

Ví dụ:

```text
Teacher
  ↓
POST /assignment-generation
  ↓
GenerationJob
  ↓
Queue
  ↓
AI Worker
  ↓
Progress Events
  ↓
Completed
```

Không nên giữ một HTTP request dài trong lúc tạo cả đề.

---

# 47. Trạng thái Job

Ví dụ:

```text
PENDING
PLANNING
RETRIEVING
GENERATING
GENERATING_ANSWERS
VERIFYING
QUALITY_CHECKING
REVIEW_REQUIRED
COMPLETED
FAILED
```

---

# 48. Progress

Ví dụ:

```text
Planning blueprint       10%
Retrieving knowledge     25%
Generating questions     50%
Generating answers       65%
Verifying                80%
Quality checking         90%
Saving                   95%
Review required         100%
```

---

# 49. Generation nên theo từng câu

Không nên gọi:

```text
Generate 50 questions
```

trong một LLM request lớn.

Nên:

```text
Assignment Blueprint
      ↓
Q1 Generation
Q2 Generation
Q3 Generation
...
```

Hoặc batch nhỏ.

Lợi ích:

```text
retry từng câu
regenerate từng câu
trace từng câu
verify từng câu
scale worker
```

---

# 50. Có thể chạy song song

Sau khi Blueprint đã tạo:

```text
Q1 ──┐
Q2 ──┤
Q3 ──┤
Q4 ──┤
Q5 ──┘
```

có thể generate song song với concurrency limit.

Không để quá cao để tránh:

```text
rate limit
cost spike
DB overload
```

---

# 51. Cost Guardrail

Cần giới hạn:

```text
max questions/job
max retries/question
max retrieved chunks/question
max prompt tokens
max output tokens
max generation cost/job
```

---

# 52. Traceability

Mỗi question nên lưu:

```text
generation_job_id
question_blueprint_id
rag_trace_id
retrieved_chunk_ids
generator_model
generator_prompt_version
verifier_model
verifier_version
```

Nếu giáo viên hỏi:

```text
Tại sao AI tạo câu này?
```

có thể trace lại.

---

# 53. Versioning

Nên lưu:

```text
blueprint_version
retrieval_version
generator_version
prompt_version
verifier_version
rubric_version
```

Để sau này benchmark được.

---

# 54. Evaluation cho AI Question Generation

Không chỉ kiểm:

```text
question có được sinh ra không?
```

Nên đánh giá:

```text
Correctness
Solvability
Curriculum Fit
Difficulty Fit
Diversity
Duplicate Rate
Answer Accuracy
Distractor Quality
Rubric Quality
Teacher Acceptance Rate
```

---

# 55. Teacher Acceptance Rate

Metric quan trọng:

```text
Generated Questions = 100

Teacher accepted without edit = 70
Teacher edited = 20
Teacher rejected = 10
```

Có thể đo:

```text
Direct Acceptance = 70%
Useful After Edit = 90%
Reject Rate = 10%
```

---

# 56. Regeneration Analytics

Nên lưu:

```text
reason = too_easy
reason = too_hard
reason = duplicate
reason = wrong_answer
reason = bad_wording
reason = irrelevant_topic
```

Sau này cải thiện generator.

---

# 57. Dataset/RAG ảnh hưởng Generation như thế nào?

Nếu Knowledge Base tốt:

```text
Question Blueprint
      ↓
Retrieve đúng:
METHOD
WORKED_EXAMPLE
COMMON_ERROR
      ↓
Generator
```

thì câu hỏi dễ:

- đúng dạng;
- đúng chương;
- có distractor hợp lý;
- có method phù hợp;
- có reference phù hợp curriculum.

Nếu RAG sai:

```text
Retrieve wrong context
      ↓
Question Generator
      ↓
Bad Question
```

Do đó phải benchmark RAG trước khi đánh giá generator.

---

# 58. Phase triển khai khuyến nghị

## Generation Phase 0 – Schema

Chốt:

```text
TeacherRequest
AssignmentBlueprint
QuestionBlueprint
GeneratedQuestion
MCQAnswer
TrueFalseAnswer
ReferenceKnowledge
VerificationResult
```

## Generation Phase 1 – Blueprint

Implement:

```text
Teacher Request
↓
Assignment Blueprint
```

Test distribution.

## Generation Phase 2 – RAG Context

Reuse RAG pipeline hiện tại.

```text
Question Blueprint
↓
Retrieve Generation Context
```

## Generation Phase 3 – MCQ

Implement trước:

```text
MCQ Generator
Answer Generator
Verifier
```

Vì dễ kiểm tra.

## Generation Phase 4 – TRUE_FALSE

Implement:

```text
Statement Generator
Truth Generator
Verifier
```

## Generation Phase 5 – ESSAY

Implement:

```text
Essay Question Generator
Reference Generator
Rubric Generator
Verifier
```

Có thể reuse trực tiếp pipeline AI Essay Grading đã chuẩn bị.

## Generation Phase 6 – Quality / Duplicate

Thêm:

```text
Similarity
Duplicate Check
Difficulty Check
Question Diversity
```

## Generation Phase 7 – Teacher Review

FE:

```text
Preview
Edit
Accept
Reject
Regenerate
```

## Generation Phase 8 – Publish Integration

Map:

```text
Generated Question
↓
AssignmentQuestion
```

## Generation Phase 9 – Visual Generation

Sau khi text generation ổn mới thêm:

```text
requires_visual
↓
VisualSpec
↓
Renderer
↓
Visual Verification
```

Không phải scope V1.

---

# 59. Definition of Done V1

AI Assignment Generation V1 được xem là đạt khi:

```text
1. Teacher có thể tạo Assignment Blueprint.
2. Hệ thống tạo được MCQ.
3. Hệ thống tạo được TRUE_FALSE.
4. Hệ thống tạo được ESSAY.
5. RAG được sử dụng để định hướng generation.
6. MCQ answer được verify.
7. TRUE_FALSE statements được verify.
8. ESSAY Reference Knowledge được verify.
9. Duplicate/near-duplicate được phát hiện.
10. Teacher có thể review/edit.
11. Chỉ question đã approve mới publish.
12. MCQ/TRUE_FALSE chấm deterministic.
13. ESSAY nối được AI grading pipeline.
```

---

# 60. Kiến trúc cuối cùng của V1

```text
                         Knowledge Base
                               │
                               ▼
                              RAG
                               │
                               ▼
Teacher Request ──────▶ Assignment Blueprint
                               │
                               ▼
                       Question Blueprints
                               │
              ┌────────────────┼────────────────┐
              │                │                │
              ▼                ▼                ▼
             MCQ          TRUE_FALSE          ESSAY
              │                │                │
              ▼                ▼                ▼
       Question Generator  Statement Gen   Essay Generator
              │                │                │
              ▼                ▼                ▼
        Answer Generator    Truth Key      Reference Gen
              │                │                │
              ▼                ▼                ▼
           Verifier         Verifier          Verifier
              │                │                │
              └────────────────┼────────────────┘
                               ▼
                    Quality + Duplicate Gate
                               │
                               ▼
                         Teacher Review
                               │
                               ▼
                            Publish
                               │
                ┌──────────────┼───────────────┐
                │              │               │
                ▼              ▼               ▼
               MCQ        TRUE_FALSE         ESSAY
                │              │               │
                ▼              ▼               ▼
          BE Grading      BE Grading      AI Grader
                                              │
                                              ▼
                                       Teacher Review
```

---

# 61. Nguyên tắc cần giữ

## Nguyên tắc 1

```text
Không generate trực tiếp từ prompt giáo viên.
```

Phải có Blueprint.

## Nguyên tắc 2

```text
RAG hướng dẫn generation,
không được copy sample.
```

## Nguyên tắc 3

```text
Generated Question
≠
Verified Question
```

Question phải verify trước khi review.

## Nguyên tắc 4

```text
AI Generated
≠
Published
```

Teacher phải approve.

## Nguyên tắc 5

```text
MCQ / TRUE_FALSE
→ deterministic grading

ESSAY
→ reasoning-aware AI grading
```

## Nguyên tắc 6

```text
Visual Generation làm sau.
```

Nhưng schema phải chuẩn bị sẵn để tránh refactor lớn.

---

# 62. Kết luận

Luồng AI tạo bài tập nên được thiết kế thành một pipeline riêng nhưng reuse:

```text
Knowledge Base
RAG
Taxonomy
Embedding
Retrieval
Reference Generator
Verifier
```

từ hệ thống AI Essay Grading.

Pipeline V1:

```text
Teacher Request
      ↓
Assignment Blueprint
      ↓
Question Blueprint
      ↓
RAG
      ↓
Question Generation
      ↓
Answer / Reference Generation
      ↓
Verification
      ↓
Quality / Duplicate Check
      ↓
Teacher Review
      ↓
Publish
```

Ba loại câu hỏi:

```text
MCQ
TRUE_FALSE
ESSAY
```

đều được tạo bằng AI nhưng có schema, verification và grading strategy khác nhau.

Đây là nền tảng để sau này mở rộng thêm:

```text
Visual Question Generation
Adaptive Difficulty
Personalized Assignment
Question Bank Reuse
Automatic Variant Generation
Learning Outcome Coverage
```

mà không phải thay đổi kiến trúc cốt lõi.
