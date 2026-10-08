# TuteClass – Thiết Kế Pipeline AI Hỗ Trợ Chấm Bài Tự Luận STEM

> **Phạm vi tài liệu:** Thiết kế chi tiết pipeline hỗ trợ giáo viên chấm bài tự luận, ưu tiên các môn **Toán – Vật lý – Hóa học**, kế thừa trực tiếp luồng **Exam Import** hiện tại của TuteClass.
>
> **Mục tiêu:** AI không thay thế giáo viên. AI tạo lời giải tham khảo, rubric, phân tích bài làm học sinh, đề xuất điểm và chỉ ra bước đúng/sai; **giáo viên là người quyết định điểm cuối cùng**.
>
> **Tài liệu nền:** `LUONG_XU_LY_EXAM_IMPORT.md`

---

# 1. Bối cảnh hệ thống hiện tại

TuteClass hiện đã có pipeline xử lý đề thi được giáo viên upload từ PDF/DOCX.

Pipeline hiện tại thực hiện:

```text
Teacher Upload PDF/DOCX
        ↓
Backend
        ↓
S3 / MinIO
        ↓
RabbitMQ
        ↓
AI Worker
        ↓
Canonical PDF
        ↓
Azure Document Intelligence
        ↓
OCR / Layout / Formula / Figure / Table
        ↓
Pix2Tex + Formula Decision
        ↓
LLM Structure Resolver
        ↓
Post Validation
        ↓
result.json
        ↓
Backend
        ↓
Teacher Review UI
```

Kết quả của Exam Import hiện tại đã có các thông tin quan trọng:

- `question_id`
- `sequence`
- `stem`
- `choices`
- `answer`
- `answers`
- `question_type`
- `image`
- `source_block_ids`
- `review_issues`
- công thức LaTeX
- hình ảnh liên quan
- bounding box để đối chiếu file gốc

Ví dụ một câu tự luận sau Exam Import:

```json
{
  "question_id": "q-001",
  "sequence": 3,
  "stem": "Giải phương trình $x^2 - 5x + 6 = 0$.",
  "question_type": "essay",
  "image": null,
  "answers": [],
  "source_block_ids": ["block-10", "block-11"]
}
```

Pipeline chấm bài mới sẽ **không thay thế Exam Import**.

Nó bắt đầu sau khi:

1. Đề đã được AI import.
2. Giáo viên đã review/chỉnh sửa.
3. Đề đã được publish hoặc xác nhận nội dung chính xác.

---

# 2. Mục tiêu của tính năng AI hỗ trợ chấm bài

Tính năng mới tập trung trước vào:

- Toán
- Vật lý
- Hóa học
- Câu hỏi tự luận
- Bài làm có nhiều bước giải

AI cần hỗ trợ giáo viên trả lời các câu hỏi:

1. Học sinh đang sử dụng phương pháp nào?
2. Phương pháp đó có hợp lệ không?
3. Bước nào làm đúng?
4. Bước nào làm sai?
5. Sai từ đâu?
6. Sai tính toán hay sai kiến thức?
7. Đáp án cuối đúng hay sai?
8. Học sinh đạt được bao nhiêu tiêu chí trong rubric?
9. Điểm đề xuất là bao nhiêu?
10. AI có chắc với đánh giá đó không?
11. Giáo viên có cần xem lại câu này hay không?

---

# 3. Nguyên tắc thiết kế quan trọng

## 3.1. AI không phải nguồn đáp án tuyệt đối

Không được thiết kế:

```text
LLM giải bài
    ↓
Lời giải AI = Ground Truth
```

Mà phải hiểu:

```text
LLM giải bài
    ↓
Reference Solution
```

Reference Solution chỉ là **lời giải tham khảo được hệ thống tạo ra**.

Nếu giáo viên có đáp án/lời giải:

```text
Teacher Solution
       ↓
PRIMARY REFERENCE
```

AI chỉ có nhiệm vụ:

- chuẩn hóa;
- sinh thêm phương pháp tương đương;
- sinh rubric;
- sinh các bước trọng yếu;
- hỗ trợ kiểm tra.

Ưu tiên nguồn:

```text
1. Teacher-provided solution
2. Teacher-approved solution
3. Verified AI solution
4. AI-generated alternative solutions
```

---

# 4. Kiến trúc tổng thể

```text
┌──────────────────────────────────────────────────────┐
│                PIPELINE A – EXAM IMPORT             │
└──────────────────────────────────────────────────────┘

Teacher Upload
      ↓
Existing Exam Import
      ↓
Question Extraction
      ↓
Teacher Review
      ↓
Publish Exam
      ↓
Essay Questions
      │
      ▼

┌──────────────────────────────────────────────────────┐
│       PIPELINE B – REFERENCE KNOWLEDGE GENERATION   │
└──────────────────────────────────────────────────────┘

Essay Question
      ↓
Question Classification
      ↓
RAG Retrieval
      ↓
Teacher Solution exists?
      │
 ┌────┴────┐
 │         │
YES       NO
 │         │
 ▼         ▼
Primary   Strong Solver LLM
Reference
 │         │
 └────┬────┘
      ↓
Generate Alternative Methods
      ↓
Generate Key Reasoning Steps
      ↓
Generate Rubric
      ↓
Verify
      ↓
Teacher Review if needed
      ↓
Save Reference Knowledge

========================================================

┌──────────────────────────────────────────────────────┐
│         PIPELINE C – STUDENT ANSWER GRADING         │
└──────────────────────────────────────────────────────┘

Student Submission
      ↓
OCR / Parse Student Work
      ↓
Normalize Student Solution
      ↓
Load Reference Knowledge
      ↓
Cheap Grading Model
      ↓
Method Detection
      ↓
Step-by-Step Evaluation
      ↓
Rubric Evaluation
      ↓
Final Answer Check
      ↓
Confidence / Risk Evaluation
      │
 ┌────┴────┐
 │         │
High      Low
 │         │
 ▼         ▼
Accept    Strong Grader
Proposal
 │         │
 └────┬────┘
      ↓
AI Suggested Score
      ↓
Teacher Review
      ↓
Final Score
```

---

# 5. Tại sao không chỉ so sánh bài học sinh với lời giải mẫu?

Ví dụ đề:

```text
Giải phương trình:

x² - 5x + 6 = 0
```

AI Reference – cách 1:

```text
(x - 2)(x - 3) = 0

⇒ x = 2 hoặc x = 3
```

Học sinh:

```text
Δ = (-5)² - 4×1×6
  = 1

x1 = (5 + 1)/2 = 3
x2 = (5 - 1)/2 = 2
```

Hai đoạn text rất khác nhau.

Nhưng học sinh hoàn toàn đúng.

Do đó không nên làm:

```text
semantic_similarity(student, reference)
```

rồi chấm điểm dựa trên `% giống nhau`.

Phải làm:

```text
Student Solution
      ↓
Detect Method
      ↓
Check Method Validity
      ↓
Check Important Steps
      ↓
Check Mathematical Correctness
      ↓
Check Final Answer
      ↓
Check Rubric
```

---

# 6. Reference Knowledge là trung tâm, không phải chỉ Multiple Solutions

Một Reference Knowledge nên chứa:

```text
Question
+
Expected Final Answer
+
Valid Solution Methods
+
Important Reasoning Steps
+
Rubric
+
Common Errors
+
Verification Information
```

Ví dụ:

```json
{
  "question_id": "q-001",
  "subject": "math",
  "grade": 10,
  "topic": "quadratic_equation",

  "final_answer": [
    "x = 2",
    "x = 3"
  ],

  "solution_methods": [
    {
      "method": "factorization",
      "steps": [
        "Transform x^2 - 5x + 6 into (x-2)(x-3)",
        "Apply zero-product property",
        "Conclude x=2 or x=3"
      ]
    },
    {
      "method": "discriminant",
      "steps": [
        "Identify a=1, b=-5, c=6",
        "Calculate delta=1",
        "Apply quadratic formula",
        "Conclude x=2 or x=3"
      ]
    },
    {
      "method": "viete",
      "steps": [
        "Use x1+x2=5",
        "Use x1*x2=6",
        "Determine x1=2, x2=3"
      ]
    }
  ],

  "rubric": [
    {
      "criterion": "Select a valid solving method",
      "score": 0.5
    },
    {
      "criterion": "Perform transformations/calculation correctly",
      "score": 0.5
    },
    {
      "criterion": "Derive valid roots",
      "score": 0.5
    },
    {
      "criterion": "Provide complete final conclusion",
      "score": 0.5
    }
  ],

  "max_score": 2.0
}
```

---

# 7. Tại sao cần nhiều phương pháp giải?

Toán – Lý – Hóa có thể có nhiều cách giải hợp lệ.

Ví dụ phương trình bậc hai:

```text
Method A: Phân tích nhân tử
Method B: Delta
Method C: Viète
Method D: Hoàn thành bình phương
```

Mục tiêu không phải:

> Sinh càng nhiều càng tốt.

Mà là:

> Sinh các phương pháp **khác nhau về bản chất**, hợp lệ và phù hợp chương trình học.

Không nên sinh:

```text
Solution 1: Delta
Solution 2: Delta nhưng viết dài hơn
Solution 3: Delta nhưng đổi cách diễn đạt
```

Đó không phải 3 phương pháp.

Nên sinh:

```text
Method 1: Delta
Method 2: Factorization
Method 3: Viète
```

---

# 8. Vai trò của RAG

Vấn đề:

LLM general-purpose có thể:

- giải đúng nhưng khác cách giáo viên Việt Nam dạy;
- sử dụng kiến thức ngoài cấp học;
- dùng phương pháp chưa học;
- bỏ bước trình bày;
- dùng notation lạ;
- giải quá hàn lâm;
- giải bằng cách không phù hợp tiêu chí chấm.

Do đó RAG được dùng để cung cấp:

```text
Vietnam Curriculum Knowledge
+
Teaching Methods
+
Worked Examples
+
Problem Types
+
Expected Reasoning Style
```

RAG **không chỉ để trả lời kiến thức**.

Trong hệ thống này RAG đóng vai trò:

> Định hướng solver/grader theo phương pháp và chuẩn trình bày phù hợp chương trình học Việt Nam.

---

# 9. Không nên xây RAG bằng cách scrape → cắt 500 token → embedding

Không nên:

```text
Website
  ↓
HTML
  ↓
Plain Text
  ↓
500 tokens/chunk
  ↓
Embedding
```

Vấn đề:

- chunk có thể bắt đầu giữa một lời giải;
- mất thông tin chương;
- mất dạng bài;
- mất phương pháp;
- phương pháp và ví dụ bị tách rời;
- lời giải có thể bị chia thành nhiều chunk;
- retrieval lấy được “x1 = 3” mà không biết câu hỏi;
- khó lọc theo lớp/môn/chương;
- khó debug;
- khó đánh giá retrieval.

---

# 10. Pipeline xây dựng Knowledge Base

```text
Knowledge Sources
      ↓
Raw Collection
      ↓
Parser
      ↓
Cleaning
      ↓
Structure Extraction
      ↓
Classification
      ↓
Knowledge Normalization
      ↓
Structured Knowledge Objects
      ↓
Semantic Chunking
      ↓
Metadata Enrichment
      ↓
Embedding Text Generation
      ↓
Embedding
      ↓
Vector Database
```

---

# 11. Nguồn dữ liệu

Có thể nghiên cứu từ:

- tài liệu giáo viên cung cấp;
- SGK;
- sách bài tập;
- tài liệu trường;
- tài liệu do team tự biên soạn;
- các website giáo dục;
- ngân hàng bài tập;
- nguồn được cấp phép;
- tài liệu nội bộ.

VietJack có thể hữu ích để nghiên cứu/prototype vì nội dung thường đã phân cấp:

```text
Môn
→ Lớp
→ Chương
→ Bài
→ Dạng
→ Phương pháp
→ Ví dụ
→ Lời giải
```

Tuy nhiên cần tách vấn đề kỹ thuật và vấn đề quyền sử dụng nội dung.

Đối với production, không nên mặc định nội dung public trên web đồng nghĩa với việc được phép scrape và sử dụng thương mại.

---

# 12. Knowledge Hierarchy

Cấu trúc logic nên là:

```text
SUBJECT
   ↓
GRADE
   ↓
CURRICULUM / BOOK
   ↓
CHAPTER
   ↓
LESSON
   ↓
TOPIC
   ↓
PROBLEM TYPE
   ↓
METHOD
   ↓
WORKED EXAMPLES
```

Ví dụ:

```text
Math
└── Grade 10
    └── Phương trình
        └── Phương trình bậc hai
            └── Giải phương trình bậc hai
                ├── Factorization
                │   ├── Example 01
                │   └── Example 02
                │
                ├── Delta
                │   ├── Example 01
                │   └── Example 02
                │
                └── Viète
                    ├── Example 01
                    └── Example 02
```

