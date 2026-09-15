# Master Implementation Plan - AI Essay Grading & RAG Pipeline (STEM)

> **Baseline bắt buộc:** `docs/TuteClass_AI_Essay_Grading_RAG_Pipeline.md` là source of truth về tư duy AI/RAG/grading.  
> **Mục đích file này:** biến baseline đó thành kế hoạch triển khai production có phase, module, config, test, metric, kiểm soát lỗi, audit và hướng scale.

---

## 1. Executive Summary

Hệ thống AI chấm tự luận STEM không nên được thiết kế theo kiểu:

```text
Student answer
  -> LLM reads everything
  -> LLM gives score
```

Thiết kế đúng phải là:

```text
Curated Knowledge Base
  -> RAG
  -> ReferenceKnowledge versioned
  -> Student step extraction
  -> Method detection
  -> Step alignment
  -> Deterministic verifier first
  -> LLM adjudicator only when ambiguous
  -> Suggested score + evidence
  -> Teacher final decision
```

File pipeline RAG trong `docs` đã định nghĩa đúng hướng: **AI hỗ trợ giáo viên**, **RAG phải dựa trên structured knowledge**, **không chấm bằng độ giống lời giải mẫu**, và **cần evaluation thực chất**. File implementation plan này bổ sung các cơ chế production mà baseline chưa đóng chi tiết: config separation, cost guardrails, external source governance, job state machine, audit replay, dual-index re-embedding, release thresholds và verifier routing.

---

## 2. Quan Hệ Giữa File Baseline Và Implementation Plan

| Hạng mục | `TuteClass_AI_Essay_Grading_RAG_Pipeline.md` | File này |
|---|---|---|
| Vai trò | Source of truth về kiến trúc AI/RAG/grading | Production implementation spec |
| Trọng tâm | Thiết kế đúng, nghiệp vụ, RAG quality, evaluation | Module, phase, config, runtime, tests, observability |
| RAG | Query understanding, metadata filter, hybrid search, rerank, diversity, context builder | Cụ thể hóa bằng service, YAML weights, scoring trace, soft fallback |
| Knowledge Base | Knowledge hierarchy, semantic chunking, embedding_text, quality | Cụ thể hóa bằng schema, quality gate rule engine, source governance |
| Grading | Reasoning-aware grading, teacher review | Tiered grading, verifier router, carry-over error modeling |
| Production scale | Có định hướng | Thêm queue isolation, DLQ, circuit breaker, token budget |
| Evaluation | Nêu metric cần đo | Thêm acceptance thresholds và benchmark gates |

Quy tắc sử dụng:

```text
Nếu implementation plan mâu thuẫn với baseline docs:
  ưu tiên baseline docs về nguyên tắc AI/nghiệp vụ
  ưu tiên implementation plan về cấu trúc module/runtime khi không mâu thuẫn
```

---

## 3. Những Điểm Sáng Bổ Sung So Với Baseline

### 3.1. Config Separation

Baseline nói cần versioning, metrics và control, nhưng chưa quy định rõ các ngưỡng và trọng số nằm ở đâu. File này yêu cầu tách config thành 3 lớp:

```text
.env
  -> secret, runtime caps, release thresholds, model/db settings

app/core/config.py
  -> typed settings, validation, default values

config/retrieval.yaml
  -> retrieval weights, context budget, tuning knobs
```

Mục đích:

- Không hard-code cost cap, token cap, threshold, retrieval weight trong logic.
- Có thể tune retrieval bằng benchmark mà không sửa code.
- Có thể thay đổi ngân sách theo môi trường staging/prod.
- Có thể rollback config khi chất lượng giảm.

### 3.2. Teacher Solution Primary Branch

Baseline nêu nguyên tắc:

```text
Teacher-provided solution > Teacher-approved solution > Verified AI solution > AI alternatives
```

Implementation plan biến nguyên tắc này thành nhánh bắt buộc trong Pipeline B:

```text
Published question
  -> TeacherSolution exists?
    -> yes: lock teacher answer/rubric as Primary Reference
    -> no: RAG + LLM generate reference
```

Mục đích:

- Tránh AI tự sinh barem khác với giáo viên.
- Tăng trust và auditability.
- Giảm rủi ro chấm sai do AI hallucination.
- Cho phép AI chỉ sinh phương pháp phụ thay vì thay thế đáp án chính.

### 3.3. External Source Governance & Dynamic Score Scaling

Nguồn ngoài như VietJack có giá trị kỹ thuật vì thường đã có cấu trúc môn/lớp/chương/bài/dạng/phương pháp/ví dụ. Nhưng production không được coi public web là ground truth mặc định và không gán điểm chết (fixed points).

Luồng quản trị & chắt lọc (Distillation Flow):

```text
External source: VietJack / web
  -> Ingest & Preserve: raw_problem + official_solution
  -> source_type = PUBLIC_WEB
  -> source_quality_rank = 4
  -> review_status = UNREVIEWED
  -> AI Distillation: Extract Rubric Checkpoints with relative weight_ratio (sum = 1.0)
  -> Dynamic Scaling: Step_Score = Question_Max_Score * weight_ratio
  -> Quality gate + teacher/expert verification
  -> promote to INTERNAL_VERIFIED or TEACHER_APPROVED
  -> production RAG
```

Mục đích:

- Tách giá trị kỹ thuật khỏi rủi ro bản quyền, bảo toàn dữ liệu gốc `raw_problem` + `official_solution` để đối chiếu chéo.
- Hỗ trợ **Trọng số động (Dynamic Weighting)**: Linh hoạt áp dụng cùng 1 bộ khung Rubric cho bất kỳ câu hỏi nào với thang điểm tùy biến (0.5đ, 1.0đ, 2.0đ).
- Cho phép dùng nguồn ngoài để prototype/bootstrap 0đ chi phí.
- Không để nguồn chưa kiểm định ảnh hưởng trực tiếp đến điểm học sinh.
- Truy vết được ReferenceKnowledge nào phụ thuộc vào source nào.

### 3.4. Carry-Over Error Modeling

Baseline nói cần phát hiện lỗi đúng/sai từng bước. Implementation plan thêm phân biệt:

```text
first_meaningful_error
  -> bước đầu tiên sai bản chất, thường bị trừ điểm chính

consequential_error
  -> bước sau sai do dùng kết quả sai trước đó nhưng reasoning/formula vẫn hợp lệ
```

Mục đích:

- Tránh trừ điểm lặp lại cho cùng một lỗi dây chuyền.
- Phù hợp cách giáo viên chấm STEM.
- Giúp feedback chính xác hơn: "sai bắt đầu từ bước 2" thay vì đánh dấu sai toàn bộ.

### 3.5. Cost Guardrails

Các cap mặc định:

```env
ESSAY_MAX_LLM_CALLS_PER_SUBMISSION=2
ESSAY_MAX_TOKENS_PIPELINE_B=3000
ESSAY_MAX_TOKENS_PIPELINE_C=1500
ESSAY_LLM_CIRCUIT_BREAKER_ENABLED=true
ESSAY_LLM_RATE_LIMIT_FALLBACK_REVIEW=true
```

Mục đích:

- Ngăn LLM cost tăng tuyến tính không kiểm soát.
- Tránh provider rate limit làm kẹt worker.
- Khi vượt budget, hệ thống fallback sang teacher review thay vì chấm bừa.
- Cho phép đặt budget theo exam/tenant trong tương lai.

### 3.6. Dual-Index Re-Embedding

Khi đổi embedding model hoặc version:

```text
embed-v1 remains active
embed-v2 is built in parallel
run retrieval benchmark
promote embed-v2 only if thresholds pass
keep rollback path
```

Mục đích:

- Không silently overwrite vector data.
- Không mix vector khác dimension/version trong cùng index.
- Có thể đánh giá chất lượng trước khi switch production.

### 3.7. Audit Replay + PII Masking

Audit trace phải đủ để giải thích:

```text
Vì sao bài này được AI đề xuất điểm X?
```

Nhưng không được lưu PII không cần thiết. Cần mask/tách:

```text
student_id
student_name
class_name
```

Audit nên lưu:

```text
replay_id
submission_id
question_id
reference_version
retrieved_chunk_ids
chunk_versions
selected_context_snapshot_hash
verifier_results
llm_adjudicator_reason
prompt_version
model_name
tier_resolved
token_cost
latency_ms
```

Mục đích:

- Debug được lỗi chấm điểm.
- Giải trình được với giáo viên.
- Bảo vệ dữ liệu học sinh.
- Có cơ sở tạo disagreement dataset.

---

## 4. Scope MVP Và Hướng Scale

### 4.1. Scope MVP Trung Thực

Phase đầu không claim toàn STEM. MVP nên tập trung:

```text
Math Algebra-heavy
  -> phương trình
  -> hệ phương trình
  -> bất phương trình cơ bản
  -> rút gọn biểu thức
  -> đạo hàm/tích phân cơ bản nếu có test đủ
```

Các môn khác chỉ chuẩn bị interface:

```text
Physics
  -> UnitVerifier
  -> NumericalVerifier
  -> FormulaLawVerifier

Chemistry
  -> ChemicalEquationVerifier
  -> StoichiometryVerifier
  -> MoleRatioVerifier
```

Mục đích:

- Không overclaim.
- Build một vertical slice đủ sâu trước.
- Đo chất lượng thật trên Golden Dataset V1.
- Mở rộng theo plugin thay vì sửa core grader.

### 4.2. Các Loại Scale

| Loại scale | Cần tối ưu | Cơ chế trong plan |
|---|---|---|
| Runtime scale | latency, throughput, queue, retry | Pipeline B offline, Pipeline C tiered, queue isolation |
| Cost scale | token, LLM calls, provider quota | cost guardrails, circuit breaker, context budget |
| Quality scale | retrieval, reference, grading accuracy | KB governance, eval thresholds, teacher feedback |
| Data scale | nhiều source/chunk/version | KnowledgeDocument, KnowledgeChunk, dual hash, dual index |
| Subject scale | Toán -> Lý/Hóa | VerifierPlugin + VerifierRouter |
| Governance scale | audit, PII, teacher review | audit replay, PII masking, retention policy |

---

## 5. Kiến Trúc Tổng Thể