---

# 13. Các loại Knowledge Chunk

Phiên bản đầu nên có ít nhất:

```text
1. METHOD
2. WORKED_EXAMPLE
```

Sau này mở rộng:

```text
3. CONCEPT
4. FORMULA
5. COMMON_ERROR
6. GRADING_GUIDE
7. RUBRIC_TEMPLATE
8. EXCEPTION_CASE
```

---

# 14. METHOD Chunk

METHOD trả lời:

> Dạng bài này thường giải như thế nào?

Ví dụ:

```text
TYPE: METHOD

Subject:
Math

Grade:
10

Topic:
Quadratic Equation

Problem Type:
Solve Quadratic Equation

Method:
Discriminant

Applicable Conditions:
ax² + bx + c = 0, a ≠ 0

Steps:

1. Identify a, b, c.
2. Calculate Δ = b² - 4ac.
3. Determine sign of Δ.
4. If Δ > 0, calculate two roots.
5. If Δ = 0, calculate double root.
6. If Δ < 0, conclude no real root.
7. Write final conclusion.
```

Metadata:

```json
{
  "subject": "math",
  "grade": 10,
  "topic": "quadratic_equation",
  "problem_type": "solve_quadratic_equation",
  "method": "discriminant",
  "content_type": "method",
  "curriculum": "vietnam"
}
```

---

# 15. WORKED_EXAMPLE Chunk

WORKED_EXAMPLE là một bài cụ thể đã giải hoàn chỉnh.

```text
TYPE: WORKED_EXAMPLE

Subject:
Math

Grade:
10

Problem Type:
Quadratic Equation

Method:
Discriminant

Problem:

Giải phương trình:

x² - 5x + 6 = 0

Solution:

a = 1
b = -5
c = 6

Δ = (-5)² - 4×1×6
  = 1

x1 = (5 + 1)/2
   = 3

x2 = (5 - 1)/2
   = 2

Final Answer:

x = 2 hoặc x = 3
```

Nếu không quá dài, **giữ toàn bộ ví dụ trong một chunk**.

Không chia:

```text
Chunk A = đề
Chunk B = tính delta
Chunk C = tính x1
Chunk D = kết luận
```

vì sẽ mất semantic context.

---

# 16. Một bài nhiều cách giải

Nếu một bài có:

```text
Method A
Method B
Method C
```

nên tạo ba chunk.

```text
Problem P001

├── Chunk P001-M01
│   Method = Factorization
│
├── Chunk P001-M02
│   Method = Discriminant
│
└── Chunk P001-M03
    Method = Viete
```

Cả ba đều có:

```text
parent_id = P001
```

Nhưng khác:

```text
method
```

---

# 17. Knowledge Document Schema

Knowledge Document đại diện cho tài liệu/bài hoàn chỉnh trước khi chunk.

```json
{
  "document_id": "doc_math10_0001",

  "source": {
    "type": "website",
    "name": "source-name",
    "url": "...",
    "license": "unknown"
  },

  "subject": "math",
  "grade": 10,
  "curriculum": "vietnam",

  "book": null,

  "chapter": {
    "id": "math10_ch03",
    "name": "Phương trình và hệ phương trình"
  },

  "lesson": {
    "id": "math10_ch03_l02",
    "name": "Phương trình bậc hai"
  },

  "topic": "quadratic_equation",

  "sections": [
    {
      "section_type": "method",
      "title": "Giải bằng Delta",
      "content": "..."
    },
    {
      "section_type": "worked_example",
      "title": "Ví dụ 1",
      "content": "..."
    }
  ],

  "created_at": "...",

  "normalization_version": "kb-normalizer-v1"
}
```

---

# 18. Knowledge Chunk Schema

Chunk là object thực sự được index/retrieve.

```json
{
  "chunk_id": "math10_quad_delta_example_001",

  "parent_document_id": "doc_math10_0001",

  "parent_problem_id": "math10_quad_problem_001",

  "content_type": "worked_example",

  "subject": "math",

  "grade": 10,

  "curriculum": "vietnam",

  "book": null,

  "chapter": "Phương trình và hệ phương trình",

  "lesson": "Phương trình bậc hai",

  "topic": "quadratic_equation",

  "problem_type": "solve_quadratic_equation",

  "method": "discriminant",

  "difficulty": "basic",

  "problem": "Giải phương trình x² - 5x + 6 = 0",

  "solution": [
    "Xác định a=1, b=-5, c=6",
    "Tính Δ=1",
    "Áp dụng công thức nghiệm",
    "Tìm x1=3, x2=2"
  ],

  "final_answer": "x = 2 hoặc x = 3",

  "concepts": [
    "quadratic equation",
    "delta",
    "quadratic formula"
  ],

  "formulas": [
    "Delta = b^2 - 4ac"
  ],

  "embedding_text": "...",

  "source": {
    "name": "...",
    "url": "..."
  },

  "quality": {
    "verified": false,
    "review_status": "unreviewed"
  },

  "schema_version": 1
}
```

---

# 19. Không embedding nguyên JSON

Không nên:

```python
embedding(json.dumps(chunk))
```

Vì JSON có rất nhiều field không mang semantic value:

- id
- url
- schema_version
- timestamps
- source
- internal flags

Thay vào đó tạo riêng:

```text
embedding_text
```

---

# 20. Embedding Text

Ví dụ:

```text
Môn Toán lớp 10.

Chủ đề:
Phương trình bậc hai.

Dạng bài:
Giải phương trình bậc hai.

Phương pháp:
Công thức nghiệm Delta.

Khái niệm:
Delta, phương trình bậc hai, công thức nghiệm.

Ví dụ:
Giải x² - 5x + 6 = 0.
```

Embedding:

```text
vector = embedding(embedding_text)
```

Khi retrieve chunk, lấy toàn bộ object gồm:

```text
problem
solution
final_answer
method
metadata
```

để đưa cho LLM.

---

# 21. Metadata quan trọng

Metadata không phải để embedding.

Metadata dùng cho:

- filter;
- routing;
- retrieval control;
- evaluation;
- debug.

## Metadata chung

```text
subject
grade
curriculum
book
chapter
lesson
topic
problem_type
method
content_type
difficulty
concepts
source
verification_status
```

---

# 22. Metadata riêng cho Toán

Nên cân nhắc:

```text
equation_type
geometry_type
algebra_topic
variables
constraints
theorems
formulas
method
```

Ví dụ:

```json
{
  "subject": "math",
  "problem_type": "solve_quadratic_equation",
  "equation_type": "quadratic",
  "method": "discriminant",
  "concepts": [
    "delta",
    "roots"
  ]
}
```

---

# 23. Metadata riêng cho Vật lý

```text
physics_domain
quantities
units
formulas
laws
assumptions
problem_type
method
```

Ví dụ:

```json
{
  "subject": "physics",
  "grade": 10,
  "chapter": "Động lực học",
  "topic": "Newton Second Law",
  "problem_type": "calculate_acceleration",
  "method": "newton_second_law",
  "quantities": [
    "force",
    "mass",
    "acceleration"
  ],
  "formulas": [
    "F = ma"
  ],
  "units": [
    "N",
    "kg",
    "m/s^2"
  ]
}
```

---

# 24. Metadata riêng cho Hóa học

```text
chemistry_domain
substances
reaction_type
chemical_equations
conditions
units
concepts
method
```

Ví dụ:

```json
{
  "subject": "chemistry",
  "grade": 10,
  "topic": "stoichiometry",
  "problem_type": "calculate_moles",
  "method": "mole_ratio",
  "substances": [
    "H2",
    "O2",
    "H2O"
  ],
  "chemical_equations": [
    "2H2 + O2 -> 2H2O"
  ]
}
```

---

# 25. Retrieval Pipeline

Không nên chỉ:

```text
Question
  ↓
Vector Search
```

Nên:

```text
Question
  ↓
Query Understanding
  ↓
Metadata Classification
  ↓
Metadata Filter
  ↓
Hybrid Search
  ↓
Reranking
  ↓
Diversity Selection
  ↓
Context Builder
```

---

# 26. Query Understanding

Ví dụ:

```text
Giải phương trình:

2x² - 7x + 3 = 0
```

Classifier:

```json
{
  "subject": "math",
  "grade": 10,
  "topic": "quadratic_equation",
  "problem_type": "solve_quadratic_equation",
  "possible_methods": [
    "factorization",
    "discriminant",
    "viete"
  ]
}
```

Không nhất thiết tất cả field phải chắc chắn.

Có thể:

```json
{
  "grade": null,
  "grade_confidence": 0.42
}
```

Nếu confidence thấp:

```text
không hard-filter grade
```

---

# 27. Metadata Filter

Ví dụ:

```text
subject = math
AND
problem_type = solve_quadratic_equation
```

Có thể filter thêm:

```text
grade = 10
```

nếu grade chắc chắn.

Mục tiêu:

```text
100,000 chunks
     ↓
filter
     ↓
2,000 relevant chunks
```

sau đó mới similarity search.

---

# 28. Hybrid Search

Cần kết hợp:

```text
Vector Search
+
Lexical Search
```

Vector Search tốt cho semantic.

Lexical tốt cho:

- ký hiệu;
- tên công thức;
- hóa chất;
- đơn vị;
- biến;
- từ khóa chính xác;
- thuật ngữ chương.

Ví dụ các khác biệt rất quan trọng:

```text
H2SO4
vs
H2SO3
```

hoặc:

```text
m/s
vs
m/s²
```

Vector similarity có thể xem chúng khá giống nhau.

Lexical search hỗ trợ kiểm soát điều này.

---

# 29. Reranking

Sau retrieval ban đầu:

```text
Top 30
```

reranker chọn:

```text
Top 5 – 10
```

dựa trên:

```text
Question ↔ Chunk
```

Reranker giúp bỏ các chunk:

- cùng chủ đề nhưng khác dạng;
- cùng từ khóa nhưng không đúng ý;
- ví dụ gần giống nhưng sai phương pháp cần tìm.

---

# 30. Diversity Selection

Không muốn Top 5 đều là:

```text
Delta
Delta
Delta
Delta
Delta
```

Nếu mục tiêu Solver cần nhiều cách giải.

Nên chọn:

```text
2 METHOD chunks
+
3 WORKED_EXAMPLE chunks
```

và ưu tiên đa dạng:

```text
1 Delta
1 Factorization
1 Viète
```

---

# 31. Context đưa vào Solver LLM

Ví dụ:

```text
QUESTION

Giải:
2x² - 7x + 3 = 0

--------------------------------

CURRICULUM CONTEXT

Subject: Math
Grade: 10

--------------------------------

VALID METHODS

METHOD 1:
Discriminant
...

METHOD 2:
Factorization
...

METHOD 3:
Viete
...

--------------------------------

WORKED EXAMPLES

Example A:
...

Example B:
...

--------------------------------

TEACHER ANSWER

Nếu có:
x = 3, x = 1/2
```

Solver được yêu cầu:

```text
- chỉ sử dụng phương pháp phù hợp;
- ưu tiên phương pháp trong context;
- không sinh cách giải trùng bản chất;
- kiểm tra final answer;
- sinh key steps;
- sinh rubric.
```

---

# 32. Reference Generator Output

```json
{
  "question_id": "q-001",

  "reference_source": "teacher_plus_ai",

  "expected_answers": [
    "x=3",
    "x=1/2"
  ],

  "methods": [
    {
      "method_id": "m01",
      "name": "factorization",
      "steps": []
    },
    {
      "method_id": "m02",
      "name": "discriminant",
      "steps": []
    }
  ],

  "rubric": [],

  "common_errors": [],

  "verification": {
    "status": "verified",
    "confidence": 0.97
  }
}
```

---

# 33. Verification Layer

Không nên:

```text
Solver LLM
    ↓
Save
```

Nên:

```text
Solver
 ↓
Verifier
 ↓
Save
```

Verifier có thể kết hợp rule/tool theo môn.

---

# 34. Verification cho Toán

Có thể kiểm tra:

- nghiệm có thỏa phương trình không;
- phép biến đổi đại số;
- kết quả số;
- biểu thức tương đương;
- điều kiện xác định;
- nghiệm ngoại lai.

Ví dụ:

```text
Reference says x=2,3
```

Verifier substitute:

```text
x=2 → 4 - 10 + 6 = 0
x=3 → 9 - 15 + 6 = 0
```

Pass.

---

# 35. Verification cho Vật lý

Kiểm tra:

```text
formula
units
dimension
numeric result
assumption
```

Ví dụ:

```text
F = ma

10 N / 2 kg = 5 m/s²
```

Kiểm tra đơn vị:

```text
N/kg = m/s²
```

---

# 36. Verification cho Hóa học

Kiểm tra:

- cân bằng phương trình;
- bảo toàn nguyên tố;
- hệ số;
- mol;
- khối lượng mol;
- tỉ lệ phản ứng;
- đơn vị.

---

# 37. Student Submission Pipeline

```text
Student Upload / Submit
       ↓
Input Processing
       ↓
OCR nếu cần
       ↓
Formula Recognition
       ↓
Structure Extraction
       ↓
Student Solution JSON
```

Ví dụ:

```json
{
  "question_id": "q-001",

  "raw_text": "...",

  "steps": [
    {
      "sequence": 1,
      "content": "Delta = 25 - 24 = 1"
    },
    {
      "sequence": 2,
      "content": "x1 = 3"
    },
    {
      "sequence": 3,
      "content": "x2 = 3"
    }
  ],

  "final_answer": "x=3"
}
```

---

# 38. Grading Pipeline

```text
Student Solution
      +
Reference Knowledge
      ↓
Method Detection
      ↓
Step Alignment
      ↓
Step Verification
      ↓
Rubric Evaluation
      ↓
Final Answer Evaluation
      ↓
Error Classification
      ↓
Score Proposal
      ↓
Confidence
```

---

# 39. Method Detection

Ví dụ:

```text
Student:

Δ = 1
x1 = ...
x2 = ...
```

Output:

```json
{
  "detected_method": "discriminant",
  "confidence": 0.99
}
```

Nếu student dùng phương pháp khác hoàn toàn:

```json
{
  "detected_method": "unknown_valid_candidate",
  "confidence": 0.53
}
```

Không được tự động kết luận:

```text
unknown = wrong
```

Unknown nên trigger:

```text
Strong Grader
hoặc
Teacher Review
```

---

# 40. Step Alignment

Reference:

```text
1. Identify coefficients
2. Calculate delta
3. Apply root formula
4. Conclude
```

Student:

```text
1. Delta = 1
2. x1 = 3
3. x2 = 2
```

Không cần student phải viết bước:

```text
a=1, b=-5, c=6
```

nếu các bước sau chứng minh họ đã xác định đúng.

Grader phải hiểu:

```text
Student step ↔ Reference reasoning step
```

không phải:

```text
Student sentence ↔ Reference sentence
```

---

# 41. Error Classification

Nên phân loại lỗi:

```text
concept_error
formula_error
transformation_error
calculation_error
unit_error
condition_error
missing_step
incomplete_conclusion
wrong_final_answer
unsupported_method
ambiguous_work
ocr_uncertain
```

Ví dụ:

```json
{
  "step": 3,
  "status": "incorrect",
  "error_type": "calculation_error",
  "student_expression": "(5-1)/2 = 3",
  "expected": "(5-1)/2 = 2"
}
```

---

# 42. Consequential Error

Đây là phần rất quan trọng.

Học sinh có thể sai ở bước trước nhưng các bước sau xử lý đúng dựa trên kết quả sai.

Ví dụ:

```text
Student:

x = 4

Sau đó sử dụng x=4 rất đúng trong các bước tiếp theo.
```

Không nên trừ lỗi giống nhau nhiều lần.

Grader cần đánh dấu:

```text
root_error = step 2
downstream_steps = logically consistent
```

Ví dụ:

```json
{
  "primary_error_step": 2,
  "error_type": "calculation_error",
  "downstream_consistency": true
}
```

Rubric có thể chỉ trừ vào criterion tương ứng.

---

# 43. Grading Output

```json
{
  "question_id": "q-001",

  "detected_method": {
    "name": "discriminant",
    "confidence": 0.98
  },

  "step_evaluations": [
    {
      "student_step": "Delta = 25 - 24 = 1",
      "status": "correct",
      "matched_criterion": "calculate_delta"
    },
    {
      "student_step": "x1 = 3",
      "status": "correct"
    },
    {
      "student_step": "x2 = 3",
      "status": "incorrect",
      "error_type": "calculation_error",
      "reason": "(5-1)/2 should equal 2"
    }
  ],

  "final_answer": {
    "status": "partially_correct"
  },

  "rubric_result": [
    {
      "criterion": "Valid solving method",
      "awarded": 0.5,
      "max": 0.5
    },
    {
      "criterion": "Delta calculation",
      "awarded": 0.5,
      "max": 0.5
    },
    {
      "criterion": "Root calculation",
      "awarded": 0.25,
      "max": 0.5
    },
    {
      "criterion": "Final conclusion",
      "awarded": 0.0,
      "max": 0.5
    }
  ],

  "suggested_score": 1.25,

  "max_score": 2.0,

  "confidence": 0.93,

  "needs_teacher_review": false
}
```

---

# 44. Model Strategy

Không nên cố định:

```text
Strong Model = Solve
Cheap Model = Grade
```

Nên:

```text
Strong Solver
      ↓
Reference Generation

Cheap Grader
      ↓
Common / Easy Cases

Strong Grader
      ↓
Hard / Uncertain Cases
```

---

# 45. Confidence Routing

Ví dụ:

```text
Cheap Grader
     ↓
Confidence >= threshold?
     │
 ┌───┴────┐
 │        │
YES      NO
 │        │
 ▼        ▼
Result   Strong Grader
```

Không nên tin tuyệt đối vào `confidence` do LLM tự khai.

Có thể tính thêm system confidence từ:

```text
method recognition
+
reference agreement
+
verifier status
+
OCR quality
+
rubric coverage
+
grader consistency
```

---

# 46. Khi nào bắt buộc Teacher Review?

Ví dụ:

```text
OCR confidence thấp
unknown method
strong grader disagreement
reference unverified
teacher answer conflicts AI
ambiguous handwritten content
score near pass/fail boundary
unsupported solution method
```

Output:

```text
needs_teacher_review = true
```

---

# 47. Teacher Review UI

Ví dụ:

```text
┌─────────────────────────────────────────────┐
│ Câu 3                         Max: 2.0       │
├─────────────────────────────────────────────┤
│ AI đề xuất: 1.25 / 2.0                     │
│ Confidence: 93%                            │
│                                             │
│ Method detected: Delta                     │
│                                             │
│ ✓ Tính Delta đúng                          │
│ ✓ Tính x1 đúng                             │
│ ✗ Tính x2 sai                              │
│   (5-1)/2 phải bằng 2                      │
│                                             │
│ Final answer: Incomplete                    │
│                                             │
│ Điểm: [1.25] / 2.0                         │
│                                             │
│ [Accept] [Edit Score] [Open Student Work]  │
└─────────────────────────────────────────────┘
```

---

# 48. Dữ liệu cần lưu sau khi Teacher Review