```mermaid
flowchart TD
    subgraph Ingest[1. Knowledge Ingest & Governance - Offline]
        DocIn[Textbooks / Teacher Solutions / External Sources] --> DocMeta[KnowledgeDocument: license, source_rank, parser_version]
        DocMeta --> SemChunk[Semantic Chunking: METHOD, WORKED_EXAMPLE, COMMON_ERROR]
        SemChunk --> DualHash[content_hash, normalized_problem_hash, normalized_solution_hash, parent_problem_id]
        DualHash --> QGate[Quality Gate Rule Engine]
        QGate --> Embed[Voyage-4 Embedding by version]
        Embed --> PgVector[(PostgreSQL: B-Tree + GIN + HNSW)]
    end

    subgraph PipelineB[2. Pipeline B - ReferenceKnowledge Builder Offline]
        Q[Published Essay Question] --> Idem[Idempotency Key]
        Idem --> Exists{Reference exists?}
        Exists -- yes --> ReturnRef[Return immutable ReferenceKnowledge]
        Exists -- no --> TeacherSol{TeacherSolution exists?}
        TeacherSol -- yes --> Primary[Lock teacher solution as Primary Reference]
        TeacherSol -- no --> QueryClass[Query Classifier]
        QueryClass --> SoftFilter[Soft Metadata Fallback]
        SoftFilter --> Retrieval[Hybrid RRF + Diversity Retriever]
        Retrieval --> Context[Context Budget Builder]
        Context --> Primary
        Primary --> Resolver[LLM Reference Resolver]
        Resolver --> Verify[Verifier Plugin Check]
        Verify --> StoreRef[(Store ReferenceKnowledge vN)]
    end

    subgraph PipelineC[3. Pipeline C - Student Grading Online]
        Sub[Student Submission] --> Extract[StudentWorkExtractor: text, LaTeX, bbox, confidence]
        Extract --> Match[SolutionPathMatcher]
        StoreRef --> Match
        Match --> Align[StepAligner]
        Align --> Router[VerifierRouter]
        Router --> Tier1{Tier 1 fully resolved?}
        Tier1 -- yes --> Score[DeterministicRubricScorer]
        Tier1 -- no --> Budget{Under LLM budget?}
        Budget -- yes --> LLM[LLMAdjudicator]
        Budget -- no --> ReviewFallback[Flag teacher review: LLM_BUDGET_EXCEEDED]
        LLM --> Score
        ReviewFallback --> Score
        Score --> Risk[Risk & Governance Evaluator]
        Risk --> Audit[PII-masked Audit Trace]
    end

    subgraph Governance[4. Teacher Review & Feedback]
        Audit --> UI[Teacher Review UI]
        UI --> Feedback[Teacher Feedback Store]
        Feedback --> Eval[Offline Eval Benchmark]
        Feedback --> Analytics[Override Analytics]
    end
```

---

## 6. Proposed Repository Structure

```text
config/
  retrieval.yaml

app/
  core/
    config.py

  schemas/
    essay_grading.py

  retrieval/
    knowledge_ingest_service.py
    quality_gate.py
    query_classifier.py
    hybrid_diversity_retriever.py
    context_budget_builder.py
    embedding_repository.py

  services/
    essay_grading_stages.py
    essay_grading/
      llm_reference_resolver.py
      step_aligner.py
      llm_adjudicator.py
      deterministic_rubric_scorer.py
      verifiers/
        registry.py
        algebra_verifier.py
        unit_verifier.py
        chemical_equation_verifier.py

  pipelines/
    essay_reference_pipeline.py
    essay_grading_pipeline.py

  workers/
    essay_reference_handler.py
    essay_grading_handler.py

tests/
  unit/
    retrieval/
      test_knowledge_ingest.py
      test_quality_gate.py
      test_hybrid_diversity_retriever.py
      test_context_budget_builder.py
    services/
      essay_grading/
        test_reference_resolver.py
        test_step_aligner.py
        test_algebra_verifier.py
        test_deterministic_rubric_scorer.py
    pipelines/
      test_essay_reference_pipeline.py
      test_essay_grading_pipeline.py

  eval/
    data/
      golden_dataset_v1.jsonl
    test_retrieval_benchmark.py
    test_grading_accuracy_benchmark.py
```

---

## 7. Config Design

### 7.1. `.env`

```env
POSTGRES_DSN=postgresql+asyncpg://user:pass@localhost:5432/tuteclass_ai
VOYAGE_API_KEY=...
EMBEDDING_MODEL=voyage-4
EMBEDDING_VERSION=embed-v1
EMBEDDING_DIMENSION=1024

ESSAY_MAX_LLM_CALLS_PER_SUBMISSION=2
ESSAY_MAX_TOKENS_PIPELINE_B=3000
ESSAY_MAX_TOKENS_PIPELINE_C=1500
ESSAY_LLM_CIRCUIT_BREAKER_ENABLED=true
ESSAY_LLM_RATE_LIMIT_FALLBACK_REVIEW=true

ESSAY_EVAL_RETRIEVAL_RECALL_AT_5_MIN=0.85
ESSAY_EVAL_METHOD_COVERAGE_MIN=0.80
ESSAY_EVAL_SCORE_MAE_MAX=0.25
ESSAY_EVAL_SEVERE_OVERGRADING_MAX=0.03
ESSAY_EVAL_SEVERE_UNDERGRADING_MAX=0.03

ESSAY_AUDIT_RETENTION_DAYS=90
```

### 7.2. `config/retrieval.yaml`