Không chỉ lưu final score.

Nên lưu:

```text
ai_suggested_score
teacher_final_score
teacher_changed
change_delta
teacher_reason
grader_confidence
reference_version
model_version
prompt_version
rag_version
```

Ví dụ:

```json
{
  "ai_suggested_score": 1.25,
  "teacher_final_score": 1.5,
  "teacher_changed": true,
  "change_delta": 0.25,

  "grading_version": "grader-v1",

  "reference_version": "ref-v1",

  "rag_version": "rag-v1"
}
```

Dữ liệu này cực kỳ hữu ích để evaluation sau này.

---

# 49. Evaluation – Không được chỉ test vài bài đẹp

Cần tạo benchmark.

Ví dụ:

```text
50 đề
×
10 bài làm / câu
```

Bao gồm:

```text
correct solution
alternative valid solution
minor calculation error
wrong formula
wrong final answer
missing conclusion
unusual solution
poor handwriting
OCR noise
partially correct
```

---

# 50. Các metric quan trọng

Không chỉ đo accuracy final score.

Nên đo:

## Reference Generation

```text
final_answer_accuracy
method_validity
curriculum_fit
rubric_quality
```

## Retrieval

```text
Recall@K
Precision@K
Method Coverage
Problem-Type Accuracy
```

## Grading

```text
Exact Score Agreement
Score MAE
Within-0.25 Agreement
Error Detection Precision
Error Detection Recall
Teacher Override Rate
```

---

# 51. Metric quan trọng nhất trong thực tế

Ví dụ:

```text
Teacher Override Rate
```

Nếu 1000 câu:

```text
AI proposal accepted: 940
Teacher changed: 60
```

Override:

```text
6%
```

Nhưng phải phân tích:

```text
AI higher than teacher?
AI lower than teacher?
Which subject?
Which problem type?
Which method?
```

---

# 52. Retrieval Evaluation

Tạo query test:

```text
Q001:
Giải phương trình 2x² - 7x + 3 = 0
```

Expected:

```text
problem_type = quadratic_equation

Methods expected:
- factorization
- delta
```

Retrieve Top K.

Check:

```text
Top 5 có method phù hợp không?
Top 5 có ví dụ cùng dạng không?
Có bị lấy sai chương không?
```

---

# 53. Dataset V1 – Không làm quá rộng

Không nên bắt đầu:

```text
Math + Physics + Chemistry
Grade 6 → 12
```

Nên chọn một scope nhỏ.

Ví dụ:

```text
Math Grade 10

3 chapters
```

Mỗi chapter:

```text
5–10 problem types
```

Mỗi problem type:

```text
2–5 methods
```

Mỗi method:

```text
10–20 worked examples
```

Ví dụ:

```text
Quadratic Equation

├── Delta
│   ├── 20 examples
│
├── Factorization
│   ├── 20 examples
│
└── Viete
    ├── 20 examples
```

Đủ để đánh giá pipeline.

---

# 54. Gợi ý thư mục project Knowledge Base

```text
knowledge-base/

├── data/
│   ├── raw/
│   │   ├── math/
│   │   ├── physics/
│   │   └── chemistry/
│   │
│   ├── parsed/
│   │
│   ├── normalized/
│   │
│   ├── chunks/
│   │
│   └── evaluation/
│
├── src/
│   ├── collectors/
│   │   ├── html_collector.py
│   │   ├── pdf_collector.py
│   │   └── docx_collector.py
│   │
│   ├── parsers/
│   │   ├── html_parser.py
│   │   ├── pdf_parser.py
│   │   └── docx_parser.py
│   │
│   ├── normalization/
│   │   ├── content_cleaner.py
│   │   ├── subject_classifier.py
│   │   ├── problem_classifier.py
│   │   ├── method_classifier.py
│   │   └── schema_normalizer.py
│   │
│   ├── chunking/
│   │   ├── method_chunker.py
│   │   ├── example_chunker.py
│   │   └── chunk_validator.py
│   │
│   ├── embedding/
│   │   ├── embedding_text_builder.py
│   │   ├── embedding_client.py
│   │   └── vector_repository.py
│   │
│   ├── retrieval/
│   │   ├── query_classifier.py
│   │   ├── hybrid_retriever.py
│   │   ├── reranker.py
│   │   └── context_builder.py
│   │
│   └── evaluation/
│       ├── retrieval_eval.py
│       ├── reference_eval.py
│       └── grading_eval.py
│
├── schemas/
│   ├── knowledge_document.schema.json
│   ├── knowledge_chunk.schema.json
│   ├── reference_solution.schema.json
│   └── grading_result.schema.json
│
├── scripts/
│   ├── collect_data.py
│   ├── normalize_data.py
│   ├── build_chunks.py
│   ├── build_embeddings.py
│   └── run_evaluation.py
│
└── README.md
```

---

# 55. Pipeline ingest nên chạy độc lập

Không nên embed ngay trong crawler.

Nên:

```text
Collect
  ↓
Raw

Parse
  ↓
Parsed

Normalize
  ↓
Normalized

Chunk
  ↓
Chunks

Embed
  ↓
Vector DB
```

Ưu điểm:

- dễ debug;
- chạy lại từng stage;
- không cần scrape lại;
- dễ đổi embedding model;
- dễ đổi chunking strategy;
- dễ versioning.

---

# 56. Versioning

Rất quan trọng.

Lưu:

```text
parser_version
normalizer_version
chunking_version
embedding_model
embedding_version
retrieval_version
```

Ví dụ:

```json
{
  "parser_version": "html-parser-v1",
  "normalizer_version": "kb-normalizer-v2",
  "chunking_version": "semantic-chunker-v1",
  "embedding_model": "embedding-model-x",
  "embedding_version": "embed-v1"
}
```

---

# 57. Không được silently overwrite vector data

Nếu đổi embedding model:

```text
embed-v1
→
embed-v2
```

nên tạo index/version mới.

Không mix:

```text
Vector 1536 dimensions
+
Vector 3072 dimensions
```

trong cùng index.

---

# 58. Deduplication

Nguồn giáo dục có thể duplicate rất nhiều.

Cần dedupe:

```text
exact duplicate
near duplicate
same problem different formatting
same solution copied across sources
```

Có thể dùng:

```text
normalized_problem_hash
normalized_solution_hash
```

Ví dụ normalization:

```text
x^2 - 5x + 6 = 0

x²-5x+6=0
```

nên có khả năng nhận diện cùng một bài.

---

# 59. Quality Gate trước khi embedding

Chunk chỉ được index nếu đạt tối thiểu:

```text
subject exists
problem_type exists
content_type exists

worked_example:
  problem exists
  solution exists

method:
  method exists
  steps not empty
```

Nếu không đạt:

```text
review_queue
```

---

# 60. Knowledge Quality

Có thể lưu:

```json
{
  "quality": {
    "completeness": 0.95,
    "structure_confidence": 0.93,
    "solution_verified": true,
    "teacher_verified": false
  }
}
```

Sau retrieval có thể ưu tiên:

```text
verified > unverified
```

---

# 61. RAG Source Priority

Có thể áp dụng ranking bonus:

```text
Teacher-approved
      >
Internal verified KB
      >
Trusted licensed source
      >
Unverified external source
```

Ví dụ score:

```text
retrieval_score
+
source_quality_bonus
```

---

# 62. Không dùng RAG để ép student phải giống sample

RAG được dùng cho:

```text
Solver
→ biết cách giải phù hợp

Grader
→ biết phương pháp hợp lệ
```

Không phải:

```text
Student phải giống retrieved example
```

Student có thể dùng cách khác.

Nếu grader thấy:

```text
unknown method
but mathematically valid candidate
```

thì route:

```text
Strong Grader
```

---

# 63. Prompting – Solver

Solver prompt nên yêu cầu structured output.

Ví dụ logic:

```text
You are generating reference knowledge for a Vietnamese STEM grading system.

Use teacher-provided answer as the primary reference if available.

Use retrieved curriculum context as guidance.

Generate only meaningfully different valid solution methods.

Do not generate duplicate methods with different wording.

For each method provide:
- applicability
- key steps
- final answer
- important checkpoints
- common mistakes

Then generate:
- grading rubric
- expected final answer
- verification information
```

Không dùng free text output nếu BE cần xử lý.

---

# 64. Prompting – Grader

Grader không được hỏi:

```text
Compare student answer with reference and give score.
```

Quá mơ hồ.

Nên yêu cầu:

```text
1. Detect student's solving method.
2. Determine whether the method is valid.
3. Align student steps to rubric/key reasoning.
4. Evaluate each step.
5. Identify the first meaningful error.
6. Detect consequential errors.
7. Evaluate final answer.
8. Score each rubric criterion.
9. Return evidence.
10. Return confidence and review flag.
```

---

# 65. Grader phải trả Evidence

Không chấp nhận output:

```json
{
  "score": 7
}
```

Phải có:

```json
{
  "score": 7,
  "reasons": [],
  "step_evaluations": [],
  "rubric_result": [],
  "confidence": 0.91
}
```

---

# 66. Observability

Mỗi grading request nên có:

```text
request_id
student_submission_id
question_id
reference_id
reference_version
retrieval_trace_id
model_name
prompt_version
```

Để debug:

```text
Tại sao học sinh này bị chấm 1.25?
```

phải trace được.

---

# 67. Logging RAG

Nên log:

```text
query
filters
retrieved_chunk_ids
raw retrieval scores
reranked scores
selected context
```

Không chỉ log prompt cuối.

---

# 68. Failure Modes cần chuẩn bị

## RAG retrieve sai

```text
Question:
quadratic equation

Retrieve:
linear equation
```

→ cần classifier + metadata filter.

## RAG toàn ví dụ cùng method

→ cần diversity selector.

## Solver sai đáp án

→ verifier + teacher answer priority.

## Student dùng cách chưa có trong reference

→ không đánh sai tự động.

## OCR sai công thức

→ grading confidence thấp + teacher review.

## Cheap grader không chắc

→ strong grader.

## Strong grader vẫn không chắc

→ teacher review.

---

# 69. Các Phase triển khai

## Phase 0 – Chốt schema

Deliverables:

```text
KnowledgeDocument schema
KnowledgeChunk schema
ReferenceKnowledge schema
GradingResult schema
```

Không code crawler trước khi schema tương đối ổn.

---

## Phase 1 – Dataset nhỏ

Scope:

```text
Math Grade 10
1–3 chapters
```

Collect thủ công hoặc semi-automatic.

Mục tiêu:

```text
100–300 high-quality chunks
```

Không cần hàng chục nghìn chunk.

---

## Phase 2 – Basic RAG

Implement:

```text
metadata filter
+
vector search
```

Test retrieval.

---

## Phase 3 – Hybrid RAG

Thêm:

```text
lexical search
+
reranking
+
diversity
```

So sánh với Phase 2.

---

## Phase 4 – Reference Generator

```text
Question
+
RAG
+
Teacher solution
      ↓
Reference Knowledge
```

Teacher review reference.

---

## Phase 5 – Grader V1

Chỉ grade:

```text
text / typed student solution
```

Chưa cần handwriting OCR.

Mục tiêu:

```text
đánh giá reasoning pipeline trước.
```

---

## Phase 6 – Handwriting / Image Answer

Thêm:

```text
Student Image/PDF
      ↓
OCR
      ↓
Structure
      ↓
Grading
```

Tách OCR accuracy và grading accuracy.

---

## Phase 7 – Model Routing

```text
Cheap Grader
+
Strong Grader fallback
```

Tối ưu cost.

---

## Phase 8 – Teacher Feedback Learning

Không nhất thiết train model ngay.

Trước tiên thu:

```text
AI score
Teacher score
AI reasons
Teacher correction
```

Sau đó dùng để:

- cải thiện prompt;
- cải thiện rubric;
- cải thiện RAG;
- tạo benchmark;
- sau này mới cân nhắc fine-tune.

---

# 70. Definition of Done cho RAG V1

Không nên nói:

> Embedding chạy được = done.

RAG V1 chỉ nên được xem là đạt khi:

```text
1. Query classification đủ ổn.
2. Retrieve đúng problem type.
3. Retrieve được ít nhất một method phù hợp.
4. Retrieve được worked example cùng dạng.
5. Không thường xuyên retrieve sai chương.
6. Solver sử dụng context đúng.
7. Reference answer đạt benchmark.
```

---

# 71. Definition of Done cho Grading V1

Ví dụ:

```text
Teacher benchmark:
200 student solutions
```

Target ban đầu có thể đo:

```text
High agreement on correct/incorrect final answer
Low score MAE
High detection of major reasoning errors
Low severe overgrading rate
Low severe undergrading rate
Teacher override rate tracked
```

Không nên đặt mục tiêu:

```text
AI đúng 100%
```

ngay từ đầu.

---

# 72. Quy tắc an toàn nghiệp vụ