```yaml
hybrid_scoring:
  metadata_weight: 0.25
  lexical_weight: 0.25
  vector_weight: 0.35
  source_quality_weight: 0.10
  method_diversity_weight: 0.10
  duplicate_penalty_weight: 0.20

context_budget:
  max_tokens: 2500
  method_ratio: 0.40
  worked_example_ratio: 0.40
  common_error_ratio: 0.20

metadata_filter:
  soft_fallback_confidence_threshold: 0.80
  fallback_order:
    - problem_type
    - topic
    - chapter
    - subject
```

### 7.3. Config Rules

- Logic code không được hard-code số `2`, `3000`, `1500`, `0.85`, `0.03`.
- `.env` dùng cho secret, runtime caps, model/db, release threshold.
- YAML dùng cho thuật toán cần tune bằng benchmark.
- Config phải được log ở startup với secret masked.
- Benchmark report phải ghi config version hoặc config hash.

---

## 8. Core Schemas

### 8.1. KnowledgeDocument

Đại diện cho tài liệu gốc trước khi chunk.

```text
KnowledgeDocument
  id
  title
  source_type
  source_name
  source_url
  source_quality_rank
  license
  allowed_usage
  parser_version
  normalizer_version
  verified_by_teacher
  review_status
  created_at
```

`allowed_usage` nên có enum:

```text
UNKNOWN
RESEARCH_ONLY
INTERNAL_EVAL_ONLY
PRODUCTION_ALLOWED
REJECTED
```

### 8.2. KnowledgeChunk

Object thực sự được index/retrieve.

```text
KnowledgeChunk
  id
  document_id
  parent_problem_id
  subject
  grade
  curriculum
  chapter
  lesson
  topic
  problem_type
  method_name
  chunk_type
  content
  embedding_text
  content_hash
  normalized_problem_hash
  normalized_solution_hash
  embedding_model
  embedding_version
  quality_score
  review_status
```

Chunk types:

```text
METHOD
WORKED_EXAMPLE
CONCEPT
COMMON_ERROR
RUBRIC_TEMPLATE
EXCEPTION_CASE
```

### 8.3. ReferenceKnowledge

```text
ReferenceKnowledge
  id
  idempotency_key
  question_id
  question_content_hash
  syllabus_version
  rubric_policy_version
  version
  status
  teacher_solution_id
  retrieved_chunk_ids
  solution_methods
  rubrics
  expected_final_answers
  common_errors
  prompt_version
  model_name
  created_at
```

### 8.4. StepEvaluation

```text
StepEvaluation
  step_index
  matched_key_step_id
  status
  is_first_meaningful_error
  deduction
  feedback
  verifier_type
  evidence
  confidence
```

Statuses:

```text
CORRECT
CALCULATION_ERROR
LOGIC_ERROR
CONSEQUENTIAL_ERROR
SKIPPED
AMBIGUOUS
OCR_UNCERTAIN
```

---

## 9. Phase Plan

### Phase 0 - Architecture Alignment & Contracts

Mục tiêu:

- Chốt source of truth.
- Chốt schema.
- Chốt config strategy.
- Chốt MVP scope: Math Algebra-heavy.

Deliverables:

```text
docs/AI_ESSAY_GRADING_MASTER_IMPLEMENTATION_PLAN.md
config/retrieval.yaml
app/schemas/essay_grading.py
app/services/essay_grading_stages.py
```

Done khi:

- Schema có versioning/provenance.
- Stage protocol không import SDK provider.
- Cost/eval thresholds nằm trong config.
- Có enum cho source governance.

Test:

```powershell
ruff check app/schemas/essay_grading.py app/services/essay_grading_stages.py
pytest tests/unit/test_config.py -v
```

Lỗi phát hiện được:

| Lỗi | Biết sai ở đâu | Cách kiểm soát |
|---|---|---|
| Hard-code threshold trong service | Unit test grep/static check hoặc review | Dùng settings object |
| Schema thiếu provenance | Contract test fail | Bắt buộc field trong Pydantic model |
| Public web được đánh production allowed mặc định | Source governance test fail | Default `allowed_usage=UNKNOWN` |

### Phase 1 - Knowledge Ingest & Governance

Mục tiêu:

- Build ingest pipeline độc lập.
- Không embedding dữ liệu kém chất lượng.
- Hỗ trợ external source nhưng không dùng làm ground truth trực tiếp.

Flow:

```text
Raw document
  -> parser
  -> normalizer
  -> semantic chunker
  -> dual hash
  -> quality/license gate
  -> embedding
  -> PostgreSQL/pgvector
```

Deliverables:

```text
app/retrieval/knowledge_ingest_service.py
app/retrieval/quality_gate.py
app/retrieval/embedding_repository.py
tests/unit/retrieval/test_knowledge_ingest.py
tests/unit/retrieval/test_quality_gate.py
```

Quality gate rules:

```text
METHOD chunk:
  method_name exists
  applicable_conditions exists
  steps not empty
  LaTeX parse succeeds
  source license checked

WORKED_EXAMPLE chunk:
  problem_statement exists
  solution_steps not empty
  final_answer exists
  parent_problem_id exists
  problem_type exists

COMMON_ERROR chunk:
  error_code exists
  bad_step_example exists
  deduction_rule exists
```

Test:

```powershell
pytest tests/unit/retrieval/test_knowledge_ingest.py -v
pytest tests/unit/retrieval/test_quality_gate.py -v
```

Lỗi phát hiện được:

| Lỗi | Biết sai ở đâu | Cách kiểm soát |
|---|---|---|
| Chunk bị cắt giữa lời giải | `quality_gate` fail `solution_steps` incomplete | Flag review, không index |
| LaTeX hỏng | `quality_gate` fail `latex_parse` | Không embedding |
| Duplicate bài cùng format khác | `normalized_problem_hash` trùng | Dedupe hoặc merge method |
| Duplicate cùng lời giải | `normalized_solution_hash` trùng | Duplicate penalty |
| VietJack/public web lọt vào prod | `allowed_usage != PRODUCTION_ALLOWED` | Không promote |

### Phase 2 - PostgreSQL pgvector & Hybrid Diversity RAG

Mục tiêu:

- Retrieval đúng dạng bài, đúng phương pháp, có diversity.
- Debug được vì sao chunk được chọn.

Core stages:

```text
QueryClassifier
  -> MetadataFilter
  -> Lexical Search
  -> Vector Search
  -> RRF Merge
  -> Source Quality Bonus
  -> Duplicate Penalty
  -> Method Diversity Selection
  -> ContextBudgetBuilder
```

Scoring:

```text
final_score =
  metadata_weight * metadata_score
  + lexical_weight * lexical_score
  + vector_weight * vector_score
  + source_quality_weight * source_quality_score
  + method_diversity_weight * diversity_score
  - duplicate_penalty_weight * duplicate_score
```

Deliverables:

```text
app/retrieval/query_classifier.py
app/retrieval/hybrid_diversity_retriever.py
app/retrieval/context_budget_builder.py
config/retrieval.yaml
tests/unit/retrieval/test_hybrid_diversity_retriever.py
tests/unit/retrieval/test_context_budget_builder.py
tests/eval/test_retrieval_benchmark.py
```

Test:

```powershell
pytest tests/unit/retrieval/test_hybrid_diversity_retriever.py -v
pytest tests/unit/retrieval/test_context_budget_builder.py -v
pytest tests/eval/test_retrieval_benchmark.py -v
```

Acceptance thresholds:

```text
Retrieval Recall@5 >= 0.85
Method Coverage >= 0.80
```

Lỗi phát hiện được:

| Lỗi | Biết sai ở đâu | Cách kiểm soát |
|---|---|---|
| Retrieve sai chương | metadata score thấp hoặc classifier sai | Soft fallback + classifier eval |
| Top 5 toàn cùng method | diversity score thấp | Method diversity selector |
| Vector đúng nhưng source kém | source_quality_score thấp | Rank bonus/penalty |
| Query classifier không chắc | confidence < threshold | Nới filter lên topic/chapter/subject |
| Prompt quá dài | context budget test fail | Token allocator trim theo priority |

Log bắt buộc cho mỗi retrieval:

```json
{
  "query_id": "...",
  "filters": {},
  "classifier_confidence": 0.91,
  "retrieved_chunk_ids": [],
  "score_breakdown": [],
  "selected_context_tokens": 2380,
  "retrieval_version": "rag-v1"
}
```

### Phase 3 - Pipeline B: ReferenceKnowledge Builder

Mục tiêu:

- Sinh ReferenceKnowledge một lần khi đề được publish.
- Ưu tiên TeacherSolution.
- Lưu immutable reference có version.

Flow:

```text
Published question
  -> idempotency key
  -> existing reference check
  -> teacher solution check
  -> RAG if no teacher solution
  -> LLM structured output
  -> verifier check
  -> store ReferenceKnowledge vN
```

Idempotency key:

```text
sha256(
  question_id
  + question_content_hash
  + syllabus_version
  + rubric_policy_version
)
```

Deliverables:

```text
app/services/essay_grading/llm_reference_resolver.py
app/pipelines/essay_reference_pipeline.py
tests/unit/services/essay_grading/test_reference_resolver.py
tests/unit/pipelines/test_essay_reference_pipeline.py
```

Test:

```powershell
pytest tests/unit/services/essay_grading/test_reference_resolver.py -v
pytest tests/unit/pipelines/test_essay_reference_pipeline.py -v
```

Lỗi phát hiện được:

| Lỗi | Biết sai ở đâu | Cách kiểm soát |
|---|---|---|
| RabbitMQ retry tạo duplicate reference | idempotency test fail | Unique key + immutable store |
| AI override barem giáo viên | teacher branch test fail | Lock Primary Reference |
| Reference thiếu method coverage | eval fail `Method Coverage` | Diversity RAG + resolver validation |
| LLM trả JSON sai schema | structured output validation fail | Retry bounded, then failed state |
| Solver ra đáp án sai | verifier check fail | Teacher review hoặc failed reference |

State machine:

```text
PENDING
CLASSIFYING
RETRIEVING
GENERATING
VERIFYING
COMPLETED
FAILED
SUPERSEDED
```

### Phase 4 - Pipeline C Foundation: Student Work Extraction

Mục tiêu:

- Bóc tách bài làm thành step có text, LaTeX, bbox, confidence.
- Không chấm tự động khi OCR confidence thấp.

Deliverables:

```text
app/services/essay_grading/student_work_extractor.py
tests/unit/services/essay_grading/test_student_work_extractor.py
```