Hệ thống phải giữ:

```text
AI Suggested Score != Final Score
```

trừ khi sau này business quyết định auto-grade một subset rất rõ.

Phiên bản hiện tại:

```text
AI
 ↓
Suggestion
 ↓
Teacher
 ↓
Final
```

---

# 73. Kiến trúc cuối cùng đề xuất

```text
                         ┌────────────────────┐
                         │   Knowledge Base   │
                         │                    │
                         │ METHOD             │
                         │ WORKED_EXAMPLE     │
                         │ RUBRIC             │
                         │ COMMON_ERROR       │
                         └─────────┬──────────┘
                                   │
                                   │ RAG
                                   ▼
┌─────────────┐        ┌──────────────────────────┐
│ Exam Import │───────▶│ Reference Generator      │
└─────────────┘        │                           │
                       │ Strong Solver             │
                       │ + Teacher Answer          │
                       │ + RAG                     │
                       └────────────┬──────────────┘
                                    │
                                    ▼
                       ┌──────────────────────────┐
                       │ Reference Knowledge       │
                       │                           │
                       │ Final Answer              │
                       │ Methods                   │
                       │ Key Steps                 │
                       │ Rubric                    │
                       │ Common Errors             │
                       └────────────┬──────────────┘
                                    │
                                    │
Student Submission ────────────────▶│
                                    ▼
                       ┌──────────────────────────┐
                       │ Cheap Grader              │
                       └────────────┬──────────────┘
                                    │
                           confidence/risk
                                    │
                         ┌──────────┴──────────┐
                         │                     │
                       HIGH                   LOW
                         │                     │
                         │                     ▼
                         │           ┌──────────────────┐
                         │           │ Strong Grader     │
                         │           └────────┬─────────┘
                         │                    │
                         └──────────┬─────────┘
                                    ▼
                       ┌──────────────────────────┐
                       │ Suggested Grading Result │
                       │                           │
                       │ score                     │
                       │ evidence                  │
                       │ errors                    │
                       │ confidence                │
                       └────────────┬──────────────┘
                                    │
                                    ▼
                       ┌──────────────────────────┐
                       │ Teacher Review            │
                       └────────────┬──────────────┘
                                    │
                                    ▼
                              FINAL SCORE
```

---

# 74. Thứ tự triển khai khuyến nghị cho team

Không code mọi thứ cùng lúc.

## Bước 1

Chốt:

```text
schema
```

## Bước 2

Tạo:

```text
dataset nhỏ chất lượng cao
```

## Bước 3

Build:

```text
chunking + metadata
```

## Bước 4

Build:

```text
embedding + retrieval
```

## Bước 5

Đánh giá:

```text
retrieval
```

## Bước 6

Build:

```text
reference generator
```

## Bước 7

Đánh giá:

```text
reference quality
```

## Bước 8

Build:

```text
grader
```

## Bước 9

Đánh giá:

```text
grading vs teacher
```

## Bước 10

Thêm:

```text
cheap → strong routing
```

## Bước 11

Thêm:

```text
handwriting OCR
```

## Bước 12

Tối ưu:

```text
cost
latency
quality
```

---

# 75. Checklist cho member

## Dataset

- [ ] Xác định subject.
- [ ] Xác định grade.
- [ ] Xác định chapter.
- [ ] Xác định lesson.
- [ ] Xác định problem type.
- [ ] Xác định method.
- [ ] Parse problem.
- [ ] Parse solution.
- [ ] Parse final answer.
- [ ] Gắn source.
- [ ] Kiểm tra duplicate.
- [ ] Kiểm tra quality.

## Chunking

- [ ] METHOD không bị cắt giữa steps.
- [ ] WORKED_EXAMPLE giữ problem + solution.
- [ ] Một method một chunk nếu nhiều phương pháp.
- [ ] Có parent_id.
- [ ] Có metadata.
- [ ] Có embedding_text.

## Embedding

- [ ] Không embedding raw JSON.
- [ ] Không embedding ID/URL vô nghĩa.
- [ ] Embedding text có semantic labels.
- [ ] Embedding model được version.
- [ ] Vector index được version.

## Retrieval

- [ ] Query classification.
- [ ] Metadata filtering.
- [ ] Vector retrieval.
- [ ] Lexical retrieval.
- [ ] Reranking.
- [ ] Diversity selection.
- [ ] Trace retrieved chunks.

## Reference Generation

- [ ] Teacher answer priority.
- [ ] Multiple meaningful methods.
- [ ] No duplicate methods.
- [ ] Final answer.
- [ ] Key steps.
- [ ] Rubric.
- [ ] Verification.
- [ ] Save version.

## Grading

- [ ] Detect method.
- [ ] Step alignment.
- [ ] Step correctness.
- [ ] Final answer check.
- [ ] Rubric scoring.
- [ ] Error classification.
- [ ] Consequential error.
- [ ] Evidence.
- [ ] Confidence.
- [ ] Review flag.

## Teacher Review

- [ ] Suggested score.
- [ ] Explanation.
- [ ] Correct/incorrect steps.
- [ ] Editable score.
- [ ] Final approve.
- [ ] Store teacher correction.

---

# 76. Kết luận

Thiết kế cốt lõi của hệ thống không nên là:

```text
AI sinh lời giải
      ↓
Student giống lời giải bao nhiêu
      ↓
Score
```

Mà nên là:

```text
Curriculum Knowledge
      ↓
RAG
      ↓
Reference Knowledge
      │
      ├── Final Answer
      ├── Valid Methods
      ├── Key Reasoning Steps
      ├── Rubric
      └── Common Errors
      ↓
Student Solution
      ↓
Reasoning-Aware Grader
      │
      ├── Detect Method
      ├── Validate Steps
      ├── Detect Errors
      ├── Score Rubric
      └── Provide Evidence
      ↓
AI Suggested Score
      ↓
Teacher Review
      ↓
Final Score
```

Ba nguyên tắc cần giữ xuyên suốt:

1. **Teacher-provided knowledge có độ ưu tiên cao hơn AI-generated knowledge.**
2. **Chấm theo reasoning + rubric, không chấm theo độ giống lời giải mẫu.**
3. **Tối ưu RAG bằng cấu trúc knowledge và metadata trước khi nghĩ đến embedding model.**

Nếu ba phần này làm tốt thì chất lượng của toàn pipeline sẽ ổn định hơn đáng kể so với một hệ thống chỉ dựa vào prompt + vector similarity + LLM chấm trực tiếp.