Output:

```text
ExtractedStudentStep
  step_index
  raw_text
  latex_content
  confidence
  bbox
  page_number
```

Test:

```powershell
pytest tests/unit/services/essay_grading/test_student_work_extractor.py -v
```

Lỗi phát hiện được:

| Lỗi | Biết sai ở đâu | Cách kiểm soát |
|---|---|---|
| OCR confidence thấp | extractor output | Set `HIGH_RISK_MANDATORY_REVIEW` |
| Mất bbox | extractor contract test fail | Không cho pass extraction |
| LaTeX parse fail | normalization test fail | Route LLM/teacher review |
| Step order sai | step ordering test fail | Layout ordering rules |

### Phase 5 - Step Alignment & Algebra Verifier

Mục tiêu:

- Match bài học sinh với method chuẩn.
- Align từng bước với KeyStep.
- Dùng SymPy kiểm tra biến đổi đại số trước khi gọi LLM.

Deliverables:

```text
app/services/essay_grading/step_aligner.py
app/services/essay_grading/verifiers/registry.py
app/services/essay_grading/verifiers/algebra_verifier.py
tests/unit/services/essay_grading/test_step_aligner.py
tests/unit/services/essay_grading/test_algebra_verifier.py
```

Test:

```powershell
pytest tests/unit/services/essay_grading/test_step_aligner.py -v
pytest tests/unit/services/essay_grading/test_algebra_verifier.py -v
```

Metrics:

```text
step_alignment_accuracy
key_step_coverage
false_match_rate
tier1_resolution_rate
```

Lỗi phát hiện được:

| Lỗi | Biết sai ở đâu | Cách kiểm soát |
|---|---|---|
| Học sinh dùng method khác reference | `SolutionPathMatcher` confidence thấp | LLM adjudicator hoặc teacher review |
| Align nhầm bước | `false_match_rate` cao | Tuning aligner + eval set |
| SymPy không parse được biểu thức | verifier result `UNSUPPORTED` | Tier 2 LLM |
| Sai tính toán | verifier result `CALCULATION_ERROR` | Deduct theo rubric |
| Sai logic | aligner/verifier mismatch | LLM adjudicator |

### Phase 6 - Tiered Grading & Carry-Over Error Engine

Mục tiêu:

- Chấm theo tầng.
- Không gọi LLM khi deterministic verifier đã đủ.
- Phân biệt first meaningful error và consequential error.

Flow:

```text
Aligned steps
  -> VerifierRouter
  -> Tier 1 deterministic verification
  -> if unresolved and under budget: Tier 2 LLM adjudicator
  -> deterministic rubric scorer
  -> review status
```

Deliverables:

```text
app/services/essay_grading/llm_adjudicator.py
app/services/essay_grading/deterministic_rubric_scorer.py
app/pipelines/essay_grading_pipeline.py
tests/unit/services/essay_grading/test_deterministic_rubric_scorer.py
tests/unit/pipelines/test_essay_grading_pipeline.py
```

Test:

```powershell
pytest tests/unit/services/essay_grading/test_deterministic_rubric_scorer.py -v
pytest tests/unit/pipelines/test_essay_grading_pipeline.py -v
pytest tests/eval/test_grading_accuracy_benchmark.py -v
```

Acceptance thresholds for Golden Dataset V1:

```text
Score MAE <= 0.25
Severe Overgrading Rate <= 0.03
Severe Undergrading Rate <= 0.03
```

Lỗi phát hiện được:

| Lỗi | Biết sai ở đâu | Cách kiểm soát |
|---|---|---|
| Trừ điểm lặp lại lỗi dây chuyền | `consequential_error` tests fail | Carry-over engine |
| LLM calls vượt cap | cost guardrail test fail | Fallback teacher review |
| AI chấm lố nặng | severe overgrade eval fail | Tighten verifier/rubric/review policy |
| AI trừ oan method lạ đúng | severe undergrade eval fail | Route unknown valid method to LLM/teacher |
| Confidence cao nhưng giáo viên sửa nhiều | override analytics | Lower quick approval threshold |

Review statuses:

```text
LOW_RISK_READY_FOR_QUICK_APPROVAL
MEDIUM_RISK_REVIEW_RECOMMENDED
HIGH_RISK_MANDATORY_REVIEW
```

### Phase 7 - Messaging, Workers, DLQ & Observability

Mục tiêu:

- Tách worker theo workload.
- Retry có giới hạn.
- Quan sát được latency/cost/failure theo stage.

Queues:

```text
ai.essay-reference.v1
  -> Pipeline B
  -> concurrency thấp
  -> timeout dài

ai.essay-grading.v1
  -> Pipeline C
  -> concurrency cao hơn
  -> timeout ngắn hơn

ai.essay.dead-letter.v1
  -> failed after bounded retry
```

Deliverables:

```text
app/workers/essay_reference_handler.py
app/workers/essay_grading_handler.py
tests/unit/workers/test_essay_reference_handler.py
tests/unit/workers/test_essay_grading_handler.py
```

Test:

```powershell
pytest tests/unit/workers/test_essay_reference_handler.py -v
pytest tests/unit/workers/test_essay_grading_handler.py -v
```

Lỗi phát hiện được:

| Lỗi | Biết sai ở đâu | Cách kiểm soát |
|---|---|---|
| Message retry duplicate | idempotency check | Unique idempotency key |
| Provider timeout | typed `RetryableJobError` | Retry bounded |
| Bad input/schema | typed `PermanentJobError` | DLQ without retry storm |
| Worker kẹt một stage | state machine + latency metric | Timeout + fail state |
| Rate limit | circuit breaker metric | Fallback review |

Metrics:

```text
stage_latency_ms
job_failure_rate
retry_count
dlq_count
llm_call_count
token_usage
estimated_cost_usd
tier1_resolution_rate
tier2_fallback_rate
teacher_override_rate
```

### Phase 8 - Teacher Feedback Loop & Continuous Evaluation

Mục tiêu:

- Biến chỉnh sửa của giáo viên thành dữ liệu cải thiện hệ thống.
- Không fine-tune sớm khi chưa có benchmark ổn.

Feedback record:

```text
submission_id
question_id
reference_version
ai_suggested_score
teacher_final_score
teacher_correction_reason
changed_steps
changed_error_labels
subject
grade
topic
problem_type
detected_method
ocr_confidence
```

Analytics:

```text
Teacher Override Rate by subject/topic/problem_type
AI higher than teacher
AI lower than teacher
Severe overgrading hot spots
Severe undergrading hot spots
Common OCR failure patterns
Common verifier unsupported cases
```

Test:

```powershell
pytest tests/eval/test_retrieval_benchmark.py -v
pytest tests/eval/test_grading_accuracy_benchmark.py -v
```

Lỗi phát hiện được:

| Lỗi | Biết sai ở đâu | Cách kiểm soát |
|---|---|---|
| Một topic bị override cao | override heatmap | Bổ sung KB/eval/prompt cho topic |
| Một method thường bị trừ oan | undergrade analytics | Improve method matcher/aligner |
| OCR gây sai nhiều | OCR confidence correlation | Improve extraction or force review |
| Retrieval miss method | method coverage metric | Add chunks/diversity tuning |

---

## 10. Testing Strategy

### 10.1. Unit Tests

Unit test không gọi provider thật.

```text
Config loading
Quality gate rules
Hash normalization
Hybrid scoring formula
Context budget trimming
Reference resolver schema validation
Step aligner
Algebra verifier
Rubric scorer
Cost guardrails
State machine transitions
```

### 10.2. Integration Tests

Integration test dùng local/fake dependencies.

```text
Pipeline B with fake retriever + fake LLM
Pipeline C with fake extractor + fake verifier + fake LLM
Worker handler with fake RabbitMQ event publisher
PostgreSQL retrieval repository if test DB exists
```

### 10.3. Evaluation Tests

Eval test dùng Golden Dataset V1.

```text
Retrieval Recall@5
Method Coverage
Score MAE
Agreement within +/- 0.25
Severe Overgrading Rate
Severe Undergrading Rate
```

Eval test phải xuất report:

```text
config_hash
dataset_version
retrieval_version
embedding_version
prompt_version
model_name
metrics
failed_cases
```

### 10.4. Golden Dataset V1

Scope:

```text
Clean Algebra & Reviewed OCR
```

Dataset nên chứa:

```text
correct solution
valid alternative method
minor calculation error
wrong formula
wrong final answer
missing conclusion
unusual but valid method
OCR noise reviewed
partially correct solution
carry-over error
```

Không dùng Golden Dataset V1 để claim chất lượng cho raw handwriting OCR hoặc toàn bộ STEM.

---

## 11. Error Localization Matrix

| Symptom | Likely failing stage | Evidence to inspect | Control action |
|---|---|---|---|
| Reference sinh sai phương pháp | RAG retrieval / LLM resolver | retrieved chunks, method coverage, prompt output | Tune diversity, add KB, verifier gate |
| Reference sai đáp án | Teacher branch missing / verifier weak | teacher_solution_id, verifier trace | Lock teacher solution, strengthen verifier |
| Retrieve sai chương | Query classifier / metadata filter | classifier confidence, filters | Soft fallback, retrain/tune classifier |
| Retrieve đúng dạng nhưng thiếu method | Diversity selector | selected methods, duplicate penalty | Increase method diversity weight |
| LLM prompt quá dài | Context builder | selected_context_tokens | Trim by budget policy |
| Chấm lố bài sai bản chất | Step aligner / verifier / scorer | step eval, first error, rubric deductions | Lower confidence, force review |
| Trừ oan bài đúng method lạ | Method matcher / LLM fallback | detected_method confidence | Route unknown valid method to adjudicator |
| Trừ điểm lặp lại | Carry-over engine | first_meaningful_error flags | Mark consequential errors |
| Giáo viên override nhiều ở một topic | KB/prompt/verifier gap | override analytics heatmap | Add KB, add test cases, tune prompt |
| Cost tăng bất thường | Tier 2 fallback too high | tier2_fallback_rate, token usage | Improve Tier 1, tighten fallback criteria |
| Worker retry storm | Retry policy / provider outage | retry_count, DLQ, provider errors | Circuit breaker, bounded retry |
| Không replay được case | Audit trace incomplete | replay_id, context hash, chunk versions | Store snapshot/hash and versions |

---

## 12. Observability & Audit Requirements

Every job must log:

```text
correlation_id
job_id
question_id
submission_id if applicable
pipeline_name
stage_name
state
latency_ms
retry_count
token_usage
estimated_cost_usd
model_name
prompt_version
embedding_version
retrieval_version
```

Retrieval logs must include:

```text
query classification result
classifier confidence
metadata filters
retrieved chunk ids
score breakdown
selected context ids
selected context token count
```

Grading logs must include:

```text
detected_method
step_alignment_result
verifier_results
tier_resolved
review_status
teacher_review_reason
```

PII rules:

- Logs and audit traces must not store raw student identity unless required by backend policy.
- Use masked IDs in AI Services.
- Retention defaults to `ESSAY_AUDIT_RETENTION_DAYS=90`, configurable by exam term.

---

## 13. Database & Indexing Guidance

Recommended PostgreSQL tables:

```text
knowledge_documents
knowledge_chunks
reference_knowledge
grading_results
grading_audit_traces
teacher_feedback
```

Recommended indexes:

```sql
CREATE INDEX idx_chunks_meta
ON knowledge_chunks(subject, grade, curriculum, topic, problem_type);

CREATE INDEX idx_chunks_parent_problem
ON knowledge_chunks(parent_problem_id);

CREATE INDEX idx_chunks_problem_hash
ON knowledge_chunks(normalized_problem_hash);

CREATE INDEX idx_chunks_solution_hash
ON knowledge_chunks(normalized_solution_hash);

CREATE INDEX idx_chunks_tsv
ON knowledge_chunks USING GIN(ts_content);

CREATE INDEX idx_chunks_embedding_hnsw
ON knowledge_chunks USING hnsw (embedding vector_cosine_ops);
```

Rules:

- Do not mix different vector dimensions in the same embedding column/index.
- Store `embedding_model` and `embedding_version`.
- Prefer immutable reference versions.
- Do not silently overwrite ReferenceKnowledge used by grading results.

---

## 14. Definition Of Done

### RAG V1 Done

```text
Query classifier returns subject/topic/problem_type with confidence.
Metadata filter supports soft fallback.
Hybrid retrieval uses lexical + vector + metadata.
Reranker selects diverse methods.
Context builder respects token budget.
Recall@5 >= configured threshold.
Method Coverage >= configured threshold.
Retrieval trace is logged.
```

### Pipeline B Done

```text
TeacherSolution branch is tested.
Idempotency prevents duplicate ReferenceKnowledge.
ReferenceKnowledge stores version/provenance.
LLM output validates against schema.
Verifier catches obvious wrong final answers.
Common errors are generated or attached.
Pipeline state transitions are logged.
```

### Pipeline C Done

```text
Student steps include text/LaTeX/bbox/confidence.
StepAligner maps steps to KeySteps.
AlgebraVerifier handles MVP math cases.
Carry-over errors are modeled.
LLM adjudicator respects cost caps.
Scorer returns evidence and review_status.
Score MAE and severe over/under rates pass thresholds.
AI only returns suggested_score, never final_score.
```

### Production Readiness Done

```text
All runtime knobs are config-driven.
Queue isolation and DLQ exist.
Circuit breaker is implemented.
Audit trace is replayable and PII-masked.
Teacher feedback is stored.
Override analytics exist.
Eval report is generated with dataset/config/model versions.
```

---

## 15. Main Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| KB low quality | RAG and reference degrade | Quality gate, teacher verification, source rank |
| External source license unclear | Legal/product risk | allowed_usage, license gate, no direct prod use |
| LLM hallucinated rubric | Wrong grading | Teacher solution priority, schema validation, verifier |
| OCR error | Wrong student step | confidence threshold, bbox audit, teacher review |
| Step alignment wrong | Wrong deductions | alignment benchmark, evidence, review flag |
| Cost explosion | Budget overrun | token caps, LLM call caps, circuit breaker |
| Embedding migration regression | Retrieval quality drop | dual index, eval before promote |
| Lack of traceability | Cannot explain score | audit replay, selected context snapshot |
| Overclaiming STEM support | Product trust issue | Algebra-first MVP, plugin roadmap |

---

## 16. Recommended Implementation Order

1. Create config and schema contracts.
2. Implement quality gate and source governance.
3. Build small Golden Dataset V1 for Math Algebra-heavy.
4. Implement ingest pipeline for curated internal/teacher data.
5. Implement hybrid diversity retriever and context budget builder.
6. Implement Pipeline B with teacher solution primary branch.
7. Implement AlgebraVerifier and StepAligner.
8. Implement Pipeline C with tiered grading and cost guardrails.
9. Add workers, DLQ, state machine and observability.
10. Add teacher feedback store and eval benchmark reports.
11. Only then expand to Physics/Chemistry plugins.

---

## 17. Final Engineering Position

The baseline RAG pipeline document defines the correct AI product architecture. This implementation plan adds the production mechanisms needed to make it scalable, debuggable and governable.

The core engineering stance is:

```text
Scale quality first through structured knowledge and evaluation.
Scale runtime second through precompute, tiering, queue isolation and cost caps.
Use LLMs as controlled adjudicators, not as the whole grading system.
Keep teachers as final decision makers.
```

This system should not be considered complete when "the code runs". It is complete only when retrieval, reference generation, grading accuracy, auditability, cost control and teacher governance all pass their defined gates.
