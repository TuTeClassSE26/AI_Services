# Essay Grading & Rubric Contract

### Frontend contract reconciliation (2026-10-06)

Teacher single, submission and assignment batch API calls no longer reopen
`TEACHER_CONFIRMED` answers before requesting AI evaluation. They send the
documented bodyless grading requests; backend protection of the teacher's final
decision remains authoritative, and accepting a new suggestion requires an
explicit teacher decision.

Essay/rubric adapters use the documented public routes without replaying a 404
against undeclared fallback routes. Lost polling jobs reach the existing bounded
durable reconciliation path. The generic Teacher OCR adapter uses the public
content-processing route directly; student OCR retains its separate scoped route.

Rubric create/update conflicts refetch and present the current server steps while
retaining local edits. Loading the server version or keeping the local edit against
the resolved canonical target is explicit and does not save/confirm automatically.
Failed reload leaves local content intact. Confirmation-only retry reconciles
rubric and grading first, blocks on reconciliation failure, and does not replay a
confirmation if the canonical rubric is already official. Without a returned
operation ID, an uncertain regrade remains unknown rather than being requeued.

Local verification: **149 tests passed across 17 files**, with the rubric save
suite rerun after the failed-reload correction; production build, lint and
`git diff --check` passed. Build reports the existing large-chunk warning.
Coverage includes grading decision protection, 404 route behavior,
create-conflict reconciliation, failed reload, nonofficial confirmation retry,
already-committed confirmation, and unavailable reconciliation, alongside existing
reference, batch, feedback and student OCR regressions. Deployed Teacher/Student
JWT, database, SignalR, S3 and provider integration acceptance remains unverified.

### AI truncated grading output handling (2026-10-06)

AI adjudication requests budget at most 8192 completion tokens and asks for concise
feedback and relevant evidence excerpts without changing the grading response schema.
The OpenAI structured-output client retries a length-truncated response exactly once
with the original input plus a concise-output correction instruction. Truncated JSON
is never accepted as a grade. A second truncation raises `JobValidationError`, which
the worker handles through its existing terminal failure callback and dead-letter
handling; submission failures retain `submission.grading.failed.v1`.
Provider timeout/connection failures retain bounded transient retries. These changes
do not repair Backend queue bindings or change command/event routing keys.
Validation: 23 local client, handler and topology tests passed, including recovery
after truncation and terminal failure after the second truncated response. Live
provider grading acceptance remains unverified.

Runaway evidence protection (2026-10-06): adjudication evidence and per-step
feedback are limited to 600 characters, including alternative allocations.
Prompt copies of student work omit empty LaTeX text/formatting commands while
retaining the original answer. `CORRECT` decisions carrying first-error or
consequential-error flags fail schema validation instead of becoming grades.
These restrictions preserve public field names. The focused local suite passed
105 tests, including six new regressions; deployment and live acceptance of
these restrictions remain unverified.

Backend contract for frontend flows around rubric generation, official rubric confirmation, single-answer grading, submission grading, and async batch grading.

AI grading output and receiver/display rules verified against this AI service on 2026-10-04: see [AI service output → backend → frontend](#ai-service-output--backend--frontend-2026-10-04). Backend implementation claims elsewhere in this document retain their dated evidence; this update verifies the AI producer, not a deployed C# receiver.

## AI teacher-reference extraction and rubric inputs (2026-10-04)

Implemented in **AI Services**. Backend upload, authorization, approved-solution
persistence and batch integration are described separately in
[Backend teacher-reference integration](#backend-teacher-reference-integration-2026-10-04).
Source contracts: `app/schemas/teacher_reference.py`,
`app/schemas/essay_grading_http.py`, and `app/schemas/essay_grading.py`.

### Internal extraction API

Backend calls `POST /api/v1/essay-grading/extract-teacher-reference`.
The `/api/v1/essay_grading/` alias is also supported. This synchronous endpoint
is available without the content-processing debug flag and requires no student
submission, `attemptId`, or `studentAnswer`.

This is an internal AI endpoint, not a new public Backend/frontend API. Backend
must authenticate the teacher and authorize the assignment, question, and every
source object before calling it. AI Services has no teacher ownership database
and cannot perform those checks. Follow the existing internal-service network
boundary; frontend must not call this endpoint directly.

```json
{
  "jobId": "c9285c06-c62d-4b01-a7b6-2d98720e8801",
  "assignmentId": "c9285c06-c62d-4b01-a7b6-2d98720e8802",
  "questionId": "c9285c06-c62d-4b01-a7b6-2d98720e8803",
  "referenceVersion": 2,
  "teacherReference": {
    "text": "Teacher notes or existing solution text",
    "attachments": [{
      "attachmentId": "c9285c06-c62d-4b01-a7b6-2d98720e8804",
      "orderIndex": 0,
      "kind": "pdf",
      "source": {"key": "teacher-references/question/revision-2/answer.pdf"},
      "fileName": "answer.pdf",
      "contentType": "application/pdf"
    }]
  }
}
```

- Both camelCase and snake_case are accepted. IDs must be nonzero UUIDs;
  `referenceVersion` must be at least 1. Text or at least one attachment is required.
- Attachment kinds: `image`, `pdf`, `docx`. IDs and `orderIndex` values must be
  unique. Attachments are processed and composed in ascending `orderIndex` order.
- Sources use durable object keys, not signed URLs or file bytes. The service
  reads from its configured S3 bucket; an explicitly different bucket is rejected.
  Backend remains responsible for upload size, file validation, and ownership.
- Images reuse Mathpix image OCR; PDF/DOCX reuse document MMD and figure extraction.
  Document OCR may poll the provider: configure an appropriate internal HTTP timeout.
- Each source revision must use immutable object keys and a fresh `jobId`.
  `etag` is metadata, not a conditional-read guarantee in this pipeline.

Response fields: `schemaVersion`, `jobId`, `assignmentId`, `questionId`,
`referenceVersion`, `status`, `teacherReference`, `rawSolution`, and `processed`.
`teacherReference` contains original text and processed attachments with `mmd`,
`figures`, `status`, and any OCR error details. `processed` points to the durable
`{content_processing_artifact_prefix}/{jobId}/teacher-reference.json` artifact
(default prefix `content`). The artifact has the same fields except `processed`.

| Outcome | HTTP/status | Generation handling |
| :--- | :--- | :--- |
| All attachments have usable MMD, or nonempty text only | 200 / `ready` | `rawSolution` combines text then attachment MMD, separated by blank lines. Still requires teacher review and approval. |
| Any OCR failure, missing source, or empty attachment content | 200 / `reviewRequired` | `rawSolution` is null. Partial text and per-file outcomes remain available for review; do not automatically generate from partial output. |
| Invalid request shape | 422 | Correct input; no extraction. |
| Invalid storage scope | 400 | Correct object references. |
| Transient storage failure | 503 | Retry the unchanged revision. |
| Unexpected processing failure | 500 | Reconcile and retry as appropriate. |

`ready` means extraction completed, **not** that the teacher approved the answer
or that a rubric was saved. Before accepting any result, Backend must compare its
question/version/job against the currently active reference. Replacing or deleting
an attachment must increment the reference version and invalidate the approved
solution/OCR association; a late old response must never reactivate that association.
AI Services only echoes the supplied version and does not maintain the active
question version. This extraction endpoint does not auto-generate a rubric.

### Generation integration (existing contracts preserved)

After teacher approval, Backend stores the approved text separately from the rubric
and sends it as `rawSolution` / `raw_solution` on single generation and **each batch
question**. HTTP batch and RabbitMQ `rubric.generate.batch` already support
`rawSolution`, `existingSolutionKey`, `currentRubric`, and `teacherFeedback` on
individual question items. Sending these fields only on the batch envelope does
not populate question inputs.

`existingSolutionKey` is a legacy **text** fallback: AI uses
`raw_solution or existing_solution_key`. It does not resolve an object key, URL,
attachment ID, or OCR artifact. Use `rawSolution` for approved extracted text;
do not place file links in `finalAnswer` to trigger OCR.

Teacher solution, current rubric, and feedback are included in the generation
prompt and disable direct high-similarity RAG reuse. The prompt prioritizes the
teacher solution over RAG examples while retaining mathematical checks. These
instructions do not guarantee provider adherence; teacher review is still required.

### Backend teacher-reference integration (2026-10-04)

Implemented in backend source: [reference workflow](../src/TuteClass.Application/Services/EssayGrading/EssayGradingService.TeacherReferences.cs),
[public endpoints](../src/TuteClass.API/Controllers/EssayGradingController.cs), and
[AI HTTP client](../src/TuteClass.Infrastructure/ExternalServices/Ai/EssayGradingAiClient.cs).
This source implementation does not establish deployed frontend, AI/provider, S3,
or database integration acceptance.

All routes below require a Teacher JWT and ownership of the persisted assignment
and active essay question. Their base is
`/api/v1/assignments/{assignmentId}/questions/{questionId}/teacher-reference`.
An import job ID is never accepted as an assignment ID. In import review, first
Save draft, then use its returned canonical assignment/question mapping for these
routes. Import batch generation remains scoped by the actual import `jobId`; it
loads approved references from the linked saved assignment by question identity.
An import without a saved draft can still generate a batch without teacher references.

| Method / suffix | Request | Result |
| :--- | :--- | :--- |
| `GET` base | No body | Current `TeacherReferenceState`; absent reference has version 0, empty job UUID, `status: empty`. |
| `POST /attachments` | Multipart `file`, integer `expectedVersion` | Upload and append one source; returns the new reference revision. |
| `PUT` base | `{ "expectedVersion": 1, "text": "Teacher notes", "attachmentIds": ["existing-attachment-uuid"] }` | Replace text and retain/reorder the listed active attachments. Omitted attachment IDs are removed from the active reference. |
| `POST /extract` | `{ "expectedVersion": 2 }` | Synchronous extraction result persisted as `ready` or `reviewRequired`; neither approves the answer. |
| `POST /approve` | `{ "expectedVersion": 2, "jobId": "current-extraction-uuid", "rawSolution": "Reviewed solution" }` | Explicitly approve nonempty reviewed/corrected text from the current extraction. |

`TeacherReferenceState` returns `referenceVersion`, `jobId`, original `text`,
`attachments`, `status`, `approvedSolution`, `extraction`, and `extractionStartedAt`.
Attachments retain server-generated `attachmentId`, `orderIndex`, `kind`,
`source.key`, sanitized `fileName`, and `contentType`. `extraction` is the complete
AI extraction envelope including partial MMD, figures, per-file errors and the
processed artifact pointer. `approvedSolution` is stored separately from both
OCR output and rubric JSON in `AssignmentQuestions.TeacherReferenceJson`.

Uploads accept PNG/JPEG/WEBP/PDF/DOCX up to 5 MB per file. Backend checks extensions
and file signatures (DOCX must contain the expected OOXML document entries),
limits streamed bytes, chooses the content type, and stores immutable keys under
`teacher-references/{assignmentId}/{questionId}/revision-{version}/{attachmentId}.{ext}`.
Clients cannot supply arbitrary object keys or foreign attachment IDs. Configure
Backend `ObjectStorage:BucketName` to the same bucket AI Services reads. The existing
AI HTTP timeout (`AiService:TimeoutSeconds`, default 300 seconds) also applies to extraction.

Each successful source upload/edit/removal/reorder increments `referenceVersion`,
assigns a fresh extraction `jobId`, and clears approved text and the OCR association.
Changing a source does not overwrite the saved rubric or delete retained original
objects/artifacts. A concurrent revision returns 409; reload with GET before retrying.
Writes use a database compare-and-swap against the entire active reference JSON,
so late OCR success/error handling cannot replace a newer source or approval.
Backend validates the returned schema version, question/assignment/job/version,
status and raw-solution nullability before accepting extraction.

Extraction failure preserves the original sources, persists `extractionFailed`,
and leaves approved text null; retry with the current `expectedVersion`. An active
extraction returns 409 on duplicate calls; one left in `extracting` for at least
15 minutes can be retried after a process interruption. Review/correct the current
`ready` or `reviewRequired` output and call approve explicitly. Partial OCR output
is never automatically used for rubric generation.

Single generation and regeneration reload active approved text from the database
and prefer it over client `rawSolution`. An active nonempty unapproved reference
returns 400. With multiple assignment questions, `questionId` is required when
managed references exist. Source changes during the AI call return 409 rather than
returning an obsolete draft. Clearing a managed reference suppresses client
`rawSolution` and `existingSolutionKey`, so deleted OCR text cannot return through
the legacy fallback. Standalone requests without managed reference data
retain the existing `rawSolution` / legacy text fallback behavior.

Both assignment and import batch publishers send `rawSolution`, `existingSolutionKey`,
`currentRubric`, and `teacherFeedback` on each question. Approved text comes from
the persisted reference; current rubric comes from the scoped question. The current
public batch input has no per-question feedback or legacy solution input, so those
two fields are null. Any selected nonempty unapproved reference rejects the batch
before queueing. Backend snapshots include the reference JSON and canonical
assignment association; completion reconciliation checks the current reference
alongside content, score and rubric before applying results.

Deployment requires migration `20261004160159_AddTeacherReferenceToAssignmentQuestion`.
It adds one nullable text column; existing questions continue to use the legacy
generation path until a managed reference is created. No public endpoint sends
file links in `finalAnswer` to request extraction.

Verification for this integration: backend build/test compilation succeeded;
the full test run with `SKIP_POSTGRES_TESTS=1` passed 1,026 tests and skipped 56
PostgreSQL tests. Added coverage checks reference ownership, source validation,
explicit approval of ready/partial output, revision invalidation, late OCR and
single-generation responses, assignment/import batch inputs, stale batch completion,
and actual AI HTTP request/response serialization. Migration SQL was generated
for review; it adds only `TeacherReferenceJson`. Subsequently, on 2026-10-04,
`dotnet ef database update --project src/TuteClass.Infrastructure --startup-project src/TuteClass.API`
successfully applied `20261004103501_AddTeacherReferenceToAssignmentQuestion` to
the configured database: EF executed the column addition and inserted its migration
history record. Limited live evidence is recorded below; it does not establish
full workflow or batch integration acceptance.

### Persistence: attaching files versus regenerating a rubric

| Action | Durable result | Rubric effect |
| :--- | :--- | :--- |
| Select a local file before upload | Browser-local pending file only | None. Selecting a file alone does not prove server persistence. |
| Successful `POST /attachments` | Original bytes in object storage and active attachment/reference revision in `AssignmentQuestions.TeacherReferenceJson` | Existing saved rubric is retained; approved solution and OCR association are invalidated. |
| Successful `PUT` reference | Text and selected attachment order persisted in the question reference JSON | Existing saved rubric is retained; a new reference revision requires extraction/approval. |
| Successful `POST /extract` | AI artifact in object storage; extraction envelope/status persisted in question reference JSON | No rubric generated or saved. |
| Successful `POST /approve` | Reviewed `approvedSolution` persisted in question reference JSON | No rubric generated or saved. |
| Single `generate-rubric`, including regeneration | Generated rubric returned as a draft; this service method does not persist rubric content | Frontend must call the create/update rubric API to save the draft. |
| Successful rubric `POST` / `PUT` | Rubric persisted through the rubric save workflow | Official confirmation remains a separate operation. |

Reload the reference with its question-scoped GET to verify attachment IDs,
revision, extraction and approved solution survived a page reload. Verify rubric
persistence through the rubric read API after save; an AI generation response or
generated `rubricId` alone is not proof that a rubric row was saved. Frontend may
combine preparation, generation and save in a UI action; the actual successful
HTTP calls determine which data was persisted.

### Limited live verification (2026-10-04, 18:44 Asia/Bangkok)

Local container logs show one image-reference upload, extraction and explicit
approval, followed by single rubric generation, all returning HTTP 200. Reference
job `16a187ea-5cef-43f1-a692-8757bf48f171`, version 1, belongs to assignment
`520d126c-1a4b-46bc-9542-d3486939c233`, question
`decc38a2-457e-4b6d-a966-628634c9a086`. The stored
`content/{jobId}/teacher-reference.json` was read back and contained 888 characters
of OCR MMD with `status: ready`. Backend generation logs reported six steps,
10 total points and `IsOfficial=false`; generation took approximately 11.7 seconds.
This observation does not prove a subsequent rubric save or page-reload acceptance.

Observed limitations: OCR confidence was 0.0, but extraction remained `ready`.
The current readiness check requires successful, nonempty attachment MMD; it
does not enforce a confidence threshold or verify sample counts in the solution.
The OCR table contained eight visible values while its prose stated `n=10`;
the original image still needs visual comparison before attributing this to OCR.
Single generation logged `questionId=custom_q`, indicating the outbound AI request
did not carry the canonical question identity under a supported field name.
Backend logs and the returned final answer matched the extracted solution, but
the outbound solution payload/prompt was not recorded; exact transmission of the
approved text was not independently proven for this request. No live PDF/DOCX,
stale-version, or reference-bearing batch run was verified by this observation.

## Frontend teacher-reference integration (2026-10-04)

Preview handling: `teacher-reference-{attachmentId}.{ext}` and pending local markers are attachment identifiers, not public URLs. Without a resolved preview URL, editors and rendered previews show a filename and omit image requests/download links. They must never request these markers relative to the current frontend route. Available preview mappings remain usable; private previews after reload still require an authorized backend download contract.

Updated UI decision: **keep the existing standard-answer editor and Generate/Regenerate buttons**. There is no separate Save draft for OCR button, prerequisite alert, reference editor, or OCR review/approval action. The earlier separate reference UI is superseded by this workflow. Draft saving and reference preparation run inside the existing AI action.

Implemented in [rubricTeacherReference.ts](../src/features/grading/services/rubricTeacherReference.ts), [useRubricEditor.ts](../src/features/grading/hooks/useRubricEditor.ts), [RubricEditor](../src/features/grading/components/rubric/RubricEditor.tsx), [RubricEditorDialogs](../src/features/grading/components/rubric/RubricEditorDialogs.tsx), and [AssignmentEditorScreen](../src/features/assignments/components/teacher/editor/AssignmentEditorScreen.tsx). Public reference transport remains in [teacherReference.api.ts](../src/features/grading/api/teacherReference.api.ts).

### Existing UI actions and input composition

- File attachment controls remain in the standard-answer editor and regeneration feedback editor. Text-only, file-only and text plus files are supported. Image replacement uses the same rubric attachment handler; question/choice editors retain their ordinary media handler.
- Selecting a file keeps its bytes and preview in the browser session. Clicking the existing AI button automatically resolves the persisted question, uploads pending sources, extracts their content and uses the actual combined solution. Pending files must be selected again if the page reloads before this processing; a cached local filename is not a durable upload. Once uploaded/prepared, answer markers use the backend attachment ID. Same-session previews remain available after marker replacement. Restored markers can be used for OCR from saved backend sources; private storage downloads/previews after reload require a separate authorized download contract.
- Authored answer text is sent as reference `text`; answer and feedback file attachments form the ordered source list. Backend extraction combines authored text and recognized file content into `rawSolution`. Feedback text remains `teacherFeedback`, so refinement instructions and the combined solution reach the same generation prompt without sending file links as recognized text.
- Standalone text-only generation without persisted reference context sends the actual text as client `rawSolution`. For managed references, backend reloads approved persisted text and prefers it over client hints. `existingSolutionKey` remains legacy text, not a storage key or URL.

### Automatic HTTP preparation

1. In import review, await saving question/score edits, then call `PUT /api/exam-imports/{jobId}/draft` without a body to obtain the canonical assignment and `sourceQuestionId -> questionId` mapping. This is automatic; no extra teacher click is required. Missing mapping or failed draft saving stops the AI action. Persisted assignment editors use their trusted assignment/question context directly.
2. GET current state from `/api/v1/assignments/{assignmentId}/questions/{questionId}/teacher-reference`. Upload pending sources using multipart `/attachments` with the current `expectedVersion`. Upload accepts nonempty PNG/JPEG/WEBP/PDF/DOCX up to 5 MB; backend signature, ownership and storage checks remain authoritative.
3. PUT the current answer text and retained/reordered `attachmentIds` if they differ. Removing/replacing sources invalidates old approved text and OCR association. Keep source revision/job separate from rubric identity.
4. Reuse unchanged approved content. Otherwise call `/extract` with `expectedVersion` and a 330-second client timeout. A complete `ready` result with real nonempty `rawSolution` is accepted through `/approve` with its current revision/job **inside the teacher's requested generation action**, then used for generation. There is no separate OCR approval UI. This replaces the earlier frontend requirement for manual OCR review; the backend still requires the approval HTTP operation.
5. Call the existing generate-rubric endpoint with canonical assignment/question, the current rubric for regeneration, actual `rawSolution`, and plain refinement text. Rubric content remains a draft for teacher review; automatic acceptance of extraction does not save or confirm an official rubric.

`reviewRequired`, empty/malformed output, provider failures and revision conflicts stop generation and expose the actual error while retaining the input. Partial output is never automatically approved or substituted with fabricated steps. Another explicit AI click starts with GET reconciliation; failed writes are not automatically replayed or routed through student/internal OCR APIs. Late extraction after a scope change cannot approve or generate for the new question. Backend compare-and-swap and generation snapshot guards remain authoritative for other clients.

### Batch and persistence

Batch performs the same automatic preparation for each selected question before queueing. It saves resolved attachment markers before recording the rubric baseline, so marker replacement cannot masquerade as generated completion. Import batch retains the real import `jobId`, null `assignmentId` and import question IDs, including imports linked to a saved draft. Assignment batch retains canonical assignment scope. The public batch body still contains no per-question OCR text; backend reads each approved persisted reference and composes the worker inputs.

Existing rubric provenance is preserved: regeneration updates the known persisted rubric target when saved. Import-local rubric persistence remains in the import editing flow; canonical reference context does not convert a generated/local rubric ID into a saved one. Rubric Save, official confirmation and optional regrading remain separate from OCR preparation.

Legacy file links from the previous generic figure/local-upload path cannot be treated as recognized solution text. If they do not identify an active managed source and the original bytes are unavailable, ask the teacher to attach the original file again instead of attempting an arbitrary storage URL or inventing OCR output.

### Verification

Local verification for this revised workflow: **83 tests passed across 10 files** (`rubric-reference-preparation`, `rubric-save-contract`, `rubric-batch-editor`, `assignment-rich-editor`, `question-editor-ai`, `teacher-reference-api`, `batch-rubric-contract`, `rubric-editor-review-update`, `rubric-draft-reconciliation`, and `rubric-batch-snapshot-state`). Coverage includes text-only/file-only/combined input, regeneration attachments, canonical context resolution without extra UI actions, source invalidation, partial/provider failure, obsolete extraction, preview aliases, and preparation-before-batch ordering. `npm run build` and `npm run lint` passed. Real Teacher JWT delivery, S3/provider OCR, database reload and deployed single/batch integration remain runtime acceptance checks; source and mocked tests do not establish those guarantees.

## Scope

### Empty student work protection (2026-10-04)

Backend assignment batch queries now load student-answer attachments alongside
answer text, so active image sources can be OCRed by `EssayAnswerInput` before
queueing. The shared resolver rejects an answer with no usable text or image OCR
instead of creating a blank grading step. OCR failures do not silently become
empty successful inputs.

AI's shared grading pipeline rejects an absent or whitespace-only `raw_text`
across all student steps before retrieval, rubric generation or adjudication.
Batch inputs are all checked before any question is scheduled. HTTP grading maps
this validation failure to 400; RabbitMQ treats it as a permanent job failure,
using the existing terminal-failure event contract rather than a grade result.
Confidence 1.0 and a nonempty steps array do not make blank text usable.

HTTP submission orchestration no longer inserts a synthetic `Không có bài làm`
step when an answer is missing (2026-10-06). Missing, empty and whitespace-only
answers now reach the shared batch validation unchanged and return HTTP 400
before any question is graded, including valid questions in the same batch.
Regression coverage exercises both HTTP route aliases. The focused AI contract,
grading, teacher-reference, transport and client suite passed 132 tests locally;
live provider and cross-service acceptance remain unverified.

Existing scores produced from blank batch payloads are not repaired by this
change. Deploy both services and rerun grading with the actual extracted answer;
teacher-approved scores remain subject to the existing grading protection rules.

This document covers:

- Generate one rubric for one essay question.
- Generate rubrics in batch for an imported exam job or a published assignment.
- Grade one essay question for one student answer.
- Grade all essay questions in one student attempt/submission.
- Queue batch grading for all submissions in an assignment.
- Publish grades.
- Internal RabbitMQ contracts used by backend and AI service.

Unless noted otherwise, frontend calls backend over HTTP only. RabbitMQ sections are included for backend/AI-service integration and debugging; frontend must not publish directly to RabbitMQ.

## Backend Contract Status and Evidence

Last backend source reconciliation: **2026-10-04** (including Student OCR authorization and grading failure handling). Public HTTP flows below describe the current implementation unless explicitly labelled planned. Frontend requirements are acceptance targets; dated frontend/AI review notes do not prove that those separate applications implement them.

| Evidence level | Meaning and current limit |
| :--- | :--- |
| Implemented in backend source | Routes, validation, persistence and dispatch verified against the source files linked below. |
| Verified by automated tests | The preceding backend fix run passed 959 tests excluding PostgreSQL tests, including added rubric identity, ownership, teacher-score protection, generation guards and job-progress regressions. This is a dated run, not a runtime deployment guarantee. |
| Limited runtime verification | The earlier PostgreSQL test run could not connect to `127.0.0.1:5434`. On 2026-10-03, local container logs and direct PostgreSQL reads verified one import rubric and one two-submission batch grading run (see runtime evidence below). This does not establish full integration coverage, migration completion or authenticated SignalR delivery. |
| Planned / decision pending | Full draft input/context versioning, distributed job progress and the Publish exam official-rubric policy remain open. Requirements in the planned draft specification are not claims of completed backend behavior. |

Source entry points: [HTTP controller](../src/TuteClass.API/Controllers/EssayGradingController.cs), [rubric/evaluation service](../src/TuteClass.Application/Services/EssayGrading/EssayGradingService.cs), [teacher grading service](../src/TuteClass.Application/Services/Assignments/AssignmentService.Grading.cs), [event consumer service](../src/TuteClass.Application/Services/Assignments/EssayGradingEventService.cs), [operation tracker](../src/TuteClass.Application/Services/Assignments/EssayBatchJobTracker.cs), and [realtime publisher](../src/TuteClass.API/Realtime/NotificationRealtimePublisher.cs).

### Shared HTTP Authentication and Error Handling

- Public endpoints in `EssayGradingController` require a Teacher JWT. This includes the generic submission/OCR routes; these are not student-authorized APIs. Student OCR uses the separately scoped route in `StudentExamsController` documented in Flow 5B.
- Assignment-scoped rubric save/read/confirm and publish enforce ownership: the authenticated teacher must be the assignment creator or the current owning class teacher. Import-scoped batch generation checks `ExamImportJob.TeacherId`. Teacher grading endpoints enforce owning-class authorization.
- Middleware-mapped exceptions return the following shape. JWT challenges, ASP.NET model-binding validation and controller-returned 404 bodies may use different bodies; frontend must classify by HTTP status before parsing the success DTO.

```json
{
  "status": 409,
  "title": "This question already has a rubric. Update the existing rubric.",
  "code": "Conflict",
  "errors": null,
  "traceId": "request-trace-id"
}
```

| Status | Current meaning | Client handling |
| :--- | :--- | :--- |
| 400 | Invalid body/identity/scope, unsupported question type or invalid score/steps | Retain edits and correct the request. Service defaults use `BadRequest`; specific grading validation may use `INVALID_SCORE`. |
| 401 | Authentication missing/invalid | Restore authentication; do not interpret as missing rubric. |
| 403 | Wrong teacher role/profile or ownership | Show access failure; do not retry as a create. |
| 404 | Missing rubric/assignment/update target, or missing process-local polling operation | Apply the endpoint-specific reconciliation rules below. Middleware uses `NotFound`; rubric/polling controller absence responses use a `message` body. |
| 409 | Creating a rubric on a question that already has one | Refetch the persisted rubric and reconcile; default code is `Conflict`. |
| 503 | Explicit AI availability/ingestion failure or invalid stored rubric JSON | Preserve edits and expose retry; default code is `ServiceUnavailable`. |
| 500 | Unexpected/unmapped exception | Reconcile durable state before retrying mutations. A failed response alone does not prove that nothing was saved. |

The exact error message is not a stable machine identifier. Do not invent endpoint-specific error codes beyond those implemented. In particular, legacy `KeyNotFoundException` and unexpected confirm/AI exceptions are not all converted to 404/503 by [the middleware](../src/TuteClass.API/Middlewares/ExceptionHandlingMiddleware.cs).

## Frontend Implementation Contract

Updated **2026-10-03**, reconciled with the local frontend source and the backend behavior described in this document. The rules below are acceptance requirements. The implementation/evidence matrix at the end of this section separately records what the frontend currently does and what remains unverified. The Save draft limitations in Common Rules take precedence over the target draft workflow. Source inspection and mocked tests do not establish deployed HTTP, database, AI or realtime guarantees.

### HTTP Flow Selection and Authority

| Teacher action | HTTP flow | Frontend boundary |
| :--- | :--- | :--- |
| Generate/refine one rubric | Flow 1: `POST /api/v1/essay_grading/generate-rubric` | Treat the response as generated content. Generation does not establish rubric persistence or official confirmation. |
| Save a new standalone rubric | Flow 2: `POST /api/v1/rubrics` | Require a persisted assignment/canonical question context; send `rubricId: null`, `isOfficial: false`. |
| Replace an existing rubric's content | Flow 2: `PUT /api/v1/rubrics/{rubricId}` | Use the known persisted target, including after regeneration. Every backend save invalidates official status. |
| Read current rubric | Flow 3: `GET /api/v1/rubrics` | Use documented assignment/question parameters; classify HTTP status before parsing `RubricDto`. |
| Confirm official rubric, optionally regrade | Flow 4: `POST /api/v1/rubrics/{rubricId}/confirm-and-regrade` | Confirm the saved canonical ID and explicit `applyRegrade` choice. Official ingestion and optional queueing belong to backend. |
| Generate rubrics for an import or assignment | Flow 5: `POST /api/v1/rubrics/generate-batch` | Send exactly one scope and question IDs from that scope. Completion requires backend snapshot reconciliation. |
| Evaluate an existing answer/attempt | Flows 7 and 9: teacher attempt/question evaluation endpoints | Use persisted attempt/question identities. Store/display suggestions without accepting them as teacher-final scores. |
| Accept/override one suggested grade | Flow 8: `PUT /api/teacher/grading/attempts/{attemptId}/questions/{questionId}/confirm` | Persist an explicit teacher decision, with the documented score/feedback fields. |
| Queue class grading with counts only | Flow 10: `POST /api/teacher/grading/assignments/{assignmentId}/batch-grade-ai` | Body is absent. Returned counts are queue acknowledgement; there is no returned polling operation ID. |
| Queue/poll an operation with a job ID | Flow 10: `POST /api/v1/essay_grading/batch-grade-job`, then `GET /api/v1/essay_grading/batch-grade-job/{jobId}` | Retain the returned operation ID; treat polling as process-local progress and reconcile durable grading results. |
| Finalize an attempt / publish grades | Flows 12 and 11 | Keep teacher finalization and publication separate from AI evaluation and from Publish exam. Follow each flow's validation and failure rules. |

Compatibility routes in the frontend API adapter are fallback behavior, not additional guaranteed backend routes. A 403, 409, 503 or ambiguous network failure must not trigger a different mutation in an attempt to obtain success. A rejected rubric batch request must not silently turn into a loop of per-question generation calls. Where an adapter retries a legacy route on 404, preserve the distinction between route absence and a missing entity; reconcile before retrying writes whose commit outcome is uncertain.

### Required Independent State

These are conceptual state boundaries, not new DTO fields or mandatory React variable names.

| Concern | Minimum information | Must remain separate from |
| :--- | :--- | :--- |
| Assignment scope | Scope kind, trusted assignment/import identity, canonical question mapping | UUID syntax and a generated rubric ID |
| Rubric provenance | Local/generated/persisted source, known persisted target ID, last saved backend snapshot | `isOfficial` and non-empty rubric content |
| Editing | Current draft, baseline/edit revision, edits made after generation was queued, optional backend conflict snapshot | Whether autosave is currently dirty |
| Save/confirm | In-flight ownership, saved canonical snapshot, confirmation pending, retained regrade choice | Async regrade completion |
| Rubric batch | Scoped local request token, queue timestamp, backend `batchJobId` when returned, waiting/synchronizing/error state | Grading batch state |
| Grading batch | Local request token, pre-request AI baseline, acknowledged queue counts, optional server operation ID, pending/completed/failed/unknown state | Final teacher grades and publication state |
| Regrade polling | Server operation ID, scope ownership, retry/deadline state, durable synchronization result | Whether its rubric is official |

An official rubric can coexist with pending, failed or unknown regrading. A saved draft can coexist with failed confirmation. An item failure can coexist with an active class operation. Avoid collapsing these combinations into one success/failure flag.

### Identity and Ownership

| Value | Meaning | Frontend rule |
| :--- | :--- | :--- |
| `jobId` in an import request | Import/review process | Use for import review and job-scoped rubric batch generation. Never pass it as `assignmentId`, including preview components. |
| `assignmentId` | Persisted assignment | Obtain from an assignment response or Save draft response. A UUID-shaped string alone does not prove an assignment exists. |
| `sourceQuestionId` | Import question identity | Resolve through the returned mapping after Save. Do not infer mappings from text or array position. |
| `questionId` | Question in the selected scope | Import batch uses import question IDs; assignment rubric/grading uses canonical assignment question IDs. |
| `rubricId` | Rubric identity | A generated GUID does not prove persistence. Use database provenance to select create versus update. |
| `batchJobId` / grading `jobId` | Async request/job identity | Keep separate from import and assignment identities. Match the active operation where the event provides a job ID. |

- Normalize GUIDs with trim and lowercase for comparisons and storage keys. Preserve their identity; do not generate replacement IDs for server entities.
- An unsaved rubric may have a local UI key, but that key must not be sent as `rubricId`. Create requests use `rubricId: null`.
- Send either the import scope (`jobId`, `assignmentId: null`) or the assignment scope (`assignmentId`, `jobId: null`) for batch generation. Do not select scope by falling back from one ID to the other.
- Teacher-only endpoints require the authenticated Teacher JWT. Student answer flows must use student-authorized APIs, not teacher OCR/submission endpoints.
- Local request tokens identify frontend ownership only. They are not server `jobId`, `assignmentId` or `rubricId` values and must never be sent in those fields. Store import and assignment scope explicitly even if their storage helpers share an implementation.
- A SignalR `jobId` can be a child submission worker ID; a SignalR `batchJobId` can fall back to that child ID after tracker loss. Neither becomes a whole-class identity merely because its name contains "batch". Use Flow 10's identity semantics and a known active polling operation.

### Rubric Persistence and Official Confirmation

Track these concerns independently: assignment persistence, rubric persistence, local dirty edits, save request state, official confirmation state, and regrade progress. `isOfficial` and the presence of `rubricId` are not persistence markers.

| Rubric source/action | Persistence state | Required save behavior |
| :--- | :--- | :--- |
| Manual rubric on an unsaved import | Local/embedded | Update the import draft through its review/correction workflow; do not call assignment-scoped rubric save. |
| Generate response for an assignment | Generated draft; persistence not established by generate | First explicit save uses `POST /api/v1/rubrics` with `rubricId: null`. |
| Rubric read from backend assignment/questions or rubric GET | Persisted | Edit with `PUT /api/v1/rubrics/{rubricId}`. |
| Successful rubric POST/PUT response | Persisted | Store the returned canonical ID and backend snapshot. Subsequent saves update that ID. |
| Regenerate/refine an existing rubric | Locally modified content | Preserve the known persisted target ID separately from a generated response ID. Update that target when replacing its content; use POST only for an intentionally new rubric. |

Persistence provenance is frontend state, not an extra backend DTO field. Do not require undocumented `isPersistedInDb` or `isTeacherEdited` fields in backend responses. An initial rubric loaded from a persisted assignment must be recognized as persisted without an unnecessary second GET. Normalize `rubricId`/`RubricId` at the API boundary.

The local implementation records provenance in memory in [rubricProvenance.ts](../src/features/grading/services/rubricProvenance.ts). Generated/local objects are not persisted merely because they contain a GUID. A parent echo of an editor-produced rubric must not be mistaken for a new database snapshot. Object metadata does not survive JSON serialization, cloning or a page reload; after restoring a cache, re-establish provenance from trusted backend data before choosing PUT. A cache is recovery content, not database proof. An explicit choice to accept a conflicting backend snapshot authorizes reconciliation; it does not by itself perform save or official confirmation.

Save and confirm are separate operations:

1. Validate the local rubric and submit all contract fields, including `sessionInfo`, primary `steps`, alternate `methods`, `coreConcept`, `finalAnswer`, `strategySteps`, and `commonPitfalls` when present. Preserve decimal scores in payloads; round only for display.
2. Retain the successful save response and its canonical ID before attempting confirmation. Creating a draft uses `isOfficial: false`; official confirmation is an explicit teacher action through Flow 4. Current backend POST/PUT always sets official false, including updates to an already official rubric. Saving neither ingests an official rubric nor queues regrading.
3. Call confirm using the returned persisted ID. Mark the UI official only after confirmation succeeds and reconcile with a rubric refetch.
4. On save failure, keep dirty content and any open regrade modal. Show an error, never a saved/official success state.
5. If save succeeds but confirm fails, retain the persisted snapshot and ID, keep confirmation pending, and offer confirmation-only retry. Update the modal's pending object as well as editor state; retry must not repeat POST/PUT or lose the selected regrade choice. Deliberate subsequent content edits start a new save workflow rather than confirming an obsolete snapshot.
6. Disable duplicate save/confirm actions while a request is running. Ignore responses belonging to a question/scope the editor has already left.

A rubric `GET` returning 404 means no rubric exists. Authentication, authorization, validation, and transient errors must remain distinguishable from absence; do not convert every exception to `null`. A body from a 404 response must never be interpreted as `RubricDto`.

Failure handling is endpoint-specific:

| Result | Required handling |
| :--- | :--- |
| Rubric GET 404 | Offer generation/local recovery. Do not parse the error body as a rubric. |
| Rubric PUT 404 | Keep edits; resolve/refetch the persisted target. Do not automatically create a replacement. |
| Rubric POST 409 | Refetch the existing rubric and present reconciliation. Do not fabricate a new ID or discard the teacher's draft. |
| Save validation/access failure | Retain the draft/modal and show the relevant error; no save/confirm success message. |
| Save returns success without a canonical ID | Do not confirm a generated/local ID. Report an invalid success response and reconcile persisted data. |
| Confirm ingestion failure before official save | Keep the saved unconfirmed snapshot and retry confirmation using that ID. |
| Confirm network/500 error or regrade queueing failure | Refetch rubric and grading before deciding what to retry. The rubric may already be official; another successful confirm with `applyRegrade=true` can enqueue another operation. |
| Refetch fails after confirmed success | Keep the successful confirmation snapshot but expose synchronization failure. Do not report a grading result from rubric confirmation alone. |

There is no guaranteed HTTP idempotency key for confirmation/regrading. A disabled button prevents local double clicks; it does not make uncertain-outcome mutation retries idempotent. If edits occur while save is in flight, retain newer local content and the saved canonical target separately. Confirming the older saved snapshot must not mark those newer edits official. Requests already sent may finish on the server after unmount; frontend disposal prevents stale UI writes and is not backend cancellation.

### Rubric Batch Completion and Draft Reconciliation

`RubricBatchCompleted` is an invalidation signal. Its `rubrics` array is raw integration data, not the frontend display or persistence source. Never copy its steps/methods into drafts or session caches, even after client normalization.

For import scope, refetch `GET /api/exam-imports/{jobId}/review`. Each `questions[]` item exposes `rubric` as a nullable **JSON string**, not an embedded rubric object. Parse a non-empty string once at the frontend API boundary before reading `steps` or `methods`; malformed JSON is a synchronization error, not proof that no rubric exists. Backend merges `ExamImportQuestionCorrections.Rubric` by question identity and the HTTP response must preserve that value. Database persistence alone does not prove that the review response includes the rubric.

On 2026-10-03, a captured review response omitted `rubric` even though PostgreSQL contained it. The application service already merged it, but `ExamImportReviewQuestionResponse` and controller mappings dropped it. The local source fix adds nullable `Rubric` to the public response and passes it through review, updated-question and shared question mappings. All six `ExamImportControllerReviewTests` passed, including an assertion that HTTP JSON serialization preserves the rubric string. Deployment of this fix and a fresh authenticated GET review response still require verification; the earlier database JSON export is not an HTTP response artifact.

Required handling:

1. Resolve event scope and compare IDs case-insensitively. An event with no reliable matching scope may trigger a safe refetch, but must not mutate an arbitrary active draft or mark its operation complete.
2. On a matching completion, refetch import review for import scope, or assignment questions/rubrics for assignment scope. No dedicated rubric batch status polling endpoint is currently guaranteed.
3. Pass an explicit refetch/invalidation callback from the query-owning container to the editor. `AssignmentReview` is data; it does not contain React Query's `refetch` method.
4. Merge the backend snapshot by question identity. Preserve locally dirty rubric, explanation, and other edited fields. Track dirtiness through the actual editing workflow; rubric content being non-empty does not prove teacher edits.
5. If the teacher edited a rubric after generation was queued, preserve it and surface that a newer backend result is available for reconciliation. Do not silently overwrite or resave the stale result.
6. Refresh caches only from backend snapshots. A refetch failure keeps existing content and exposes a retry; receiving an event alone does not prove synchronization succeeded.

Before queueing, flush valid import review/correction edits and record the generation boundary. Protect changes made after that boundary even when autosave later clears `dirty`. A completion can be broadcast after backend guards reject stale generated output; an empty/no-change refetch is a valid outcome, not permission to reconstruct content from the event.

Capture the active local request token before an async refetch. On settlement, check scope, owner and request token again before clearing pending. An old successful refetch must not clear a replacement operation. On synchronization failure, retry the same refetch; do not enqueue generation again merely to obtain fresh data. Show `waiting_for_ai` and `synchronizing` distinctly, retain existing content, and allow an explicit choice to adopt the backend rubric. That choice must preserve unrelated edits and must not silently save or confirm the adopted content.

Keep waiting-for-AI and synchronizing/refetch state distinct. Do not label generated output official unless the refetched backend rubric is official.

### Frontend Rubric Selection, Readiness and Editing Locks

The import editor's batch modal exposes two selection modes. These are client-side filters over the current essay drafts; they do not add a new backend or AI request field.

| UI choice | Selected questions | Public request mapping |
| --- | --- | --- |
| `Câu chưa có Barem` | Essay questions without top-level rubric steps and without steps in any rubric method. Includes a manually entered answer with no grading steps, and a question with neither answer nor rubric. | Send exactly the selected question IDs in `questionIds`. |
| `Tạo lại tất cả` | All essay questions in the active scope, including those already containing rubric steps. | Send all essay question IDs in `questionIds`. |

Never send MCQ IDs for these modes. Disable `Bắt đầu` when the selection is empty: an empty `questionIds` array means all eligible questions to the backend, not zero work. Send exactly one scope (`jobId` for import, or the real `assignmentId` for assignment). The selected count is `questionIds.length`; backend `totalQuestions` describes the eligible work it actually queues. The import editor flushes valid review edits before queueing. Regeneration remains subject to backend snapshot guards and produces unconfirmed output; it does not confirm a rubric or grade submissions.

Answer readiness and rubric availability are separate UI conditions:

- `Đã có đáp án` / green question navigation requires otherwise valid question content/score and, for essays, nonblank `explanation` **or** `rubric.finalAnswer`. Missing both gives `Chưa có đáp án` / yellow. These labels do not prove persistence or official confirmation.
- An essay has a Barem for batch selection/counting when `rubric.steps` is nonempty or at least one `rubric.methods[].steps` is nonempty. An answer-only rubric or explanation is still eligible for missing-rubric generation. Do not use answer readiness as the Barem count.
- Import review can return `rubric` as a JSON string; the frontend mapper parses it before evaluating steps, methods and final answer. `explanation: null` does not invalidate `rubric.finalAnswer`. An all-zero rubric `assignmentId` is not a usable persisted assignment ID.

The editor shows a `Spin` overlay and makes the essay card inert while AI is working, with guards against content/score update callbacks. Batch generation currently locks all essay cards in that editor, including during completion refetch; MCQ cards stay interactive. Single-question generation and regeneration lock only that essay card. `RubricEditor.onGenerationStateChange` reports single-generation activity through `QuestionEditor` / `StudentQuestionPreview` to the owning screen. Release the single-card guard before publishing the successful generated rubric so the authorized result is accepted; release it on failure or editor disposal as well. Other question cards remain interactive, and batch initiation is disabled while a single generator is active. These client locks do not replace backend snapshot guards or cancel work on the server.

Import batch waiting state is shared between the editor and assignment list through `batchRubricStore` in sessionStorage, keyed by normalized scope ID. Capture a local request token, batch correlation when available, and each selected question's serialized rubric at queue time. Both views must receive store notifications when pending clears. The list's `Đã có Barem AI` tag currently reflects this local completion flag, not a fresh database read or official confirmation.

The import editor refetches durable review every 10 seconds while waiting, and on hub start, becoming visible or coming online. Matching realtime completion still triggers refetch. For missed-event recovery, the current client can clear pending after all selected questions have nonempty backend rubrics that differ from the stored queue baseline; partial changed output updates the progress count. Existing unchanged rubrics cannot complete a regeneration. A legacy pending entry without a baseline requires realtime completion or expiry rather than inferring success from existing content.

This HTTP comparison is a UI recovery heuristic, **not authoritative batch attribution**: unrelated backend edits can change rubric JSON, and identical generated output can leave it unchanged. Durable per-operation result/revision evidence is still needed to distinguish those cases reliably. Preserve uncertain state where evidence is insufficient. Pending expiry stops the UI wait; it does not establish backend cancellation or successful generation.

On review reconciliation, merge unedited rubric/answer fields while preserving unrelated unsaved fields. Restore only dirty local recovery content, with its original baseline; a clean cache must not replace a newer backend snapshot. A no-op editor callback must not mark a question edited after queueing. Actual edits after queueing remain protected even if autosave clears `dirty`, with explicit adoption of conflicting backend content.

### Realtime Grading Scope and Terminal States

All listeners and stores must share the same event classification. Fixing a screen listener alone is insufficient if a global store still clears pending state.

| Event evidence | Allowed effect |
| :--- | :--- |
| One `submissionId`/`attemptId`/question completion | Refetch affected grading data; keep class batch pending. `COMPLETED` describes that item, not necessarily the class. |
| Counts with uncertain scope, or generic notification | Refetch only. Do not infer whole-class completion. |
| Explicitly established whole-operation completion, or matching operation-wide counts reaching a positive total | Refetch and reconcile whole-operation completion. Verify counts refer to the active batch, not one submission's questions. |
| One submission failure | Refetch, show its failure and retry/manual grading option; continue tracking other submissions. |
| Established whole-operation failure | Mark failed, remove pending, clear any completed flag, show retryable error and refetch durable grading data. |
| Missing/ambiguous scope | Safe invalidation only; no terminal transition for an unrelated active operation. |

`status: COMPLETED`, `status: FAILED`, an event name containing "Batch", or `completedCount >= totalCount` alone is not enough to establish whole-operation scope. Current grading realtime payloads identify an item and contain no counts. Operation-wide counts exist only in Flow 10 polling responses. No additional scope field is currently guaranteed by this document.

- Normalize the event envelope once, including IDs, status, counts, and error details from supported `data`/`notification.data` wrappers. ID extraction from a nested object while status is read only from the outer object produces inconsistent behavior.
- Keep rubric events and grading events semantically distinct even if compatibility notification channels dispatch to both listener sets. A rubric generation completion must not finish an active grading batch.
- Deduplicate terminal effects where `eventId` exists. Duplicate signals may safely invalidate data, but must not produce duplicate success messages or reverse failure state.
- For the count-only teacher batch endpoint, periodically refetch grading while pending. Completion comes from relevant durable AI evaluation data, not from teacher-finalized grades alone. Regrade must not be considered complete merely because the previous run already has scores.
- AI suggestions remain suggestions until the teacher explicitly accepts/overrides and confirms or finalizes through the grading workflow. Do not automatically persist an AI evaluation as a final teacher score merely because it arrived.

#### Count-only Batch Reconciliation

The current count-only UI path uses [batchAiGradingStore.ts](../src/features/grading/services/batchAiGradingStore.ts) and periodic grading HTTP refetches. Its algorithm is intentionally limited:

1. Before the queue request, capture AI score/feedback fingerprints for each expected student and essay question, including pairs whose answer row is currently missing. A missing answer must not shrink the expected population.
2. Retain `totalEssayQuestionsQueued` after the HTTP acknowledgement. `totalSubmissionsQueued` counts submissions; the AI-baseline progress counts essay evaluations. Do not mix these units in a progress label or use all enrolled students as the queued total.
3. Refetch durable grading while pending. Count a baseline pair only when its current answer has an AI evaluation and its AI fingerprint changed. A score of zero is a valid suggestion; removal of evaluation data is not completion. Changes to teacher-final score alone do not count.
4. The current implementation clears pending only when the acknowledged positive question total equals the baseline population and every baseline pair has a changed AI evaluation. Without acknowledgement, with a population mismatch, or with unchanged old suggestions, retain uncertainty.
5. At the frontend waiting deadline, stop automatic waiting as `unknown`, retain durable results and offer refresh/retry. Do not label an unchanged regrade failed merely because it cannot be distinguished from its previous results.

This fingerprint rule is a fallback heuristic, not proof of per-operation freshness. Unrelated single-question evaluation or another overlapping batch can also change AI data. Identical successful regrade output cannot be detected. The current DTOs do not guarantee the exact queued attempt set or evaluation operation/revision identity. Precise reconciliation requires backend evidence such as a durable operation and its evaluated question coverage; those additions remain decisions, not fields the frontend may require today.

For a count-only request, store the local ownership token but do not invent or infer the missing server operation ID from an item event. Such an event can invalidate data and surface an item error; it cannot establish a class-wide terminal result. For a polling operation, use the matched job-status response for whole-operation state, then refetch durable suggestions. Current backend broadcasts are item signals even when they include the parent `batchJobId`.

### Regrade Polling Lifecycle

When confirm returns `regradeTriggered: true` and a `batchJobId`, start polling Flow 4's job status endpoint and retain the operation identity separately from rubric state.

- Permit at most one active polling request per operation. Dispose timers/requests on unmount, scope change, replacement operation, and terminal status. Prevent a slow response from updating a different question or assignment.
- On `COMPLETED`, stop polling and refetch assignment/attempt grading data and relevant rubric data. Show completed only after reconciling the durable result.
- On `FAILED`, stop polling, show a failure/retry state, and refetch grading data to retain partial results.
- On polling 404, stop reliance on that process-memory job status and refetch assignment/attempt grading. The result is unknown until durable data resolves it; do not claim success or failure from 404 alone. Continue a bounded data-refresh/retry path if necessary.
- On transient errors, retain progress with retry/backoff. Handle 401/403 through authentication/authorization handling. Do not start an indefinite interval that silently ignores all failures.
- A rubric GET immediately after confirm does not replace the grading refetch required after async regrade finishes.

Current frontend policy in [regradePolling.ts](../src/features/grading/services/regradePolling.ts):

| Parameter / outcome | Local implementation policy |
| :--- | :--- |
| Normal polling | First request after 3 seconds; schedule the next request only after the previous one settles. |
| Status waiting deadline | 5 minutes from starting this polling owner. This is a UI deadline, not backend's 30-minute tracker timeout. |
| Transient failures | Increasing retry delays, capped at 30 seconds; stop as unknown after five accumulated failures or the deadline. A normal nonterminal status response resets the retry counter. |
| Polling 404 | Switch away from status reads to bounded grading/rubric refreshes. At most five successful refresh passes; errors are also bounded. |
| Terminal status | Retain that terminal evidence while retrying a failed reconciliation. Display completed/failed only after durable grading/rubric refresh succeeds. Exhausted reconciliation ends as unknown. |
| 401/403 | Stop automatic retries and expose authorization failure; use the application's auth handling. |
| User selects synchronization retry | Restart reconciliation/polling for the retained operation, not another confirm or queue mutation. |

After lost job status, the current polling helper always ends as unknown once its bounded refresh path is exhausted; it does not infer a new terminal result merely from visible old scores. Backend may continue processing after the frontend deadline. A retry button that reloads status/results is different from a teacher action that queues a new regrade.

### Pending Storage and Timeout

Batch rubric pending state expires five minutes after queueing. Store an operation timestamp, scoped IDs, and request identity when available. Restore only unexpired entries after reload.

- Check expiration while the UI is open and notify subscribers when entries expire. Expiration ends UI waiting; it does not prove the backend job failed or completed.
- On expiration, offer refetch/retry without marking official or completed. A late valid event still triggers reconciliation.
- Normalize storage IDs consistently when writing, reading, and clearing. Do not remove a newer pending operation in response to an older job's event.
- Remove failed entries without setting completed. Clean up subscriptions/timers on owner disposal or module hot replacement; avoid multiplying background timers.
- Legacy boolean-only pending entries have no timestamp and cannot satisfy the TTL guarantee; migrate or expire them.

Storage details are local implementation choices, not backend DTOs:

| Store | Current persisted UI information | Expiration / owner behavior |
| :--- | :--- | :--- |
| Rubric batch, `sessionStorage` | Normalized scope key, queue timestamp, local request token, optional backend batch ID, separate completed flag | Five-minute pending TTL; background expiration scan every 10 seconds and subscriber notification. A completion flag means reconciliation succeeded, not official confirmation or database persistence of each raw event rubric. |
| Grading batch, `sessionStorage` | Normalized assignment key, local token, timestamp, baseline, acknowledged total, optional server job ID, state/error and bounded event deduplication history | Five-minute UI waiting deadline; expiration becomes unknown, with periodic subscriber updates. Existing teacher grades never turn that timeout into success. |
| Import question drafts, `localStorage` | Draft records and baseline/dirty content for recovery | Separate from pending TTL. Restored JSON cannot recover in-memory provenance or all generation-boundary protection; re-establish scope/provenance before mutations. |

Session storage is browser-tab UI state, not a durable job ledger or cross-tab lock. After reload, do not extend an operation's original waiting deadline by assigning a new timestamp. Owner cleanup must unsubscribe screen listeners and dispose polling timers; module-owned store timers/subscriptions must be disposed on hot replacement. No frontend timer cancels worker processing.

### Frontend Acceptance Tests

These are required behavioral checks, not statements of existing test coverage. Use mocked HTTP/SignalR for frontend cases and backend integration tests for persistence guarantees.

| Scenario | Expected observable result |
| :--- | :--- |
| Generate a new rubric, edit, save | POST with null rubric ID; retain returned GUID; next edit uses PUT. |
| Load existing rubric as initial assignment data | First edit uses PUT without requiring an undocumented persistence flag. |
| Regenerate an existing saved rubric | Save targets the known persisted rubric; generated ID does not select a nonexistent update target. |
| Save fails (400/403/409/503 or network error) | Dirty content remains; no success/official state; modal remains retryable. |
| Save succeeds, confirm fails, retry | Saved canonical ID retained in editor and modal; retry confirms that ID without duplicate creation. |
| Rubric GET 404 versus 403/503 | 404 offers generation; other errors show appropriate failure/retry behavior. |
| Rubric event contains different raw steps from backend GET | UI/cache use backend GET results only. |
| Rubric event arrives during local teacher edits | Local edits remain intact; refetch reconciliation does not silently overwrite them. |
| Event IDs differ only in case | Matching scope refreshes correctly, including pending storage cleanup. |
| Nested notification payload | IDs, status, counts, and error handling agree across store and screen. |
| One submission completes during class batch | Refetch occurs; pending remains; periodic refresh continues in every subscribed view. |
| One submission fails while others run | Item error shown; remaining work stays tracked. |
| Rubric completion during grading batch | Rubrics refresh; grading batch does not become completed. |
| Whole batch fails | Failed state, no completed flag, durable partial results retained after refetch. |
| Regrade terminal response or polling 404 | Correct grading refetch occurs; no terminal result invented from missing status. |
| Unmount/scope switch during polling | No continuing timer or stale UI update. |
| Five-minute expiry and reload | Waiting resets and subscribers update; no false completed/failed state. |
| Duplicate or old-operation event | No duplicate terminal effects; newer pending operation preserved. |
| Teacher accepts AI score | Explicit confirm/finalize action persists the teacher decision; evaluation alone does not finalize it. |
| Save returns `RubricId` with different casing | API normalization retains the canonical identity; subsequent update/confirm uses that identity. |
| Teacher edits while save is in flight | Newer local draft remains dirty; the successful saved snapshot/ID is retained separately. |
| Autosave finishes after generation was queued, then AI completes | Post-queue teacher edits remain protected even when ordinary `dirty` is false; reconciliation is explicit. |
| Same-length backend rubric changes during local editing | Content changes are detected; local edits remain and a conflict is surfaced. |
| Queue acknowledgement and expected population differ | Keep pending/unknown; do not calculate a false whole-operation completion from a subset. |
| Answer row is missing before queueing; AI later writes score zero | The pair is included in the baseline and zero is recognized as evaluation data. |
| AI evaluation is removed during refresh | Removal does not count as successful grading. |
| Regrade produces identical AI score/feedback | Count-only fallback retains uncertainty; never use old final scores to claim that run completed. |
| Refetch fails after queueing succeeded | Preserve pending and existing results; expose synchronization retry without calling queue again. |
| Confirm fails after backend official save / queue acceptance | Refetch durable state and reconcile the uncertain commit before another mutation. |
| Lost status, partial failure, backend tracking timeout | Preserve partial grading data; frontend unknown/failed state does not assert that workers stopped. |

### Frontend Implementation and Acceptance Evidence — 2026-10-03

The 2026-10-02 review gaps have been superseded by the local frontend fixes. The preceding frontend fix session passed **115 tests in 13 selected files**, followed by **41 tests in five affected files** after the final reconciliation change. Production build passed; lint completed with pre-existing warnings. These are dated runs, not tests rerun by this documentation edit and not a declaration that every acceptance row above is covered.

| Area | Source / automated evidence | Remaining limit |
| :--- | :--- | :--- |
| Rubric identity, save and confirmation-only retry | [RubricEditor](../src/features/grading/components/rubric/RubricEditor.tsx), [HTTP adapter](../src/features/grading/api/essayGrading.api.ts), [rubric HTTP/editor tests](../tests/rubric-save-contract.test.tsx) | Tests cover initial PUT, generated draft POST/canonical PUT, regeneration, decimal metadata, save 400/403/409/503, retained confirmation/regrade choice, duplicate save, stale save/generate scope and GET error distinctions. Cloning/reload provenance and uncertain backend commit retries still need broader verification. |
| Rubric completion refetch and retry | [AssignmentEditorContainer](../src/features/assignments/components/teacher/editor/AssignmentEditorContainer.tsx), [AssignmentEditorScreen](../src/features/assignments/components/teacher/editor/AssignmentEditorScreen.tsx), [batch editor tests](../tests/rubric-batch-editor.test.tsx) | Tests capture the realtime callback and mock HTTP/query refetch, rather than exercising a live SignalR transport. Assignment-scope generation and draft mapping need integration coverage. |
| Dirty edits after queueing and explicit adoption | [question draft hook](../src/features/assignments/hooks/teacher/useAssignmentQuestionDrafts.ts), [draft reconciliation test](../tests/rubric-draft-reconciliation.test.tsx), rubric editor tests | Covers autosave-cleared dirtiness, same-length changes and explicit acceptance. Reload, overlapping generation operations and all other edited-field combinations remain acceptance targets. |
| Shared grading event scope and storage | [event normalization](../src/shared/services/realtime/normalizeAiEvent.ts), [batch grading store](../src/features/grading/services/batchAiGradingStore.ts), [pending contract tests](../tests/grading-pending-contract.test.ts) | Tests cover nested/case-normalized errors, item/operation/rubric/old-job events, deduplication, missing evaluations, queue mismatch, unchanged old suggestions and unknown expiry. Server operation identity is absent on the count-only route. |
| Regrade polling lifecycle | [polling helper](../src/features/grading/services/regradePolling.ts), [polling tests](../tests/regrade-polling.test.ts) | Tests cover terminal reconciliation, 404 bounded refresh, backoff/authorization, sequential requests and disposal. Full editor-to-HTTP-to-query-cache integration and deployed tracker behavior remain unverified. |
| Existing grading/student/editor regressions | `teacher-assignment-grading`, `teacher-assignment-list`, `student-essay-flow`, `assignment-rich-editor`, `question-editor-ai`, rubric normalization and architecture tests | Selected existing tests passed; they do not individually prove all rubric/grading acceptance scenarios. |

Frontend grading follow-up on **2026-10-03** (local source; live browser/API verification remains pending):

- The routed screen uses `features/grading`. Its mapper keeps backend `score` separate from `aiSuggestedScore` and no longer copies AI feedback into editable teacher comments. Receiving a single-question AI evaluation updates suggestion metadata without triggering teacher-grade autosave.
- The essay card reads backend `suggested_score`, `review_status` and `teacher_review_reasons`. High-risk and medium-risk results show mandatory/recommended review alerts even when the reasons array is empty. Explicit `Duyệt điểm AI` and `Xác nhận điểm giáo viên` actions call Flow 8, including valid zero scores.
- `Chấm & tiếp theo` requires teacher scores for all essays, confirms each answer, finalizes the attempt and refreshes grading before advancing. Errors stop advancement. Publication uses a separate `Công bố điểm` confirmation and Flow 11; AI completion does not publish grades.
- A separate AI-suggestion total and question coverage are shown with up to two decimal places. Autosave 409 errors are surfaced without a versionless overwrite retry.
- In development mode, `teacher-grading / grading_snapshot_received` browser-console events summarize attempt IDs, AI totals/coverage, teacher-confirmed counts and backend final scores. They omit student names and answer content. These events are not persisted historical logs and do not establish receipt of the earlier 15:14 batch.

Validation for this follow-up: all 18 `teacher-assignment-grading` tests passed in the final run; the other selected files (`grading-pending-contract`, `regrade-polling`, `rubric-save-contract`) passed 29 tests. Production build and lint passed, with existing chunk-size/lint warnings. The existing PDF viewport test passed alone but exceeded its 20-second timeout in the expanded suite; its local timeout is now 40 seconds, with its assertions unchanged. These mocked checks do not verify authenticated live confirmation/publication or the earlier batch's browser display.

Open frontend acceptance items and backend dependencies:

- A save 409 (or missing PUT target) now refetches the existing rubric and retains local edits. The conflict notice exposes the server steps and explicit choices to load the server version or keep the local edit against the resolved persisted target. Neither choice saves or confirms automatically; a failed server reload retains the local content.
- Confirmation-only retry now refetches both rubric and grading before sending another mutation. Failed reconciliation blocks retry. If the canonical rubric is already official, it does not repeat confirmation or queueing; requested regrading remains unknown without an operation ID. A nonofficial canonical target permits confirmation-only retry with the retained regrade choice. Repeated successful confirm/regrade is still not guaranteed idempotent.
- In-memory provenance is lost on serialization/reload. A restored generated GUID or cloned object must not be promoted to persisted solely from ID shape; this needs explicit recovery coverage.
- Current rubric scope matching permits events without a batch ID. The local request token protects a refetch that started before a replacement operation, but cannot prove that an incoming ID-less event belongs to the newer operation. Missing reliable event identity remains a reconciliation limitation.
- Count-only fingerprint reconciliation can neither distinguish identical new output nor reliably attribute every changed evaluation to one run. Avoid overlapping mutations, retain unknown state where evidence is insufficient, and agree durable operation/revision evidence with backend.
- Test timer-driven expiry, reload, cross-view pending behavior, missed/duplicated live SignalR targets, uncertain confirmation commits, explicit grade confirmation/finalization/publication and source-to-canonical draft mappings end to end before declaring release compliance.

Passing normalization tests or a production build does not establish these workflows. Record the acceptance scenarios exercised when declaring frontend compliance.

## AI Service Implementation Contract

Verified against the current local AI and sibling backend source on **2026-10-02**, including uncommitted changes. This section specifies how to fix AI integration. Source inspection is not deployed/runtime verification. Existing frontend and draft-publication specifications remain separate.

### Authoritative Receiver Contracts

- HTTP: [EssayGradingHttpContracts.cs](../src/TuteClass.Application/Services/Assignments/Models/AiContracts/EssayGradingHttpContracts.cs) and [EssayGradingAiClient.cs](../src/TuteClass.Infrastructure/ExternalServices/Ai/EssayGradingAiClient.cs).
- Submission events and rubric failure: [EssayGradingBatchQueueMessage.cs](../src/TuteClass.Application/Services/Assignments/Models/AiContracts/EssayGradingBatchQueueMessage.cs).
- Rubric completion: [EssayGradingAiContract.cs](../src/TuteClass.Application/Services/Assignments/Models/AiContracts/EssayGradingAiContract.cs).
- Single-question events: [EssayGradingAiEvents.cs](../src/TuteClass.Application/Services/Assignments/Models/AiContracts/EssayGradingAiEvents.cs).
- Event decoding/persistence: [EssayGradingEventMessageProcessor.cs](../src/TuteClass.Infrastructure/Messaging/EssayGradingEventMessageProcessor.cs) and [EssayGradingEventService.cs](../src/TuteClass.Application/Services/Assignments/EssayGradingEventService.cs).

Use explicit receiver JSON names and actual producer bytes. `PropertyNameCaseInsensitive=true` handles letter case; it does **not** map `eventId` to `event_id`. The AI-service publisher (`app/messaging/publisher.py`) selects `by_alias` per routing key, and AI-service `APIModel` (`app/schemas/common.py`) defaults to camelCase. Changing all messages globally to snake_case would break other receiver contracts.

| Boundary | Required field naming | Current AI status / fix |
| :--- | :--- | :--- |
| Backend HTTP request | snake_case top level; session context accepts camelCase aliases | Supported |
| AI HTTP response | camelCase, including nested DTOs | Supported; examples below use this actual response shape |
| `submission.grading.completed.v1` | snake_case envelope and `graded_questions[]`; nested `step_evaluations[]` use camelCase | Implemented: event-specific serialization; cross-service acceptance pending |
| `submission.grading.failed.v1` | snake_case | Implemented: event-specific serialization; cross-service acceptance pending |
| `rubric.generate.batch.completed` | camelCase, including nested rubrics/methods/checkpoints | Preserve current naming |
| `rubric.generate.batch.failed` | snake_case | Implemented: event-specific serialization; cross-service acceptance pending |
| `essay.grading.completed.v1` / `essay.grading.failed.v1` | camelCase | Preserve current naming |

Do not assume `model_dump(by_alias=False)` alone solves submission completion: its nested step evaluation DTOs must retain camelCase. Prefer explicit transport DTOs or per-event serialization whose exact output is verified through the existing publisher.

### Backend scoring from deductions

`deduction` is the non-negative number of points deducted at that step: `0` means no deduction and `0.5` means deduct half a point. Negative deductions are rejected; they must never increase the awarded score. A failed step caused by an earlier error may have `consequentialError = true` and `deduction = 0` to avoid repeated penalties. Backend does not infer a penalty from step status or automatically remove a positive consequential deduction.

For single-question HTTP grading and RabbitMQ completion events, backend calculates:

```text
suggested_score = max(0, max_possible_score - sum(deduction))
```

The cap comes from the backend question score (or the resolved request cap for single-question evaluation), rather than trusting the AI-reported cap. Backend saves this calculated score even when AI `score` / `suggested_score` differs. Step awarded points and caps are taken from the explicit AI `awardedScore` / `maxScore` pair. Backend never derives them from `stepIndex` or deduction. The overall score for non-empty evaluations is calculated from raw deductions.

Submission events use `step_evaluations`, falling back to the JSON-string `rubric_breakdown` when no non-empty evaluations are available. Legacy single-question events use `step_alignment_details.step_evaluations`, then `rubric_breakdown`. An explicit empty step array means no step allocation: retain the AI total clamped to the backend cap, and do not fabricate passed rubric steps. For legacy payloads without usable step data, backend retains the AI score clamped to `[0, backend question cap]`; these payloads cannot be verified against the deduction formula. AI producers should always supply step evaluations for deduction-based scoring.

### Submission Completion: Producer Contract

As verified in AI source on 2026-10-04, `QuestionGradingDetail` and the batch handler emit the fields below. This establishes producer support; deployed cross-service acceptance still requires integration verification. `QuestionGradingDetail` declares and serializes these fields:

| Fields | Required semantics |
| :--- | :--- |
| `question_id` | Original canonical question UUID |
| `score`, `suggested_score` | Equal AI suggested scores; zero is valid |
| `max_possible_score`, `max_score` | Equal original question caps |
| `feedback` | AI feedback |
| `rubric_breakdown`, `step_alignment_details` | JSON strings, not nested JSON objects |
| `review_status` | Actual AI risk enum value |
| `teacher_review_reasons` | Array, including empty array when appropriate |
| `step_evaluations` | Array of camelCase `StepEvaluationDto` objects |

The current schema declares these metadata fields and the handler populates them. Earlier versions supplied undeclared constructor arguments that Pydantic ignored; this is fixed. Backend reads metadata directly; it does not recover it from `step_alignment_details`. Its step fallback parses `rubric_breakdown`; missing review status becomes `AUTO_CONFIRMED` in stored feedback.

AI risk enum values are `LOW_RISK_READY_FOR_QUICK_APPROVAL`, `MEDIUM_RISK_REVIEW_RECOMMENDED`, and `HIGH_RISK_MANDATORY_REVIEW`. Preserve them. Public `needs_review` examples do not define an AI enum mapping.

Original `event_id`, `job_id`, and `submission_id` must be serialized under those exact names. Otherwise the backend may receive empty GUIDs and fail attempt resolution/deduplication. Invalid or missing entity IDs must be rejected rather than replaced by random UUIDs; the current handler `_to_uuid` rejects malformed and empty identities. A newly generated event ID is distinct from a request/entity ID; stable event identity across retries requires an explicit idempotency design, not substitution of a question ID.

### HTTP Grading Response Shape

Backend expects `SingleQuestionGradingResponse` from both `/grade-single-question` (when available) and `/evaluate-single-question` (fallback). Current AI implements the fallback route; a new alias is optional because backend tries fallback on 404. Required envelope:

```json
{
  "status": "success",
  "submissionId": "99999999-9999-9999-9999-999999999999",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "result": {
    "detectedMethodName": "Phân tích nhân tử",
    "maxPossibleScore": 10,
    "suggestedScore": 6,
    "reviewStatus": "MEDIUM_RISK_REVIEW_RECOMMENDED",
    "stepEvaluations": [],
    "teacherReviewReasons": ["Thiếu nghiệm âm"]
  }
}
```

`/evaluate-submission-questions` returns `status`, `submissionId`, `totalQuestions`, and `results[]` with camelCase grading fields. It is synchronous grading for one submission, not class batch polling. Generation returns `GeneratedRubricResult` (`solutionMethod`, `methods`, `coreConcept`, etc.), not public `RubricDto.steps`; backend performs the conversion. Backend's current single-generation request does not carry assignment/question IDs, so AI's default `questionId=custom_q` must not become a persisted canonical question identity.

### Remaining Input and Semantic Fixes

| Area | Evidence / required behavior |
| :--- | :--- |
| Batch identities | HTTP assignment and import IDs are independent; neither aliases the other. Absent HTTP response IDs remain empty strings for receiver compatibility. |
| Teacher rubric | HTTP and worker support `steps`, `stepNumber`, `solutionKey`, and `maxScore`. HTTP also preserves `methodId`, `methodName`, `isPrimary`, `isMandatory` (including false), and `criteria`. Explicit checkpoint scores take precedence, then weights, then equal allocation. |
| Rubric regeneration | Single and batch generation forward teacher feedback, current rubric and raw/existing solution. A supplied nonempty current rubric disables seeded-RAG bypass. |
| Session context | Generation resolves subject and grade independently: explicit top-level values, then session context, then Math/grade 10 defaults. This requirement concerns generation; grading worker context resolution still uses its job subject/grade defaults. |
| OCR | Provider failure or empty text raises HTTP 500. Backend maps unsuccessful calls to service-unavailable errors. Provider confidence zero is preserved with a null check. Live provider acceptance is pending. |
| Fallback rubric | Pipeline generation receives the original question cap. Batch generation defaults a missing/null cap to 1 and preserves an explicitly supplied zero or decimal cap. HTTP generation permits zero; HTTP/worker grading requires a positive cap. |
| Draft/version rollout | Versioned requests/results and stale-result rejection remain target extensions requiring backend implementation; fixed Save `contentVersion=1` is not freshness protection. |

### Implementation Update After Contract Fixes (2026-10-03)

The following Python implementation/test results are inherited AI-service review records. Those Python source paths belong to the AI repository, are unavailable in this backend workspace, and were not reverified during this backend documentation update.

This update supersedes the earlier source-status observations above, while retaining their required wire contracts. The workspace now selects publisher casing per event routing key; submission completion/failure and rubric failure use snake_case, while other event families retain camelCase. Submission metadata is declared in the schema. Batch generation forwards refinement fields through HTTP and RabbitMQ to single generation. Session subject/grade are resolved independently of lesson title, with explicit top-level values taking precedence. IDs are validated before pipeline work; invalid/missing/empty UUIDs raise `PermanentJobError` instead of generating replacements. HTTP batch no longer aliases import or batch identity into assignment identity. Earlier fixes preserve zero OCR confidence and pass the question cap into fallback generation.

Regression tests in AI-service `tests/unit/test_essay_grading_transport.py` exercise actual publisher bytes with a fake exchange, nested camelCase step metadata inside snake_case submission events, zero scores, JSON-string preservation, session precedence, refinement propagation, and rejection before grading. The focused grading, consumer, and topology suite passed 48 tests after these changes. These tests do not execute the .NET receiver or database persistence. The cross-service deserialization and persistence checks below remain required before declaring full integration compliance. Stable event identity is now implemented as described in the follow-up update below; receiver persistence and ordering acceptance remain pending.

### HTTP Validation and Replay Identity Update (2026-10-03)

The following behavior is implemented in the local AI service and covered by Python regression tests. It does not establish deployed behavior or database integration acceptance.

**HTTP grading identities and scope**

- `/evaluate-single-question` requires nonempty, parseable UUIDs for `submission_id` and `question_id`. IDs are trimmed and normalized through UUID parsing, then passed onward as canonical lowercase strings.
- `/evaluate-submission-questions` validates the enclosing submission ID and each item's submission/question IDs. Every item's submission must match the enclosing submission after normalization. A mismatch is rejected rather than silently grading under a different submission identity.
- Invalid, missing, or empty grading identities and cross-submission items fail request validation with HTTP 422 before pipeline construction, retrieval, LLM calls or publication. Responses retain existing camelCase string-ID DTOs.
- Standalone rubric generation still permits the documented default `questionId=custom_q`, because the backend single-generation request does not supply a canonical question ID. This is a generated suggestion identity and must not be persisted as an assignment question identity.

**Teacher rubric normalization**

HTTP accepts both snake_case and camelCase method/checkpoint metadata. CamelCase `isMandatory: false` must remain false, and `methodId`, `methodName`, `isPrimary`, and `criteria` must survive normalization. Public rubric steps still support `stepNumber`, `description`, `solutionKey`, and `maxScore`. A 4/6 split at cap 10 remains 4/6. Scores are decimal-capable; zero earned score is distinct from a missing value.

**Generation caps**

An explicit generation cap of 0 is retained through batch orchestration, matching single generation. A missing/null internal batch item cap defaults to 1. This does not change grading validation: grading endpoints and worker question messages require a cap greater than 0. Consumers must not interpret a zero-cap generated rubric as permission to submit zero-cap grading requests.

**Stable event identity across replay**

For single-question grading completion/failure, submission grading completion/failure, and rubric batch completion, the handler derives `event_id` using UUIDv5. The namespace is the validated request `job_id` (or rubric `batch_job_id`); the name is the exact output routing key. Replaying the same logical request therefore retains the same event ID within that event family, and completion/failure have distinct IDs. IDs of entities and requests are never substituted or randomly replaced.

A deliberate new grading/generation operation, including regrade, must use a new job/batch job ID. Reusing a request ID with changed inputs can cause the backend to deduplicate the new output as an old result. UUIDv5 protects receiver deduplication after publish/ACK interruptions; it does not avoid repeated LLM calls or guarantee identical scores on replay. The receiver must persist the result and processed-event record atomically. Out-of-order completion versus failure remains a backend state-resolution concern. Rubric batch failure retains its existing contract without an `event_id`; do not add undocumented fields as a substitute for backend idempotency.

**Verification record and remaining evidence**

The focused grading, generator, transport, consumer and topology suite passed **60 tests** after this follow-up. The focused suite includes HTTP UUID rejection, submission scope validation, canonical ID normalization, teacher rubric camelCase metadata and 4/6 allocation, preservation of zero/decimal batch caps, and stable submission completion/failure event IDs across replay. Existing coverage verifies publisher bytes, refinement forwarding, generation session precedence, and worker UUID rejection.

These tests use local Python models and mocks. The real .NET DTO decode, relational persistence, concurrent duplicate delivery, OCR provider failures/confidence-zero response, and end-to-end HTTP receiver checks below remain acceptance requirements. Stable event IDs are not proof that those checks have passed. Draft publication/versioning and frontend behavior remain outside this AI-only implementation update.

### Required Acceptance Evidence

These checks are implementation requirements, not claims they have already passed:

1. Capture exact publisher bytes for submission completion/failure and rubric failure; deserialize through backend DTOs with `EssayGradingAiContract.JsonOptions`. Assert original nonempty IDs, score zero and nonzero, caps, review metadata, and nested step entries.
2. Run the same check for rubric completion and single-question events to prove camelCase remains compatible. Inspect JSON-string fields separately, not by recursively renaming their contents.
3. Confirm persistence with `HandleSubmissionGradingCompletedEventAsync`: correct attempt/question updated, review metadata retained, and duplicate event ID does not apply twice.
4. Test HTTP batch with only import ID, only assignment ID, and distinct IDs; verify no cross-filling. Test HTTP single/submission response envelopes against receiver DTOs.
5. Exercise teacher rubric 4/6 scores through HTTP and worker; high-similarity retrieval with `current_rubric`; session-only nondefault subject/grade; and fallback generation at a question cap of 10.
6. Exercise OCR failure, empty text, and confidence zero. Validate entity IDs before grading/publishing and assert invalid IDs cannot create random replacement identities.

Python model/handler-input tests alone cannot establish transport compliance. Required proof is producer serialization decoded by the real backend DTO, followed by persistence verification where stated.

## Common Rules

### Planned Contract: Persist Exam Draft Before Publish

**Implementation status: partially implemented (code review, 2026-10-02).** Save draft exists, but the complete flow with stable IDs through publication is not implemented. The current API behavior is described below; the target flow and requirements remain implementation work. This assessment is based on source inspection, not runtime or persistence-test verification.

Current behavior and integration limits:

| Area | Current backend behavior | Remaining contract requirement |
| :--- | :--- | :--- |
| Save API | `PUT /api/exam-imports/{jobId}/draft` is implemented, requires Teacher JWT and job ownership, and rejects published import jobs. | Verify repeated-save persistence, including MCQ options. |
| Persistence | Creates/updates a linked `Draft` assignment and questions; commits before returning IDs. Does not send publication notifications. Student exam routes require `Published`. | Preserve this behavior throughout the complete flow. |
| Question mapping | Save currently reuses the import question ID as the assignment question ID; source and canonical IDs normally match. | Maintain durable source-to-canonical resolution across all paths and normalize rubric references. |
| Publish | Reuses `job.AssignmentId` when present but constructs a new assignment object and new question/option IDs. If the assignment exists, the persistence branch skips Add without updating that existing assignment. | Load and update the tracked draft with its persisted questions/options; commit assignment status/settings, job status, and notification outbox together. |
| Rubric on repeated Save | Preserves a non-empty assignment rubric when import rubric is empty, but replaces it when a non-empty import rubric differs, without freshness comparison. | Preserve newer assignment-scoped rubric edits; invalidate only when relevant input changes. |
| Versioning | Save response returns fixed `contentVersion = 1`; rubric commands/completions have no version field or freshness check. | Persist/increment versions and reject stale AI results. |
| Import completion after Save | Job-scoped completion loads the linked assignment and copies the rubric to a matching question ID when a correction exists. No freshness check is performed. | Resolve scope/mapping and freshness before applying; do not overwrite newer teacher edits or official rubrics. |
| Official ingestion | Publish sends every non-empty rubric to AI with `isOfficial=true`. | Agree whether Publish explicitly confirms all rubrics or ingests only already-confirmed rubrics. |

Frontend can call Save and use its returned IDs for that persisted draft. Current Publish after Save must not be treated as a working end-to-end flow: its response may describe an in-memory published assignment while the stored assignment remains Draft, and ingestion may reference new question IDs that were not persisted. Refetch alone does not repair this inconsistency. Avoid repeated Save after assignment-scoped rubric edits until rubric preservation is fixed. Do not treat the constant `contentVersion` as a concurrency token or freshness guarantee.

### Verified Evidence and Fix Acceptance Criteria

Evidence refers to the current workspace source, not a released API version. The checks below are required verification for the fixes; they have not been executed as part of this documentation update.

| Finding | Source evidence | Required fix and observable acceptance check |
| :--- | :--- | :--- |
| Existing draft is not updated by Publish | `AssignmentService.Publish.cs`, `PublishExamAsync`: reuse ID, construct `new Assignment`, query existing assignment with `asNoTracking: true`, and only Add when missing. | Load the linked draft with tracking and questions/options. Update that entity. Save then Publish then reload from a fresh DbContext: same assignment/question/option IDs, persisted `Published` status and requested session/deadline/duration, no duplicate assignment. Repeated Publish returns that persisted assignment. |
| Publish ingestion uses newly generated IDs | Same method: `Guid.NewGuid()` for questions/options before `IngestOfficialRubricsOrThrowAsync`. | Build ingestion from persisted draft question identities. Capture AI requests and verify every question ID exists in the saved assignment. Ingest failure leaves database assignment Draft and emits no committed publication notification. |
| Save may overwrite assignment rubric | `SaveExamImportDraftAsync`: a differing non-empty `mq.Rubric` still replaces `existingQuestion.Rubric`. | Define assignment as the rubric source after first Save. A no-change Save preserves an assignment-scoped edited rubric even if import contains an older non-empty rubric. |
| Option removal/type conversion needs verification | Same method now updates existing option instances, removes absent options from the collection, and falls back to matching by `OrderIndex`; option processing only runs for MCQ. The EF relationship uses `DeleteBehavior.Restrict`. **Persistence failure has not been reproduced.** | Match by identity, explicitly persist removals, and clear active choices on MCQ-to-ESSAY conversion. Verify reorder/delete/type conversion using a relational database, not repository mocks alone. |
| Version is a placeholder | Same method: `ContentVersion: 1`; `GenerateRubricsBatchAsync` and `RubricBatchCompletedEventItem` omit versions; completion handler assigns rubric without version comparison. | Persist version, include it in both command and completion under an agreed message schema. Edit after queueing then deliver old completion: newer question/rubric remains unchanged. Retry/duplicate completion does not apply twice. |
| Import completion synchronizes without freshness | `HandleRubricBatchCompletedEventAsync`, job-scoped branch: loads linked assignment and assigns `draftQuestion.Rubric` using matching ID inside the correction-found branch. | Apply only fresh, authorized-scope results. Test completion after Save, after content edit, after teacher rubric edit, and for a missing correction/question. |
| Publish forces official flag | `IngestOfficialRubricsOrThrowAsync`: all non-empty rubrics selected, `IsOfficial: true`. | **Decision required before changing behavior:** either Publish explicitly confirms all included rubrics with a documented teacher-facing action, or only confirmed rubrics are ingested. Add a draft/unconfirmed-rubric case proving the selected policy. |

Unresolved implementation details are not current API guarantees: the persisted mapping representation, question-version storage, concurrency token/request shape, and versioned AI rollout remain to be specified with implementation. Do not invent an endpoint or message field beyond the documented existing API and explicitly marked target extensions.

### Backend Implementation Specification for Draft Publication

This section defines required target behavior, not additional implemented APIs. Use it with the evidence above when fixing backend. Existing grading APIs later in this document remain unchanged unless explicitly extended.

#### Data ownership and identity

- Before first Save, import artifacts plus persisted review corrections are the source for question content and rubric suggestions. After first Save, the linked assignment is the source for assignment-scoped rubric edits and official confirmation.
- Review edits change question inputs; Save synchronizes those inputs without replacing a newer assignment rubric with an import suggestion. A different JSON string is not proof that a rubric is newer.
- One import job links to one active draft/published assignment. Save, Publish, and retries reuse this link. Validate teacher ownership of both job and linked assignment, deletion state, and assignment status before mutation.
- A missing/deleted linked assignment must not silently create an unlinked replacement: either fail with a documented conflict or explicitly recover the link atomically under an agreed recovery policy. Current Save's missing-assignment branch creates a replacement without updating `job.AssignmentId`; this branch requires correction.
- Preserve question identity on edits/reordering and option identity on option edits/reordering. Resolve by stored source identity; do not fall back to matching question text or option order. If source IDs can collide across imports, the persistence design must provide an explicit mapping instead of assuming globally unique source IDs.
- Normalize `RubricDto.assignmentId` and `questionId` to the containing persisted entities. Keep `rubricId` stable when updating the same rubric; a local/generated suggestion ID alone is not evidence of persistence.

#### Save algorithm and state boundaries

1. Authenticate Teacher, load the owned job and its linked assignment with tracking, and validate allowed states. Target Save states are `ReviewRequired` and `Verified`; reject processing/failed/published jobs. This whitelist is a target requirement, not a current implemented check.
2. Load the merged persisted review snapshot. Detect conflicting concurrent changes using an agreed revision/concurrency mechanism. Save has no request body today; it cannot infer unsaved frontend edits or a client's expected revision.
3. Create the draft only when no assignment is linked. Otherwise update the existing draft. Never downgrade an existing `Published`/`Closed` assignment to `Draft`, even if job state is inconsistent.
4. Synchronize question inputs and options by identity. Decide explicitly how removed source questions are deleted or soft-deleted; no removed question may remain active in the saved exam. ESSAY must have no active choices. Do not detach required option relationships and assume EF will delete them automatically.
5. Compare old/new AI-relevant inputs before assignment. Increment the persisted question input version only on relevant changes. Reordering alone does not change AI input unless order is actually supplied as model context.
6. Preserve rubric data on no-change saves. On relevant input changes, retain any previous rubric only as historical/review data and prevent it from being treated as current official grading input. The chosen invalidation representation must be documented before implementation.
7. Persist assignment, questions/options, versions, job link and mapping in one transaction. Return the committed IDs/version. No student publication event, official ingestion, or regrading is triggered by Save.

#### Publish request and algorithm

Existing endpoint and request fields from `PublishExamRequest`:

```http
POST /api/exam-imports/{jobId}/publish
Content-Type: application/json
```

```json
{
  "sessionId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "deadline": "2026-10-10T10:00:00Z",
  "durationMinutes": 45,
  "examName": "Kiểm tra chương 1"
}
```

`sessionId` and `deadline` are required request values; `durationMinutes` is nullable and `examName` optional. Preserve current validation rules for publication settings and selected session. Do not copy the bodyless publish example in `frontend-api-contract.md` as the controller contract.

1. Require job `Verified`; for an already published job, return the persisted assignment only after verifying that the linked assignment is actually published. An inconsistent job/assignment state must not produce a successful idempotent response.
2. Load the linked draft with tracking and persisted questions/options. Publish that entity, preserving IDs and creation metadata. Do not construct a detached replacement using the same primary key.
3. Require the draft to match the current persisted review inputs. The implementation must either reject unsaved review changes or synchronize them through the same Save rules before publication; it must not publish a mixture of old draft data and newer import data. Document the selected policy and error behavior.
4. Preserve compatibility for Verified jobs with no saved assignment only if a draft is first persisted through the same identity rules. Alternatively require Save explicitly; this compatibility decision remains open and must be reflected in frontend flow before rollout.
5. Validate questions, total score and current rubrics. Apply publication settings to the tracked assignment. Build any AI ingestion requests using its persisted question IDs and current rubric inputs.
6. Preserve the existing requirement that required ingestion succeeds before publication success. Do not hold a database transaction open across AI retry delays. After ingestion, recheck the input revision before committing publication; if inputs changed while waiting, fail/retry rather than publish a different revision than was ingested.
7. Commit assignment `Published`, job `Published`/link and publication notification outbox atomically. Publish notifications only from committed outbox records. Return a DTO built from the entity actually persisted, not a separate in-memory assignment graph.
8. On AI failure, leave the persisted draft intact. On DB failure after ingestion, do not claim success; retries must use the same persisted IDs. Define version-aware ingest/upsert or compensation separately because AI and database do not share a transaction.

#### AI result freshness and teacher edits

- `contentVersion` covers question inputs. It does not by itself detect teacher rubric edits or distinguish two AI requests for unchanged question content.
- Persist request correlation with its input version and rubric revision (or another explicit generation guard). An AI completion is applicable only if scope, question existence, input version and the guard still match. Teacher edits/confirmation must advance or invalidate the guard; an older suggestion must not replace teacher-approved content.
- Define how overlapping generation requests are superseded. A new request for the same question must not let an older completion win merely because both share `contentVersion`.
- Check freshness and save the rubric under concurrency protection in the same transaction. A read-only version check followed by an unguarded update is insufficient.
- For job-scoped results arriving after Save, resolve canonical identity through backend persistence and compare the original request snapshot. If the original request has no usable freshness evidence, do not automatically overwrite an existing assignment rubric.
- Deleted questions, invalid scope, stale results and duplicates must have explicit handling. Log the reason and refetch/publish completion notifications only after committed changes. Do not silently invent questions to accommodate unknown AI IDs.
- Roll out added request/result version fields with a documented compatibility policy. No exact new field names, schema version or routing key beyond `contentVersion` are approved by this document; current workers cannot be assumed to support extensions.

#### Official rubric decision boundary

Save and AI generation never implicitly confirm a rubric. Publish currently forces `isOfficial=true` for every non-empty rubric; that behavior is not evidence of individual teacher confirmation. Before changing it, choose and document either explicit Publish confirmation of all included rubrics or ingestion of only previously confirmed rubrics. Also specify whether an unconfirmed/stale/missing essay rubric blocks Publish. Until that decision is made, do not claim this contract mandates one of those policies.

#### Required verification matrix

Use relational persistence tests and reload with a fresh DbContext for entity/transaction assertions. Repository mocks alone cannot prove tracking, FK deletion or durable state. AI client doubles may capture requests and simulate failures.

| Scenario | Required assertion |
| :--- | :--- |
| First Save, no-change second Save | One linked Draft assignment; same question/option IDs and versions; no publication notifications. |
| Save after assignment rubric edit with older non-empty import rubric | Teacher rubric remains current; no silent replacement. |
| Change content/score/context | Input version advances; old rubric cannot be used as current official input. |
| MCQ edit/reorder/delete and MCQ-to-ESSAY | Correct persisted choices; stable surviving IDs; no active choices for ESSAY; no tracking/FK errors. |
| Missing/deleted linked assignment or foreign teacher | No unlinked replacement, unauthorized mutation or accidental downgrade. |
| Save then Publish, followed by reload | Same assignment/question/option IDs; correct persisted settings/status; exactly one committed publication event per logical publication. |
| Repeated/concurrent Save or Publish | No duplicate assignment, lost rubric edit or false success; conflict/idempotency behavior documented. |
| AI fails during Publish | Draft and saved IDs remain; no committed student publication event. |
| Database commit fails after successful ingestion | No published success; retry uses persisted IDs and agreed ingestion idempotency. |
| Edit while AI generation/ingestion is running | Stale completion cannot overwrite or publish newer input. |
| Teacher edits/confirms rubric during generation | Older completion cannot replace the teacher revision, even when question content version is unchanged. |
| Two requests complete out of order; duplicate event | Supersession rule is respected; duplicates do not apply twice. |
| Import completion after Save, including missing correction | Mapping/freshness policy is respected; current draft is not blindly overwritten. |
| Student reads/starts draft vs published assignment | Draft access blocked; successful publication is visible using the persisted assignment. |

Delivery requirement: once fixes are implemented and these checks pass, update the current-behavior tables and the matching AI/frontend contracts together. Record actual API/schema decisions and verified results; do not leave target requirements labeled as implemented without evidence.

Target flow:

```text
Upload -> Import processing -> Review -> Save draft -> Generate/edit/save rubric -> Publish
                                         |                                  |
                              Persist assignment/questions          Reuse persisted IDs
                              Assignment status = Draft             Status = Published
```

`Save` is an operation, not a new assignment status. A saved draft remains `Draft`; publication changes it to `Published`. Import job states remain separate from assignment states; existing review/verification requirements still apply.

Implemented save endpoint (no request body):

```http
PUT /api/exam-imports/{jobId}/draft
```

Save uses the backend's persisted review/corrections for this teacher-owned job. Frontend must save pending question edits first. The backend creates or updates a linked draft assignment and returns its IDs only after committing the database transaction. Target guarantees: repeating Save must reuse that assignment and existing question IDs; added questions receive new IDs, while reordered or edited questions retain their IDs. Save must not modify an already published assignment. These guarantees require the remaining work listed above, including verification of repeated option updates.

Implemented response shape `200` (illustrative IDs; current Save normally returns equal source and canonical question IDs):

```json
{
  "jobId": "dddddddd-dddd-dddd-dddd-dddddddddddd",
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "status": "Draft",
  "savedAt": "2026-10-02T10:00:00Z",
  "questions": [
    {
      "sourceQuestionId": "11111111-2222-3333-4444-555555555555",
      "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      "orderIndex": 1,
      "contentVersion": 1
    }
  ]
}
```

Target ID mapping rules (not all implemented):

- `jobId` identifies the import process, not an assignment.
- `sourceQuestionId` identifies the question in the import/review result. Backend must persist its mapping to the canonical `AssignmentQuestion.QuestionId`; frontend must not map by array index or question text.
- `assignmentId` and canonical `questionId` identify persisted database entities. Frontend uses the save response for rubric generation/save, refetch, cache keys, and subsequent grading.
- Frontend may use local keys for unsaved UI items, but must not submit them as persisted assignment/question IDs.
- Publish updates the saved assignment and preserves its `assignmentId`, `questionId`, and existing option IDs. Any serialized rubric IDs/references must be normalized to these canonical IDs when saving the draft.

Target frontend requirements (apply after the corresponding backend guarantees are implemented):

- Before first save, use the existing `jobId`-based import/review contract. After save, use canonical assignment/question IDs for rubric operations; do not mix source question IDs with assignment question IDs.
- Provide Save draft and Publish actions. Track `saving`, `saved`, and unsaved changes in UI independently of assignment status.
- Reload drafts from backend. Treat realtime events as refetch triggers; durable database data remains the source of truth.
- After later review edits, save again before generating rubric or publishing. Backend must reject stale concurrent updates rather than silently overwrite a newer draft; the precise concurrency token and error payload require implementation agreement.

Target backend/AI requirements:

- Persist draft/questions and their source-ID mapping atomically. Saving a draft must not notify students or make it accessible through student assignment endpoints.
- Queue assignment-scoped AI work only after the draft is committed, using the transactional outbox where applicable. AI receives canonical IDs and echoes them unchanged.
- Target extension: carry `contentVersion` per question in rubric commands and completion results. Increment it when rubric-relevant input changes (question content, score, solution hints, or AI context). Backend applies results only when the version still matches and the question still exists; stale results must not overwrite newer content. This field is not part of the current implemented message contract.
- Keep `batchJobId`/request identity and event deduplication separate from question identity. A stable question ID alone does not make retries idempotent.
- Saving a draft does not mark its rubric official or trigger official knowledge-base ingestion. Existing explicit official-rubric confirmation/publication rules still apply.
- Preserve publish validation and student-notification behavior. If official-rubric ingestion fails, retain the saved draft and return a publish failure; do not report it as published.

Migration boundary: existing `jobId`-scoped rubric jobs may still complete after the first save. Backend must resolve their source IDs through the persisted mapping and check freshness before copying results to assignment questions. Until this mapping and freshness handling are implemented, avoid running job-scoped and assignment-scoped generation concurrently for the same question.

See [AI integration draft identity contract](../docs/ai-services-integration-contract.md#planned-contract-persisted-draft-and-canonical-question-identity) for the matching worker rules.

Authentication:

- Rubric and essay-grading routes are teacher-owned features. Frontend must send teacher JWT for these calls.
- `api/teacher/grading/*` is `[Authorize(Roles = RoleNames.Teacher)]`.
- `api/v1/essay_grading/*`, `api/v1/rubrics/*`, `api/v1/content_processing/ocr-student-answer`, and `api/v1/submissions/submit` (all in `EssayGradingController`) are strictly protected with `[Authorize(Roles = RoleNames.Teacher)]`.
- Always send `Authorization: Bearer <accessToken>`.

Content type:

- Request: `application/json`
- Response: `application/json`

ID format:

- All IDs are UUID/GUID strings.
- Date/time values are ISO-8601 UTC unless otherwise stated.

Score format:

- Scores are decimals.
- Frontend should round display only; backend stores decimal values.

Route variants:

- New route variants are under `/api/v1/...`.
- Legacy variants without `/v1` currently exist and map to the same handlers.
- Frontend should prefer `/api/v1/...` for new work.

Error shape:

- Validation and domain errors are returned by the global exception middleware.
- Expected statuses include `400`, `401`, `403`, `404`, `409`, `413`, `503`.
- For AI service/transient failures, frontend should show retryable error messaging.

## Data Models

### SessionInfoDto

```json
{
  "className": "10A1",
  "gradeLevel": "10",
  "subject": "Toán",
  "chapterTitle": "Hàm số bậc hai",
  "lessonTitle": "Phương trình bậc hai",
  "learningObjectives": "Giải phương trình bậc hai và phân tích nghiệm"
}
```

Fields are optional. For best AI quality, send `subject`, `gradeLevel`, and `lessonTitle` when available.

### RubricStepDto

```json
{
  "stepNumber": 1,
  "description": "Xác định phương trình cần giải",
  "maxScore": 2.0,
  "solutionKey": "x^2 - 1 = 0",
  "criteria": "Viết đúng dạng phương trình"
}
```

### RubricMethodDto

```json
{
  "methodId": "factorization",
  "methodName": "Phân tích nhân tử",
  "isPrimary": true,
  "steps": []
}
```

### RubricDto

```json
{
  "rubricId": "00000000-0000-0000-0000-000000000000",
  "assignmentId": "00000000-0000-0000-0000-000000000000",
  "questionId": "00000000-0000-0000-0000-000000000000",
  "isOfficial": false,
  "sessionInfo": {},
  "steps": [],
  "totalScore": 10.0,
  "updatedAt": "2026-10-01T10:00:00Z",
  "coreConcept": "Giải phương trình bậc hai đơn giản",
  "finalAnswer": "x = -1 hoặc x = 1",
  "strategySteps": ["Chuyển vế", "Phân tích nhân tử", "Kết luận nghiệm"],
  "commonPitfalls": ["Quên nghiệm âm", "Sai dấu"],
  "methods": []
}
```

`steps` is the normalized main method used by UI and grading. `methods` may contain alternate solution methods generated by AI.

## Flow 1: Generate One Rubric

Use when teacher opens one essay question and asks AI to suggest a rubric/barem.

Endpoint:

```http
POST /api/v1/essay_grading/generate-rubric
```

Legacy:

```http
POST /api/essay-grading/generate-rubric
```

Request:

```json
{
  "questionContent": "Giải phương trình x^2 - 1 = 0",
  "maxScore": 10,
  "sessionInfo": {
    "gradeLevel": "10",
    "subject": "Toán",
    "lessonTitle": "Phương trình bậc hai"
  },
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "teacherFeedback": "Chia nhỏ theo từng bước biến đổi",
  "currentRubric": null,
  "rawSolution": "x^2 - 1 = (x-1)(x+1) = 0 nên x = 1 hoặc x = -1",
  "existingSolutionKey": null
}
```

Request fields:

- `questionContent` required.
- `maxScore` required. If `0`, service may fallback to `10`.
- `sessionInfo` optional but recommended.
- `assignmentId`, `questionId` optional for context and later save mapping.
- `teacherFeedback` optional refinement instruction.
- `currentRubric` optional object for regenerate/improve.
- `rawSolution`, `existingSolutionKey` optional solution hints.

Response `200`:

```json
{
  "rubricId": "8f6e7a9a-22c0-4c74-a41a-5ec9e8d45d22",
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "isOfficial": false,
  "sessionInfo": {
    "gradeLevel": "10",
    "subject": "Toán",
    "lessonTitle": "Phương trình bậc hai"
  },
  "steps": [
    {
      "stepNumber": 1,
      "description": "Phân tích x^2 - 1 thành (x - 1)(x + 1)",
      "maxScore": 4,
      "solutionKey": "(x - 1)(x + 1)",
      "criteria": "Phân tích đúng hằng đẳng thức hiệu hai bình phương"
    },
    {
      "stepNumber": 2,
      "description": "Suy ra hai nghiệm",
      "maxScore": 6,
      "solutionKey": "x = 1 hoặc x = -1",
      "criteria": "Kết luận đủ cả hai nghiệm"
    }
  ],
  "totalScore": 10,
  "updatedAt": "2026-10-01T10:00:00Z",
  "coreConcept": "Hiệu hai bình phương",
  "finalAnswer": "x = -1 hoặc x = 1",
  "strategySteps": [
    "Nhận diện hiệu hai bình phương",
    "Phân tích nhân tử",
    "Kết luận nghiệm"
  ],
  "commonPitfalls": ["Chỉ ghi một nghiệm", "Sai dấu nghiệm"],
  "methods": []
}
```

Frontend behavior:

- Display returned rubric as draft.
- Teacher may edit locally, then call Save Rubric.
- `isOfficial=false` until teacher confirms official rubric.

AI service HTTP called by backend:

```http
POST {AiService:BaseUrl}/api/v1/essay-grading/generate-rubric
```

AI request uses snake_case:

```json
{
  "question_content": "Giải phương trình x^2 - 1 = 0",
  "max_score": 10,
  "session_info": {
    "subject": "Toán",
    "gradeLevel": 10,
    "grade_level": 10,
    "lessonTitle": "Phương trình bậc hai"
  },
  "teacher_feedback": "Chia nhỏ theo từng bước biến đổi",
  "current_rubric": null,
  "raw_solution": "...",
  "existing_solution_key": null
}
```

## Flow 2: Save/Update Rubric

Use after teacher accepts or edits generated rubric.

Create endpoint:

```http
POST /api/v1/rubrics
```

Update endpoint:

```http
PUT /api/v1/rubrics/{rubricId}
```

Request:

```json
{
  "rubricId": null,
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "isOfficial": false,
  "sessionInfo": {
    "gradeLevel": "10",
    "subject": "Toán"
  },
  "steps": [
    {
      "stepNumber": 1,
      "description": "Phân tích nhân tử",
      "maxScore": 4,
      "solutionKey": "(x - 1)(x + 1)",
      "criteria": "Đúng hằng đẳng thức"
    }
  ],
  "coreConcept": "Hiệu hai bình phương",
  "finalAnswer": "x = -1 hoặc x = 1",
  "strategySteps": ["Phân tích nhân tử"],
  "commonPitfalls": ["Thiếu nghiệm âm"],
  "methods": []
}
```

Response `200`: `RubricDto`.

Persistence and validation (current implementation):

- Backend serializes `RubricDto` into `AssignmentQuestion.Rubric`; successful save returns the canonical persisted `rubricId` and question ID. There is no independent rubric table.
- Create uses `rubricId: null`. If the selected question already contains a rubric, creation returns 409; refetch and update the existing ID.
- PUT injects the route ID into the save input. That ID must match the rubric already stored on the selected question, otherwise 404. A generated/local ID is not an update target.
- The question must be an active ESSAY question belonging to the assignment. Omit `questionId` only when exactly one active question exists; the response resolves its canonical ID. Unknown question or ambiguous omission returns 400.
- Primary `steps` and each supplied alternate method's steps must be non-empty, have unique positive step numbers, non-empty descriptions, non-negative decimal scores and a positive total. When question score is positive, each method/primary total must equal that score exactly. Display rounding must not alter payload scores.
- `sessionInfo`, solution/criteria, methods, `coreConcept`, `finalAnswer`, `strategySteps` and `commonPitfalls` are retained in the saved DTO.
- Every save sets `isOfficial=false`, even if the body says true or the previous rubric was official. An update preserves the persisted ID and requires confirmation again. Save does not ingest to AI or queue regrade.
- Missing assignment/update target returns 404; wrong ownership returns 403; malformed stored rubric JSON returns 503. Keep dirty state on all failed saves.

## Flow 3: Get Rubric

By rubric ID:

```http
GET /api/v1/rubrics/{rubricId}
```

By assignment/question:

```http
GET /api/v1/rubrics?assignmentId={assignmentId}&questionId={questionId}
```

Response `200`: `RubricDto`.

Response `404`: no rubric found in the requested scope. By-ID lookup resolves the exact JSON `rubricId` across active assignments, including drafts; it does not interpret that ID as an assignment ID.

- By assignment/question, an absent assignment or rubric returns 404. Omit question ID only for a single-question assignment; an ambiguous multi-question lookup may return 404 rather than selecting an arbitrary question.
- A found assignment is checked for teacher ownership before returning its rubric. 403 is an access failure.
- Invalid stored rubric JSON in assignment/question lookup is a 503 data/service failure, not rubric absence. The by-ID candidate lookup skips JSON it cannot identify, so 404 from that route does not establish overall storage integrity.
- Controller absence responses contain a message, not `RubricDto`. Never put a 404 body into the rubric cache.

Frontend behavior:

- Prefer querying by assignment/question in grading screens.
- If no rubric exists, offer generate-rubric action.

## Flow 4: Confirm Official Rubric and Optional Regrade

Use when teacher locks a rubric as official. Official rubric is used for grading and is ingested into AI knowledge base where applicable.

Endpoint:

```http
POST /api/v1/rubrics/{rubricId}/confirm-and-regrade
```

Request:

```json
{
  "applyRegrade": true
}
```

Response `200`:

```json
{
  "rubricId": "8f6e7a9a-22c0-4c74-a41a-5ec9e8d45d22",
  "isOfficial": true,
  "regradeTriggered": true,
  "batchJobId": "cccccccc-cccc-cccc-cccc-cccccccccccc",
  "message": "Rubric confirmed and regrading started."
}
```

Behavior:

- Both values first locate the persisted rubric, authorize the teacher, and await official-rubric ingestion with the canonical question ID and `AssignmentQuestion.Content` as `RawProblem`.
- If ingestion returns false, the service returns 503 and retains the existing saved draft without setting official. Transport exceptions can produce their own mapped/unmapped errors; not every AI error is guaranteed to be 503.
- After successful ingestion, backend saves `isOfficial=true`. With `applyRegrade=false`, response has `regradeTriggered=false` and `batchJobId=null`.
- With `applyRegrade=true`, backend then delegates queueing to the teacher batch implementation (Flow 10), returning its polling operation ID as `batchJobId`. A zero-work operation may already be COMPLETED; `regradeTriggered=true` records the requested action, not a guarantee that submissions were queued.
- Refetch rubric after confirmation. Refetch grading again after the polling operation becomes terminal; rubric refetch alone does not reconcile new AI suggestions.

Failure/retry boundaries:

| Failure point | Durable/backend state | Required retry behavior |
| :--- | :--- | :--- |
| Missing persisted rubric / ownership | No confirmation applied; 404 / 403 | Resolve persisted identity or access. |
| Ingestion returns false | Draft remains saved and unconfirmed; 503 | Retry confirmation using the same saved ID. |
| AI succeeds but database save fails | AI may already contain the official input; DB outcome must be reconciled | Refetch rubric; external ingestion and DB commit are not atomic. |
| Regrade queueing fails after official save | Rubric may already be official even though the request fails | Refetch rubric/grading; retry the intended regrade explicitly. Do not create another rubric. |
| Repeated successful confirm/regrade | Same rubric can be ingested again and another grading operation can be queued | Disable duplicate actions; no HTTP idempotency key is guaranteed for this operation. |

### AI Service Internal API: Ingest Official Rubric

When Backend confirms an official rubric (`isOfficial=true`), Backend calls AI Service to chunk & embed the rubric into pgvector Knowledge Base:

Endpoint:

```http
POST {AiService:BaseUrl}/api/v1/essay-grading/ingest-official-rubric
```

Request (accepts snake_case or camelCase):

```json
{
  "question_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "raw_problem": "Giải phương trình x^2 - 1 = 0",
  "official_solution": "x = 1 hoặc x = -1",
  "subject": "Toán",
  "grade": 10,
  "topic": "Hàm số bậc hai",
  "sub_topic": "Phương trình bậc hai",
  "is_official": true,
  "rubric": {
    "core_concept": "Hiệu hai bình phương",
    "final_answer": "x = -1 hoặc x = 1",
    "strategy_steps": ["Phân tích nhân tử"],
    "common_pitfalls": ["Thiếu nghiệm âm"],
    "methods": [
      {
        "method_id": "M01",
        "method_name": "Cách giải chính",
        "is_primary": true,
        "checkpoints": [
          {
            "step_order": 1,
            "name": "Phân tích nhân tử",
            "expected_outcome": "(x - 1)(x + 1) = 0",
            "is_mandatory": true,
            "max_score": 4
          }
        ]
      }
    ]
  }
}
```

Response `200`:

```json
{
  "status": "success",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "isOfficial": true,
  "insertedChunks": 2,
  "message": "Successfully indexed 2 chunks into pgvector knowledge base."
}
```

If `is_official=false`, AI Service safely skips knowledge base indexing to prevent pollution:

```json
{
  "status": "ignored",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "isOfficial": false,
  "insertedChunks": 0,
  "message": "Rubric is not official (is_official=false). Knowledge base unchanged."
}
```

Frontend behavior:

- If `regradeTriggered=true`, start polling batch job status with `batchJobId`:

```http
GET /api/v1/essay_grading/batch-grade-job/{batchJobId}
```

- Current backend stores this batch job status in process memory. If the backend restarts or traffic goes to another instance, polling can return `404` even though queued grading messages may still be processed. Treat this polling status as a UI helper, not the source of truth.
- The source of truth remains the assignment/attempt grading data after refetch.

## Flow 5: Generate Rubrics Batch

Use when teacher wants rubrics generated for multiple essay questions after exam import or after assignment publish.

### 1. Frontend -> Backend Public Route

Endpoint:

```http
POST /api/v1/rubrics/generate-batch
```

Legacy:

```http
POST /api/rubrics/generate-batch
```

Request (by import job or assignment):

```json
{
  "jobId": "dddddddd-dddd-dddd-dddd-dddddddddddd",
  "assignmentId": null,
  "questionIds": ["bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"]
}
```

Response `202 Accepted`:

```json
{
  "batchJobId": "ffffffff-ffff-ffff-ffff-ffffffffffff",
  "jobId": "dddddddd-dddd-dddd-dddd-dddddddddddd",
  "assignmentId": null,
  "totalQuestions": 1,
  "status": "QUEUED",
  "message": "Queued 1 essay question for rubric generation."
}
```

### 2. Backend -> AI Service Internal Route (Direct Synchronous HTTP Variant)

Endpoint:

```http
POST {AiService:BaseUrl}/api/v1/essay-grading/generate-rubrics-batch
```

(Also accessible via alias `/api/v1/essay_grading/generate-rubrics-batch`).

Request payload (must pass `questions` list with problem details):

```json
{
  "assignment_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "job_id": "dddddddd-dddd-dddd-dddd-dddddddddddd",
  "questions": [
    {
      "question_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      "raw_problem": "Giải phương trình x^2 - 1 = 0",
      "max_score": 10,
      "subject": "Toán",
      "grade": 10,
      "topic": "Hàm số bậc hai"
    }
  ]
}
```

Response `200 OK`:

```json
{
  "status": "success",
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "jobId": "dddddddd-dddd-dddd-dddd-dddddddddddd",
  "totalGenerated": 1,
  "rubrics": []
}
```

Frontend behavior:

- Show queued/progress state.
- Current API has no dedicated HTTP polling endpoint for rubric batch status.
- Backend publishes realtime event `RubricBatchCompleted` over SignalR after AI completion is processed.
- The SignalR payload is the raw completion event from AI/RabbitMQ. Use it as a trigger only.
- After receiving `RubricBatchCompleted`, frontend should refetch review questions or assignment questions/rubrics from backend. Backend persists the normalized `RubricDto` shape before publishing the realtime event.

Internal RabbitMQ outbox command:

- Outbox event type: `RubricBatchGenerateRequested`
- Command exchange: `RabbitMq:CommandExchangeName`
- Routing key: `rubric.generate.batch`

Command payload:

```json
{
  "batchJobId": "ffffffff-ffff-ffff-ffff-ffffffffffff",
  "jobId": "dddddddd-dddd-dddd-dddd-dddddddddddd",
  "assignmentId": null,
  "questions": [
    {
      "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      "questionContent": "Giải phương trình x^2 - 1 = 0",
      "maxScore": 10,
      "currentRubric": null
    }
  ],
  "subject": "Toán",
  "grade": 10,
  "topic": "Đề kiểm tra chương 1",
  "requestedAt": "2026-10-01T10:00:00Z"
}
```

The backend creates this payload dynamically. Field names above reflect current anonymous object serialization.

AI service completion event:

- Exchange: command/event exchange depending on AI service topology.
- Routing key accepted by backend: `rubric.generate.batch.completed`
- Backend consumer: `EssayGradingRabbitMqConsumer`
- Backend handler: `HandleRubricBatchCompletedEventAsync`

Completion payload:

```json
{
  "eventId": "11111111-1111-1111-1111-111111111111",
  "batchJobId": "ffffffff-ffff-ffff-ffff-ffffffffffff",
  "jobId": "dddddddd-dddd-dddd-dddd-dddddddddddd",
  "assignmentId": null,
  "status": "COMPLETED",
  "totalCount": 12,
  "successCount": 12,
  "rubrics": [
    {
      "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      "rubricId": "8f6e7a9a-22c0-4c74-a41a-5ec9e8d45d22",
      "isOfficial": false,
      "coreConcept": "Hiệu hai bình phương",
      "finalAnswer": "x = -1 hoặc x = 1",
      "strategySteps": ["Phân tích nhân tử"],
      "commonPitfalls": ["Thiếu nghiệm âm"],
      "methods": [
        {
          "methodId": "factorization",
          "methodName": "Phân tích nhân tử",
          "isPrimary": true,
          "checkpoints": [
            {
              "stepOrder": 1,
              "name": "Phân tích",
              "expectedOutcome": "(x - 1)(x + 1)",
              "isMandatory": true,
              "relativeWeight": 0.4,
              "maxScore": 4,
              "criteria": "Đúng hằng đẳng thức",
              "solutionKey": "(x - 1)(x + 1)",
              "description": "Phân tích hiệu hai bình phương"
            }
          ]
        }
      ]
    }
  ]
}
```

AI service failure event (`BatchRubricGenerationFailed` schema):

- Routing key: `rubric.generate.batch.failed`
- Backend consumer: `EssayGradingRabbitMqConsumer`

Failure payload:

```json
{
  "batch_job_id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
  "job_id": "dddddddd-dddd-dddd-dddd-dddddddddddd",
  "assignment_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "status": "FAILED",
  "error_code": "RUBRIC_GENERATION_TIMEOUT",
  "error_message": "Batch rubric generation failed: LLM provider timeout",
  "created_at": "2026-10-01T10:00:00Z"
}
```

Backend behavior on completion:

- Deduplicates by `eventId` using `ProcessedEvent`.
- For assignment scope: conditionally writes normalized output into `AssignmentQuestion.Rubric` only when the generation guard below still matches; preserves an existing canonical rubric ID.
- For import scope: conditionally writes into `ExamImportQuestionCorrection.Rubric`. A linked assignment question is initialized only if its rubric is empty; an existing assignment rubric is retained.
- Normalizes AI `methods[].checkpoints[]` into backend `RubricDto.steps` and `RubricDto.methods[].steps` before saving.
- Publishes realtime event `RubricBatchCompleted` via app hub. The realtime payload is still the raw `RubricBatchCompletedEvent`, so frontend should refetch normalized rubric data.

### Batch Generation Validation, Persistence Guard and Failure

- Send exactly one valid scope: `jobId` or `assignmentId`. Both scopes, neither, malformed IDs and malformed question IDs return 400. Empty `questionIds` selects all eligible essay questions; valid IDs outside the scope simply select no matching question.
- Non-empty work returns HTTP 202 with `status=QUEUED`; zero matching questions still returns HTTP 202, but its body has `totalQuestions=0` and `status=COMPLETED`. Do not wait for an AI event for zero work.
- Queueing stores the outgoing command and a backend-only `RubricGenerationSnapshot` audit record in the existing outbox. The audit row has `Published` status and is not dispatched to AI. It records batch correlation, selected scope, and each question's content, score and rubric JSON. Import questions lacking a correction are initialized as corrections when queued.
- Completion requires matching scope and a question snapshot whose content, score and rubric JSON still equal current data. Changed inputs, saved/confirmed rubric edits, missing questions or missing guards prevent application. Generated output is unconfirmed regardless of the AI `isOfficial` field.
- A processed completion still emits raw `RubricBatchCompleted` as an invalidation signal even when output was skipped. AI success counts describe worker output, not the number of backend writes. Refetch to learn the durable result.
- Pre-rollout requests without a guard cannot overwrite current rubrics. Refetch and explicitly generate again if needed. Retain snapshot outbox records until their operations have finished.
- This guard is not full content-version/revision enforcement: it does not version lesson/context inputs, detect every concurrent edit, or invalidate an existing official rubric whenever draft inputs change. Those requirements remain planned above.
- Rubric failure broadcasts only `RubricBatchCompleted` with `status=FAILED`, `batchJobId`, optional import/assignment IDs and error details. It does not write a polling job or guarantee `eventId` deduplication. Preserve existing content and offer retry; no rubric-batch polling endpoint is guaranteed.

## Flow 5B: Student Answer OCR & Step Segmentation

Use to extract text and structured lines from a handwritten answer image before grading. Backend source now supports a Student route scoped to a persisted attachment and a separate Teacher route for generic OCR. Deployment and frontend integration remain to be verified.

### Student -> Backend: persisted attachment OCR

```http
POST /api/student/attempts/{attemptId}/questions/{questionId}/files/{attachmentId}/ocr
Authorization: Bearer <Student JWT>
```

No request body. Obtain `attachmentId` from the successful image upload response; never use a browser preview URL as a persisted attachment identity.

1. Upload the image using multipart `POST /api/student/attempts/{attemptId}/answers/{questionId}/files`.
2. Call the scoped OCR route for that saved attachment.
3. Review/insert actual OCR text and save `answerText` using `PUT /api/student/attempts/{attemptId}/answers/{questionId}`. Await a successful save before submission if that text is the intended answer.
4. Reconcile the saved answer/attachment after reload. OCR success alone does not save text or submit the attempt.

The service verifies Student ownership, an in-progress and unexpired attempt, an essay question in that attempt, and a non-deleted image attachment on that answer. It signs the stored object URL internally; arbitrary URLs/base64 are not accepted by this Student endpoint.

| Status | Meaning |
| :--- | :--- |
| 200 | Actual OCR text and optional steps returned; answer text is not automatically saved. |
| 400 | Attempt is closed/expired, question is invalid/non-essay, or attachment is not an image. |
| 401 / 403 | Missing authentication, wrong role, or another student's attempt. |
| 404 | Attempt or saved attachment not found. |
| 503 | OCR unavailable or empty raw OCR text. |

Response uses `OcrProcessResultDto`: `extractedText`, `studentSteps`, `confidence`. Each step contains `stepNumber`, `text`, and nullable `formulaLatex`. Keep zero confidence; do not replace it with a successful default. No failure may produce fabricated steps or a success notification.

### Teacher -> Backend: generic OCR

```http
POST /api/v1/content_processing/ocr-student-answer
```

Public alias: `POST /api/content-processing/ocr-student-answer`. As of the frontend reconciliation on 2026-10-06, the generic Teacher adapter calls `/api/v1/content_processing/ocr-student-answer` directly. The undeclared initial route and its 404 fallback have been removed. A Student JWT cannot use this Teacher-only endpoint; active student OCR uses the scoped persisted-attachment route.

Public request uses backend DTO fields:

```json
{
  "imageUrl": null,
  "base64Data": "data:image/png;base64,...",
  "fileName": "student_solution.png"
}
```

Public response is `{extractedText, studentSteps, confidence}`. Each public step contains `stepNumber`, `text`, and nullable `formulaLatex`. This differs from the internal AI response below; backend maps between the two schemas. Public HTTP errors must remain errors.

### Backend -> AI Service Internal Route:

```http
POST {AiService:BaseUrl}/api/v1/essay-grading/ocr-student-answer
```

Internal AI request (accepts `image_url` or `image_base64`; do not send this DTO directly to the public backend route):

```json
{
  "image_url": "https://s3.amazonaws.com/bucket/student_solution.png",
  "image_base64": null,
  "question_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
}
```

Internal AI response `200`:

```json
{
  "status": "success",
  "rawText": "x^2 - 1 = 0\n(x-1)(x+1) = 0\nx = 1 hoặc x = -1",
  "latexContent": null,
  "confidence": 0.95,
  "studentSteps": [
    {
      "stepIndex": 1,
      "rawText": "x^2 - 1 = 0",
      "latexContent": null,
      "confidence": 0.95
    },
    {
      "stepIndex": 2,
      "rawText": "(x-1)(x+1) = 0",
      "latexContent": null,
      "confidence": 0.95
    },
    {
      "stepIndex": 3,
      "rawText": "x = 1 hoặc x = -1",
      "latexContent": null,
      "confidence": 0.95
    }
  ]
}
```

Note: AI response sets `latexContent` to extracted text only when it contains `$` delimiters; otherwise it returns `null`. OCR failure or empty extracted text returns an error, never successful placeholder work.

### OCR source findings and required corrections (2026-10-04)

Source inspection found the following unresolved behavior. These findings are not claims that the corrections have been implemented:

- `StudentEssayAnswerBox.tsx` catches OCR request errors, inserts four hard-coded solution steps, and displays a success message. This fabricates work unrelated to the uploaded image. Remove the simulated fallback; retain the image and existing answer, show the actual failure, and allow retry. A 401/403/404, provider failure, or malformed/empty OCR response must never become successful extraction.
- The inspected student component calls the Teacher-only OCR controller. Backend now implements the scoped Student attachment OCR route above; frontend must integrate it. The generic controller remains Teacher-only. Source implementation does not establish deployed availability.
- Selecting an image currently stores it in local component state without updating the answer. Successful OCR also stays local until the explicit insert action calls `onChange`. An image preview or OCR success message does not establish durable answer persistence. Before submission, persist the intended text or attachment through the student answer workflow; if insertion remains explicit, clearly require it before treating OCR text as submitted work.
- Preserve actual extracted text and optional formulas when applying OCR. Do not append literal `(undefined)` or duplicate a formula already present in the text. Clear obsolete OCR results when another image is selected and ignore responses for an obsolete image/question.
- Backend source now propagates OCR failures in teacher single-question, submission, batch and freeform evaluation. Single/submission/batch use both genuine text and saved image attachments, ignore the legacy missing-answer placeholder, and reject empty raw OCR text before grading. Generic OCR rejects empty recognition. Failed extraction returns an availability error; genuinely blank answers are rejected with HTTP 400 before grading or queueing.

Runtime evidence limit: the inspected logs for the affected run contained no OCR requests. The latest affected answer was stored as `(Học sinh chưa nhập bài làm)` and both single/batch grading returned zero. This proves the grader received missing-answer content; it does not prove a Mathpix/provider failure or establish which upload action the student performed. The frontend fallback and authorization mismatch are source findings.

Pending runtime/frontend acceptance verification after deploying these source changes: use a Student JWT and a real handwritten image, check the public OCR response and the persisted answer/attachment after reload, then compare single and batch grading inputs. Exercise 403, provider failure, empty OCR, confidence zero, image replacement during OCR, and submission before insertion. Failures must retain recovery content without fabricated steps, false success, or a grading result produced from failed extraction.

## Flow 6: Grade One Essay Question From Freeform Payload

Use for direct AI evaluation UI when frontend has question/student answer data and wants a synchronous result.

### Frontend -> Backend Public Route:

```http
POST /api/v1/essay_grading/evaluate-single-question
```

Legacy:

```http
POST /api/essay-grading/evaluate-single-question
```

Request:

```json
{
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "questionContent": "Giải phương trình x^2 - 1 = 0",
  "studentAnswerText": "x^2 - 1 = 0 => x = 1",
  "studentSteps": ["x^2 - 1 = 0", "x = 1"],
  "rubric": null,
  "sessionInfo": {
    "gradeLevel": "10",
    "subject": "Toán"
  },
  "maxScore": 10,
  "imageUrl": null,
  "imageBase64": null
}
```

Behavior:

- If `imageUrl` or `imageBase64` is provided, backend first calls OCR AI endpoint and uses extracted steps/text.
- If `rubric` is null, backend tries to load saved rubric by `assignmentId` and `questionId`.
- If no saved rubric exists, backend may generate a fallback rubric and returns `hasOfficialRubric=false` with warning.
- Backend may persist AI suggestion to `StudentAnswer` if it can resolve attempt/answer context.

Response `200`:

```json
{
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "score": 6,
  "maxScore": 10,
  "hasOfficialRubric": true,
  "warning": null,
  "detectedAlternativeMethod": false,
  "generalFeedback": "Bài làm đúng hướng nhưng thiếu nghiệm x = -1.",
  "stepResults": [
    {
      "stepNumber": 1,
      "description": "Phân tích nhân tử",
      "maxScore": 4,
      "awardedScore": 4,
      "status": "passed",
      "feedback": "Đúng bước biến đổi",
      "consequentialError": false,
      "isFirstMeaningfulError": false
    },
    {
      "stepNumber": 2,
      "description": "Kết luận nghiệm",
      "maxScore": 6,
      "awardedScore": 2,
      "status": "partial",
      "feedback": "Thiếu nghiệm âm",
      "consequentialError": false,
      "isFirstMeaningfulError": true
    }
  ]
}
```

AI service HTTP called by backend:

```http
POST {AiService:BaseUrl}/api/v1/essay-grading/grade-single-question
```

Fallback endpoint tried when needed:

```http
POST {AiService:BaseUrl}/api/v1/essay-grading/evaluate-single-question
```

AI request:

```json
{
  "submission_id": "attempt-or-submission-id",
  "question_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "raw_problem": "Giải phương trình x^2 - 1 = 0",
  "max_score": 10,
  "student_answer_text": "x^2 - 1 = 0 => x = 1",
  "student_steps": ["x^2 - 1 = 0", "x = 1"],
  "reference_method": {}
}
```

Current persistence boundary for Flow 6:

- This freeform evaluator returns an AI assessment only. Assignment/question references can resolve a rubric and maximum score; they do not select a student's attempt for mutation.
- Use Flow 7 for an existing attempt/question. An inline rubric is caller-supplied evaluation input, not evidence that a backend rubric has been confirmed or saved.
- OCR/AI availability errors must remain distinguishable from a legitimate zero score. This call does not confirm grades or finalize an attempt.

## Flow 7: Grade One Existing Attempt Question

Use in teacher grading screen when backend already has attempt, question, student answer, attachments, rubric, subject, and grade.

Endpoint:

```http
POST /api/teacher/grading/attempts/{attemptId}/questions/{questionId}/evaluate-ai
```

Request body: none.

Response `200`:

```json
{
  "attemptId": "99999999-9999-9999-9999-999999999999",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "suggestedScore": 6,
  "maxPossibleScore": 10,
  "reviewStatus": "needs_review",
  "detectedMethodName": "Phân tích nhân tử",
  "stepEvaluations": [
    {
      "stepIndex": 1,
      "matchedKeyStepId": "step-1",
      "status": "passed",
      "isFirstMeaningfulError": false,
      "consequentialError": false,
      "deduction": 0,
      "feedback": "Đúng",
      "verifierType": "symbolic",
      "evidence": "Matched factorization",
      "confidence": 0.95
    }
  ],
  "teacherReviewReasons": ["Thiếu nghiệm âm"]
}
```

Backend behavior:

- Loads attempt, assignment, question, answer, rubric.
- Calls AI HTTP single-question grading.
- Saves `StudentAnswer.AiSuggestedScore`, `AiFeedbackJson`, and `GradingStatus`.
- Does not automatically finalize teacher grade. Teacher should confirm/override.

Current persistence boundary for Flow 7:

- Stores `AiSuggestedScore` and `AiFeedbackJson` on the requested attempt/question. Updates answer content where the existing workflow performs OCR reconciliation.
- New/unconfirmed answers use `AI_SUGGESTED`. An existing `TEACHER_CONFIRMED` answer retains its teacher grading status and official score/feedback while receiving a newer AI suggestion.
- The owning teacher must explicitly call Flow 8 to accept/override a suggestion. AI completion does not finalize the attempt.

## Flow 8: Confirm One AI Grade

Endpoint:

```http
PUT /api/teacher/grading/attempts/{attemptId}/questions/{questionId}/confirm
```

Request:

```json
{
  "finalScore": 6,
  "feedbackComment": "Thiếu nghiệm x = -1",
  "gradedBy": "teacher"
}
```

Response `200`: `StudentSavedAnswerDto`.

Behavior:

- Writes teacher-final score and feedback.
- Sets grading state for that answer.

Confirmation behavior:

- Validates owning-class access and question membership; `finalScore` must be within `[0, question.Score]`, otherwise 400 with `code=INVALID_SCORE`.
- Writes final `Score` and `Feedback`, with `GradingStatus=TEACHER_CONFIRMED`. `GradedBy` records the teacher's decision; AI suggestion data is retained separately.
- Answer confirmation and attempt finalization are distinct. Call Flow 12 after confirming all essay questions.

## Flow 9: Grade All Essay Questions In One Attempt

Endpoint:

```http
POST /api/teacher/grading/attempts/{attemptId}/evaluate-all-ai
```

Request body: none.

Response `200`:

```json
{
  "attemptId": "99999999-9999-9999-9999-999999999999",
  "totalQuestions": 2,
  "questionResults": [
    {
      "attemptId": "99999999-9999-9999-9999-999999999999",
      "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      "suggestedScore": 6,
      "maxPossibleScore": 10,
      "reviewStatus": "needs_review",
      "detectedMethodName": "Phân tích nhân tử",
      "stepEvaluations": [],
      "teacherReviewReasons": []
    }
  ]
}
```

Alternate endpoint:

```http
POST /api/v1/essay_grading/grade-submission
```

Request:

```json
{
  "submissionIdOrAttemptId": "99999999-9999-9999-9999-999999999999"
}
```

Response `200`:

```json
{
  "submissionIdOrAttemptId": "99999999-9999-9999-9999-999999999999",
  "studentId": "77777777-7777-7777-7777-777777777777",
  "studentName": "Nguyễn Văn A",
  "totalScore": 14,
  "maxScore": 20,
  "status": "Graded",
  "evaluatedQuestions": [],
  "generalFeedback": "Cần kiểm tra lại nghiệm âm."
}
```

Recommendation:

- Teacher grading screen should prefer `/api/teacher/grading/attempts/{attemptId}/evaluate-all-ai`.
- Generic/demo grading clients can use `/api/v1/essay_grading/grade-submission`.

Current persistence boundary for Flow 9:

- The preferred teacher endpoint stores suggestions for essay questions in the specified attempt and retains teacher-confirmed score/status.
- The generic `grade-submission` route evaluates the requested attempt's answers, writing suggestions only to that attempt. It never chooses `FirstOrDefault()` from all students' attempts. Existing final teacher scores and attempt total/status remain intact.
- For a legacy `AssignmentSubmission`, generic evaluation stores `AIReview` and sets submission status `AI_SUGGESTED`; it does not publish or write a final teacher score.
- Generic response `status` is currently `Graded` (capital G), describing synchronous AI evaluation completion. It is not proof of teacher confirmation or a persisted Graded attempt. `totalScore` is the AI assessment total, not necessarily the final teacher total.
- A successful response does not by itself authorize Flow 11. Review, confirm and finalize first.

## Flow 10: Batch Grade Whole Assignment

Use when teacher wants AI to grade all submitted attempts for an assignment.

Teacher grading endpoint:

```http
POST /api/teacher/grading/assignments/{assignmentId}/batch-grade-ai
```

Request body: none.

Response `200`:

```json
{
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "totalSubmissionsQueued": 30,
  "totalEssayQuestionsQueued": 60
}
```

Frontend behavior:

- Show "queued" toast.
- Refresh grading screen periodically or listen for realtime updates.
- This endpoint queues work via outbox/RabbitMQ and does not return a polling job ID.
- Use this when the screen only needs to know how many submissions/questions were queued.

Polling-compatible endpoint:

```http
POST /api/v1/essay_grading/batch-grade-job
```

Request:

```json
{
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "isRegrade": false
}
```

Response `200`:

```json
{
  "jobId": "cccccccc-cccc-cccc-cccc-cccccccccccc",
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "status": "PROCESSING",
  "completedCount": 0,
  "totalCount": 30,
  "progressPercentage": 0,
  "startedAt": "2026-10-01T10:00:00Z",
  "completedAt": null
}
```

Poll endpoint:

```http
GET /api/v1/essay_grading/batch-grade-job/{jobId}
```

Response `200`:

```json
{
  "jobId": "cccccccc-cccc-cccc-cccc-cccccccccccc",
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "status": "PROCESSING",
  "completedCount": 12,
  "totalCount": 30,
  "progressPercentage": 40,
  "startedAt": "2026-10-01T10:00:00Z",
  "completedAt": null
}
```

Statuses:

- `QUEUED`
- `PROCESSING`
- `COMPLETED`
- `FAILED`

Current operation identity and progress semantics:

| Identity / value | Meaning |
| :--- | :--- |
| Polling response `jobId` | Process-local whole-assignment operation ID; also confirm response `batchJobId`. |
| RabbitMQ command/event `job_id` | Unique child worker job for one submission, mapped to the polling operation while the tracker exists. |
| SignalR `batchJobId` | Resolved parent operation ID when its mapping exists; otherwise falls back to the child ID. It must not be assumed to identify a class-wide operation after restart. |
| `totalCount` | Number of submissions actually queued in this operation, not all class students or essay questions. |
| `completedCount` | Expected submissions whose committed completion events cover every expected essay question. Previous final grades do not count. |
| `progressPercentage` | Integer truncation of `100 * completedCount / totalCount`; zero-work operations return 100. Failures do not count as successful completions. |

- Both queue routes and confirm/regrade use `IAssignmentService.BatchGradeClassWithAiAsync`, including its attachment URLs and OCR handling. Eligible attempts are Submitted or Graded; active InProgress attempts are not queued.
- `isRegrade` is accepted in the polling request but currently does not select a different attempt set: the shared implementation includes previously Graded attempts for both values. Do not assume false means only ungraded work.
- Non-empty operations initially return PROCESSING, not QUEUED. QUEUED is a recognized contract status but is not currently emitted by this tracker. Empty operations return COMPLETED with both counts zero and `completedAt` set.
- An item failure is retained while other submissions continue; status stays PROCESSING until every expected submission is either successfully completed or failed. Terminal status is FAILED if any item failed, otherwise COMPLETED. A FAILED operation can have a progress percentage below 100 and durable partial suggestions.
- On a polling read after 30 minutes without a terminal result, the tracker sets FAILED and `completedAt`. This is a tracking timeout, not evidence that the worker has stopped or that every submission failed. Late worker results can still persist; always refetch grading.
- Once terminal, tracker effects are stable. Duplicate/stale events do not reverse a terminal result. Terminal job entries are opportunistically removed after 24 hours when another operation is registered.
- Poll requires assignment ownership. Unknown operation returns 404; process restart, another API instance or cleanup can cause this. Refetch grading and use a bounded retry/reconciliation path; 404 itself is neither completed nor failed.
- Progress is event-driven in process memory, not a database count of Graded attempts. There is no durable/distributed operation store, no job cancellation API and no guarantee a DB-committed event reaches the process that owns the tracker.
- The count-only teacher endpoint keeps its three-field response; its internal tracking ID is not serialized. Refresh durable grading periodically and use relevant item events for invalidation.

## Flow 11: Publish Grades

Use after teacher reviews AI/teacher scores and wants grades visible/published.

Endpoint:

```http
POST /api/v1/essay_grading/publish-grades
```

Request:

```json
{
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
}
```

Response `200`:

```json
{
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "publishedCount": 30,
  "publishedAt": "2026-10-01T10:00:00Z"
}
```

Behavior:

- Authorizes assignment ownership before mutation. Missing assignment returns 404; foreign teacher returns 403.
- Legacy non-deleted submissions transition from `Graded` (case-insensitive comparison) to `PUBLISHED`. Other states, including `AI_SUGGESTED`, are skipped.
- Attempts must be non-deleted, have status Graded, a non-null total score, no previous `GradesPublishedAt`, and a final score with `TEACHER_CONFIRMED` for every active essay question. Eligible attempts receive the persisted UTC publication timestamp; their status remains Graded.
- `publishedCount` counts newly transitioned legacy submissions plus newly stamped attempts. It is not a unique-student count. A repeat call can return 0; its `publishedAt` is the time of that request, not each record's original publication time.
- This operation does not automatically confirm AI suggestions or finalize attempts. It does not change class visibility settings or release grades ahead of the all-students-submitted visibility rule. `GradesPublishedAt` records the action and is not currently the sole student-visibility gate.
- Migration `AddAttemptGradesPublishedAt` is required before running the updated backend; deployment details appear below.

## Flow 12: Finalize Attempt Grading

Use when teacher has confirmed answer-level grades and wants total score computed for one attempt.

Endpoint:

```http
PUT /api/teacher/grading/attempts/{attemptId}/finalize
```

Request body: none.

Response `200`: `StudentAttemptResultDto`.

Current finalization behavior:

- Requires owning-class access and a final score with `TEACHER_CONFIRMED` for every active essay question; otherwise 400 (`BadRequest`).
- Computes total from stored answer scores and calls `CompleteGrading`. A Submitted attempt becomes Graded; this action preserves the original submission timestamp.
- Does not accept an AI suggestion automatically, publish grades, or set `GradesPublishedAt`. Refetch the attempt result after success; invoke Flow 11 separately when appropriate.

## RabbitMQ: Batch Essay Grading Command

Produced by backend outbox when batch grading is triggered.

Outbox:

- Event type: `EssayGradingRequested`
- Routing key: `essay.grading.requested.v1` by default
- Command exchange: `RabbitMq:CommandExchangeName`
- Message body: `SubmissionEssayGradingQueueMessage`

Payload:

```json
{
  "schema_version": 1,
  "message_id": "12121212-1212-1212-1212-121212121212",
  "job_id": "34343434-3434-3434-3434-343434343434",
  "job_type": "ai.essay.grading",
  "assignment_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "submission_id": "99999999-9999-9999-9999-999999999999",
  "subject": "Toán",
  "grade": 10,
  "questions": [
    {
      "question_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      "max_possible_score": 10,
      "question_text": "Giải phương trình x^2 - 1 = 0",
      "student_work": {
        "submission_id": "99999999-9999-9999-9999-999999999999",
        "question_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        "overall_ocr_confidence": 0.92,
        "steps": [
          {
            "step_index": 1,
            "raw_text": "x^2 - 1 = 0",
            "latex_content": "x^2 - 1 = 0",
            "confidence": 0.95
          }
        ]
      },
      "rubric": "{\"rubricId\":\"...\",\"steps\":[]}",
      "reference_method": {}
    }
  ]
}
```

Notes:

- `submission_id` maps to backend attempt/submission context.
- `rubric` is currently serialized JSON string.
- `reference_method` may be parsed rubric/reference solution object.
- Backend outbox retries RabbitMQ publishing based on `RabbitMq:OutboxMaxRetryCount` and `OutboxRetryDelaySeconds`.

## RabbitMQ: Batch Essay Grading Completion

AI service returns a completion event consumed by backend.

Routing key:

```text
submission.grading.completed.v1
```

Payload:

```json
{
  "event_id": "56565656-5656-5656-5656-565656565656",
  "job_id": "34343434-3434-3434-3434-343434343434",
  "submission_id": "99999999-9999-9999-9999-999999999999",
  "student_id": "77777777-7777-7777-7777-777777777777",
  "total_score": 14,
  "total_max_score": 20,
  "overall_feedback": "Cần bổ sung nghiệm còn thiếu.",
  "graded_questions": [
    {
      "question_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
      "score": 6,
      "suggested_score": 6,
      "max_possible_score": 10,
      "max_score": 10,
      "feedback": "Thiếu nghiệm âm",
      "rubric_breakdown": "[{\"step_index\":1,\"status\":\"CORRECT\",\"deduction\":0}]",
      "step_alignment_details": "{\"method\":\"factorization\"}",
      "review_status": "MEDIUM_RISK_REVIEW_RECOMMENDED",
      "teacher_review_reasons": ["Thiếu nghiệm âm"],
      "step_evaluations": [
        {
          "stepIndex": 1,
          "matchedKeyStepId": "step-1",
          "status": "CORRECT",
          "isFirstMeaningfulError": false,
          "consequentialError": false,
          "deduction": 0,
          "feedback": "Đúng",
          "verifierType": "symbolic",
          "evidence": "Matched",
          "confidence": 0.95
        }
      ]
    }
  ]
}
```

Backend behavior:

- Saves per-question AI suggested score and feedback into `StudentAnswer`.
- Does not write final answer/attempt scores or finalize the attempt. Existing teacher-confirmed `Score`, `Feedback`, `GradingStatus` and `GradedBy` are preserved; suggestion data is stored separately.
- Deduplicates by event ID through processed events.
- Updates process-local progress only after persistence/commit, using actual child-job correlation and expected question coverage. Emits the item-scoped grading realtime payload below.
- Rejects question identities outside the attempt's active essay questions. Against a retained latest `EssayGradingRequested` outbox command, an older child `job_id` is ignored. Without such a command, legacy compatibility permits the event; this is not a universal distributed freshness guarantee.

## RabbitMQ: Batch Essay Grading Failure

AI service returns a failure event if an entire submission batch fails during AI pipeline execution.

Routing key:

```text
submission.grading.failed.v1
```

Payload:

```json
{
  "schema_version": 1,
  "event_id": "44444444-4444-4444-4444-444444444444",
  "job_id": "34343434-3434-3434-3434-343434343434",
  "submission_id": "99999999-9999-9999-9999-999999999999",
  "student_id": "77777777-7777-7777-7777-777777777777",
  "error_code": "BATCH_GRADING_FAILED",
  "error_message": "Pipeline processing failed due to upstream model timeout",
  "occurred_at": "2026-10-01T10:00:00Z"
}
```

Backend behavior:

- Deduplicates submission failures when `event_id` exists. Rejects stale child jobs against the latest retained submission command.
- Persists `AI_FAILED` and error details in AI feedback for affected unconfirmed essay answers, creating missing answers when needed. Preserves the attempt's session status, final total and teacher-confirmed answers; FAILED describes AI grading, not session submission failure.
- Records the failed item in the operation tracker while remaining items continue, then broadcasts a scoped FAILED grading signal after commit. A failure without `submission_id` is currently ignored by this handler; do not infer whole-class failure from it.
- Allows teacher manual grading or retry.

## RabbitMQ: Legacy Single-Question Grading Events

These contracts still exist for AI job progress/completion.

Command routing key:

```text
essay.grading.requested.v1
```

Progress routing key:

```text
essay.grading.progressed.v1
```

Completed routing key:

```text
essay.grading.completed.v1
```

Failed routing key:

```text
essay.grading.failed.v1
```

Progress payload:

```json
{
  "schemaVersion": 1,
  "eventId": "00000000-0000-0000-0000-000000000000",
  "jobId": "34343434-3434-3434-3434-343434343434",
  "attemptId": "99999999-9999-9999-9999-999999999999",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "stage": "grading",
  "progressPercent": 50,
  "occurredAt": "2026-10-01T10:00:00Z"
}
```

Completed payload:

```json
{
  "schemaVersion": 1,
  "eventId": "00000000-0000-0000-0000-000000000000",
  "jobId": "34343434-3434-3434-3434-343434343434",
  "attemptId": "99999999-9999-9999-9999-999999999999",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "score": 6,
  "feedback": "Thiếu nghiệm âm",
  "rubricBreakdown": "[{\"step_index\":1,\"status\":\"CORRECT\"}]",
  "stepAlignmentDetails": "{\"method\":\"factorization\"}",
  "occurredAt": "2026-10-01T10:00:00Z"
}
```

Failed payload:

```json
{
  "schemaVersion": 1,
  "eventId": "00000000-0000-0000-0000-000000000000",
  "jobId": "34343434-3434-3434-3434-343434343434",
  "attemptId": "99999999-9999-9999-9999-999999999999",
  "questionId": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  "errorCode": "AI_TIMEOUT",
  "errorMessage": "AI service timed out",
  "occurredAt": "2026-10-01T10:00:00Z"
}
```

## Realtime Events

SignalR hub:

```text
/hubs/app
```

### 1. Rubric Batch Completion Event

Known event name:

```text
RubricBatchCompleted
```

Payload is the `RubricBatchCompletedEvent` object from RabbitMQ completion.

Frontend behavior:

- Subscribe after authentication.
- Treat payload as a completion signal, not display data.
- On `RubricBatchCompleted`, refresh rubric/question data for matching `jobId` or `assignmentId`.
- Do not render rubric steps directly from the event payload because AI sends steps as `methods[].checkpoints[]`; backend-normalized data is available only after refetch.

### 2. Essay Grading Completion and Failure Signals

After committing a supported item result, `EssayGradingEventService` dispatches through `INotificationRealtimePublisher.PublishEssayGradingChangedAsync`. Current publisher sends the same item payload to **all four** targets on `Clients.All`:

```text
EssayBatchCompleted
EssayBatchGradingCompleted
SubmissionGradingCompleted
EssayGradingCompleted
```

A target name containing Batch does not establish whole-operation scope. Current payloads contain no `completedCount` or `totalCount`. One item signal never completes the whole class operation.

Submission completion payload:

```json
{
  "eventId": "56565656-5656-5656-5656-565656565656",
  "batchJobId": "cccccccc-cccc-cccc-cccc-cccccccccccc",
  "jobId": "34343434-3434-3434-3434-343434343434",
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "submissionId": "99999999-9999-9999-9999-999999999999",
  "status": "COMPLETED"
}
```

Legacy single-question completion adds `attemptId` and `questionId`; `submissionId` is the same attempt ID. COMPLETED means that item was processed, not that the teacher finalized it.

Submission failure payload:

```json
{
  "eventId": "44444444-4444-4444-4444-444444444444",
  "batchJobId": "cccccccc-cccc-cccc-cccc-cccccccccccc",
  "jobId": "34343434-3434-3434-3434-343434343434",
  "assignmentId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  "submissionId": "99999999-9999-9999-9999-999999999999",
  "status": "FAILED",
  "errorCode": "BATCH_GRADING_FAILED",
  "errorMessage": "Pipeline processing failed due to upstream model timeout"
}
```

- Failure IDs/error fields can be null when absent in the worker event. `assignmentId` can be null if the attempt cannot be resolved. Legacy question failure additionally supplies `attemptId`/`questionId`. Ambiguous signals permit safe invalidation only.
- While the tracker mapping exists, `batchJobId` resolves the polling parent and `jobId` identifies the submission worker. Otherwise the resolver falls back to the child ID; see Flow 10 before matching a class-wide operation.
- Subscribe to the four actual targets above and deduplicate terminal effects by `eventId` when present: the publisher intentionally sends four invocations for one result. Do not clear class pending state on an item event.
- `RubricBatchCompleted` is sent exclusively by rubric completion/failure handling. Rubric payloads do not invoke grading targets; grading payloads do not invoke rubric targets.
- `NotificationsChanged` is the generic inbox-change target. `ReceiveNotification`, `NotificationReceived` and other historic grading aliases may be supported by frontend compatibility listeners but are not emitted by this grading publisher. They are not backend release guarantees.
- Dispatch uses an explicit SignalR invocation through `IHubContext<AppHub>`, not the heartbeat. Current targets use `Clients.All`; authenticated clients must scope incoming IDs to their active assignment/operation.
- API DI must use `services.Replace(ServiceDescriptor.Scoped<INotificationRealtimePublisher, NotificationRealtimePublisher>())` after infrastructure registration, replacing the no-op fallback.
- GUID comparisons must be case-insensitive. Current payloads are direct objects; frontend wrapper compatibility must normalize IDs, status and errors together.
- DB persistence and realtime delivery are not one atomic transaction. Grading broadcast exceptions are logged; there is no guaranteed replay of a missed UI signal. Maintain HTTP refetch/polling fallback. Rubric completion emits the raw event after commit; even successful receipt does not prove its guarded output was applied.

## Frontend State Recommendations

These are conceptual UI states, not a required TypeScript enum or additional backend status values. Apply the transitions and evidence rules in [Frontend Implementation Contract](#frontend-implementation-contract).

| Flow | UI states and independent facts |
| :--- | :--- |
| Rubric generation/save | `idle`, `generating`, `draft_ready`, `saving`, `saved`, `failed`; keep provenance, persisted target, dirty revision and scope separately. Saving produces a non-official draft. |
| Rubric confirmation | `confirming`, `confirmation_pending`, `official`; retain the saved snapshot and regrade choice for confirmation-only retry. An ambiguous error requires reconciliation before assuming backend state. |
| Batch rubric generation | `queued`, `waiting_for_ai`, `synchronizing`, `sync_failed`, `completed`, `failed`, `expired`; a completion event starts durable refetch. Expiry means the UI stopped waiting, not that backend work was cancelled. |
| Single grading | `idle`, `grading`, `needs_teacher_review`, `confirmed`, `failed`; AI suggestion presence and explicit teacher confirmation are separate facts. |
| Count-only batch grading | `queued`/`processing`, `completed`, `failed`, `unknown`; completion uses the bounded heuristic described above. Partial item failure does not establish operation failure, and expiry is `unknown`. |
| Polling/regrade | `processing`, `synchronizing`, `completed`, `failed`, `unknown`; keep the observed backend terminal status while retrying durable refetch. A lost job or exhausted reconciliation leaves the UI uncertain. |

Do not collapse waiting, synchronization failure, uncertain completion and teacher confirmation into one loading/error flag. A retry of synchronization must retain the same operation and must not enqueue another AI request.

## Important Current Backend Behaviors

- Rubric and essay-grading HTTP endpoints in `EssayGradingController` are strictly protected with `[Authorize(Roles = RoleNames.Teacher)]`. Frontend must include a valid Teacher JWT bearer token.
- Publish exam with official essay rubrics now waits for AI official-rubric ingest/embedding to succeed before returning success. If ingest fails after retry, publish fails and no published assignment is saved.
- Batch grading through `/api/teacher/grading/assignments/{assignmentId}/batch-grade-ai` queues outbox messages and returns counts, not a job ID.
- Batch grading through `/api/v1/essay_grading/batch-grade-job` returns a polling job ID, but job status is in-memory/process-managed and should be treated as UI progress helper rather than the source of truth.
- `ConfirmAndRegrade` returns a `batchJobId` that can be polled through `/api/v1/essay_grading/batch-grade-job/{batchJobId}` while the process-memory status exists.
- `GET /api/v1/rubrics` returns `RubricDto` with primary key field `rubricId` (or `RubricId`). Frontend must resolve `rubricId` or non-empty steps/methods content rather than `data.id`.
- Frontend source implements five-minute pending expiry; deployed reload/realtime behavior still requires integration verification. This UI deadline is separate from the backend's 30-minute polling tracking behavior in Flow 10 and does not cancel queued work.
- AI suggested scores remain separate from final scores. Confirm all essay answers before finalization; AI ingestion/completion never supplies teacher confirmation.
- Batch rubric completion conditionally writes normalized rubrics only when its scope/input/rubric snapshot guard matches; frontend must refetch even if the event says success.
- `RubricBatchCompleted` SignalR payload is raw completion payload; normalized `RubricDto.steps` are obtained by refetching backend data.

## Deployment, Verification and Remaining Decisions

### Required Migration

[Migration `20261002173131_AddAttemptGradesPublishedAt`](../src/TuteClass.Infrastructure/Persistence/Migrations/20261002173131_AddAttemptGradesPublishedAt.cs) adds only nullable `AssignmentAttempts.GradesPublishedAt` (`timestamp with time zone`). Existing attempts start with null; there is no automatic historical-publication backfill. Reopening grading clears the timestamp. It has not been applied to a database as part of the preceding fix session.

Apply through the project's normal migration/deployment process before serving the updated backend, for example from the backend root:

```powershell
dotnet ef database update --project src/TuteClass.Infrastructure --startup-project src/TuteClass.API
```

The command uses the configured database and applies all pending migrations, not just this one. Review the target connection and pending migration plan before executing it. Keep the generation snapshot and latest submission-command outbox records long enough for delayed workers to reconcile safely.

### Backend Acceptance Evidence

#### Local Runtime Evidence — 2026-10-03

Times below use Asia/Bangkok (UTC+07:00). These are observations of individual local runs, not guarantees for all operations or current database state after subsequent edits.

- Import `8b380e3f-1d74-423b-a580-64db42c5c8cd` (`toan_10_hk1_essay`) existed in PostgreSQL with `ReviewRequired`, a result reference and no assignment ID. Its question `fce0a7cc-4f6a-4852-826a-88f62c7d59b2` had persisted correction rubric JSON. A later read showed six primary steps, one method, total score 10 and rubric `updatedAt` corresponding to 13:47:49. Import-scoped batch generation used `jobId` with `assignmentId: null`; no persisted assignment was needed for this operation.
- At 15:14:10, batch grading for assignment `9b1cfc2b-43ca-433c-a446-1ebe2765210c` acknowledged two submissions, two messages and twelve essay questions with HTTP 200. Backend logged successful submission processing at 15:14:23 and 15:14:34. PostgreSQL reads confirmed six non-null `AiSuggestedScore` values per attempt: `4a5cc7d4-c1a2-481a-b322-312e2d281156` totaled 8.07 and `98ccd2cb-d590-4e31-930d-49ae22a661de` totaled 8.30. Subsequent grading GETs returned 200. These observations verify stored suggestions, not new teacher confirmation, finalization, publication or browser receipt of SignalR events.

The separate subscription reconciliation enum/data issue observed in the same logs does not change the essay-grading API contract and is outside this document's scope.

| Scenario | Evidence / remaining verification |
| :--- | :--- |
| Unknown save question/update ID; foreign teacher | Service regression tests verify rejection without phantom persistence. |
| Save/update retains ID and invalidates official | Service tests verify persisted draft/refetch behavior. |
| GET by ID on draft | EF InMemory repository test verifies case-insensitive exact ID lookup with tracking; live PostgreSQL still unverified. |
| Confirm ingestion success/failure | Mocked-AI service tests verify question content and unconfirmed state on false result; live AI ingest/DB consistency unverified. |
| Grade one submission without touching another | Service test verifies requested-attempt suggestions and preserved teacher score. |
| Single/batch completion preserves teacher decision | Consumer tests verify score/feedback/status protection and grading publisher selection. |
| Matching snapshot versus teacher edit/input change/missing guard | Consumer regression tests verify conditional application and rubric-only invalidation. |
| Real child job coverage, partial failure and duplicate terminal effects | Tracker tests verify operation aggregation, expected question coverage, failed items and stable terminal results. |
| Scoped submission failure | Consumer test verifies durable AI failure, processed-event receipt and scoped grading signal. |
| Publish confirmed attempts and repeat request | Service test verifies timestamp persistence, AI-only exclusion and zero new publication on retry. |
| WebSocket routing, multi-instance tracking, race handling and DB migration | Require live integration/deployment verification; unit mocks do not prove these behaviors. |

### Explicitly Open Boundaries

- **Publish exam official-rubric policy:** `IngestOfficialRubricsOrThrowAsync` still ingests every non-empty rubric with `IsOfficial:true`. This is separate from Flow 4 explicit confirmation and Flow 11 grade publication. Decide whether Publish exam itself is an explicit confirmation action or whether only previously confirmed rubrics may be ingested. Neither choice is implemented as a new policy in these fixes.
- **Full freshness/concurrency:** snapshot equality protects the currently checked question fields and rubric JSON; it is not full draft `contentVersion` advancement, lesson/context invalidation, rubric revision tracking or a guarantee against concurrent database edits. Retain the planned specification as future acceptance criteria.
- **Distributed progress:** operation/child mappings exist only in one API process. Restart/multi-instance routing can return 404 or miss tracker updates despite persisted suggestions. Durable grading refetch remains authoritative.
- **External consistency and replay:** official ingestion, DB save, outbox queueing and SignalR delivery are separate boundaries. No new exactly-once HTTP confirmation/regrade or guaranteed missed-notification replay is promised.

## Minimal Frontend Happy Paths

### Create One Official Rubric

1. `POST /api/v1/essay_grading/generate-rubric`
2. Teacher edits draft.
3. `POST /api/v1/rubrics`
4. `POST /api/v1/rubrics/{rubricId}/confirm-and-regrade` with `applyRegrade=false`
5. Refetch rubric by assignment/question.

### Generate Rubrics For Whole Exam

1. `POST /api/v1/rubrics/generate-batch`
2. Show queued state.
3. Wait for `RubricBatchCompleted` SignalR event.
4. Refetch review/published assignment questions.

### Grade One Student Answer

1. `POST /api/teacher/grading/attempts/{attemptId}/questions/{questionId}/evaluate-ai`
2. Show AI suggestion.
3. Teacher edits/accepts.
4. `PUT /api/teacher/grading/attempts/{attemptId}/questions/{questionId}/confirm`
5. Optionally finalize attempt.

### Batch Grade Class

1. `POST /api/teacher/grading/assignments/{assignmentId}/batch-grade-ai`
2. Show queued counts.
3. Refresh grading table periodically or listen realtime.
4. Teacher reviews outliers/needs-review answers.
5. Finalize attempts and/or `POST /api/v1/essay_grading/publish-grades`.

# Điểm từng bước: bổ sung contract (2026-10-03)

AI/backend quyết định phương pháp và phân bổ điểm; frontend chỉ hiển thị và cho giáo viên duyệt hoặc điều chỉnh. Không ghép bước bài làm với barem theo `stepIndex`.

`stepEvaluations` bổ sung `awardedScore`, `maxScore` (cùng có giá trị hoặc cùng null), và `matchedMethodId` (nullable). Chỉ hiển thị `awardedScore/maxScore` khi backend trả cả hai. Nếu thiếu, chỉ hiển thị `deduction` và tổng điểm AI; không tự suy ra điểm đạt. `deduction = 0` chỉ có nghĩa không bị trừ.

Luồng chuẩn trả một hàng cho mỗi mốc barem. `stepIndex` là thứ tự hàng đánh giá, không phải số dòng bài làm khớp với barem. `matchedKeyStepId` hiện là ID nội bộ `checkpoint_{step_order}`, không phải ID bước gốc từ C#; phải dùng cùng `matchedMethodId`. AI đối chiếu toàn bộ bài làm, mỗi mốc chỉ tính điểm một lần. Lỗi dây chuyền không bị trừ lặp lại.

Cách giải khác hoàn toàn đúng: AI trả phân bổ theo bước thực tế và trọng số tổng bằng 1; backend quy đổi sang thang điểm câu hỏi. `stepIndex` của các hàng này là số bước bài làm thực tế; `matchedKeyStepId` và `matchedMethodId` đều null. Không mượn mốc barem gốc để giả lập phân bổ. Khi AI chưa xác định được phân bổ, `stepEvaluations` rỗng, giữ tổng điểm tối đa và đề nghị giáo viên kiểm tra. `referenceId` vẫn nhận diện barem tham chiếu; `detectedMethodId` null khi phương pháp không khớp. Cách giải khác có lỗi hiện vẫn đối chiếu tiêu chí barem và cần giáo viên kiểm tra; chưa hỗ trợ phân bổ riêng.

Các trường bổ sung có trong `step_alignment_details` và `step_evaluations` dưới tên camelCase; JSON string `rubric_breakdown` dùng `awarded_score`, `max_score`, `matched_key_step_id`, `matched_method_id`. Áp dụng event đơn lẻ và batch. Dữ liệu cũ thiếu các trường mới vẫn chỉ hiển thị phần trừ điểm.

Khi adjudicator không khả dụng, service báo lỗi qua luồng xử lý lỗi hiện có, không chấm dựa vào vị trí hoặc việc dòng bài làm có nội dung.


## Backend receiver alignment (2026-10-03)

HTTP single/submission grading and RabbitMQ single/batch completion now preserve `awardedScore`, `maxScore`, `matchedKeyStepId`, and `matchedMethodId`. Stored/display step results also retain `deduction`. The allocation pair must be both null or both present, with `0 <= awardedScore <= maxScore`; malformed pairs and negative deductions are rejected. Legacy rows without allocation retain null caps/awards, even when a rubric exists.

Backend does not join `stepIndex` to rubric `stepNumber`. Explicit AI allocations are already point amounts on the requested question scale; the receiver preserves them rather than treating them as rubric row positions. AI producers must convert any internal alternative-method weights to these point amounts before publishing. Method and checkpoint identities are retained without interpreting internal checkpoint IDs as C# rubric IDs.

An explicitly empty evaluation array is authoritative and does not fall back to old breakdown data. Backend returns/stores no step rows, preserving the AI total within the question cap. Non-empty evaluations use the deduction formula above. All HTTP grading entry points apply the same rule. Single events accept both `stepEvaluations` and legacy `step_evaluations` containers; nested new fields use camelCase, while legacy breakdown fields use snake_case. Invalid JSON is rejected rather than silently fabricating a grading result.
# AI service output → backend → frontend (2026-10-04)

### Tên bước: `stepName`

AI service trả `stepName` trong từng `stepEvaluations[]`: mốc barem lấy trực tiếp `checkpoint.name`; cách giải khác lấy tên thao tác do AI trả trong phân bổ riêng. Tên bước độc lập với `feedback` (nhận xét) và `evidence` (bằng chứng). Không suy ra tên từ `stepIndex` hoặc matched ID.

Trường có trong HTTP result, JSON string `stepAlignmentDetails`/`step_alignment_details`, và các object camelCase trong batch `step_evaluations`. JSON string `rubricBreakdown`/`rubric_breakdown` dùng `step_name`. Backend cần nhận, lưu và chuyển tiếp tên bước trong DTO public; cập nhật AI producer này chưa xác minh receiver C# đã hỗ trợ trường mới.

`StepEvaluation.stepName` nullable để đọc dữ liệu cũ. Luồng chấm hiện tại tạo tên từ barem hoặc AI; AI bắt buộc cung cấp tên cho từng phân bổ cách giải khác. Frontend dùng tên làm tiêu đề; khi thiếu thì dùng “Bước 1”, “Bước 2” theo thứ tự hiển thị. Không lấy nhận xét làm tên hoặc ghép barem để tìm tên. Nếu không có phân bổ bước thì danh sách vẫn rỗng.

Phần này mô tả output **chấm tự luận** được xác minh từ schema, API, handler và publisher trong AI service. Không phải output thô của LLM. AI service đối chiếu, tính điểm và đóng gói trước khi gửi backend. Frontend gọi backend, không gọi RabbitMQ.

## 1. HTTP từ AI service tới backend

Route `POST /evaluate-single-question` của essay-grading router trả `status`, `submissionId`, `questionId`, `result`. Prefix đầy đủ phụ thuộc cấu hình mount router. `result` là `EssayGradingResult`. Ví dụ rút gọn (các trường thống kê/ngữ cảnh khác được lược bỏ):

```json
{
  "status": "success",
  "submissionId": "11111111-1111-4111-8111-111111111111",
  "questionId": "22222222-2222-4222-8222-222222222222",
  "result": {
    "submissionId": "11111111-1111-4111-8111-111111111111",
    "questionId": "22222222-2222-4222-8222-222222222222",
    "referenceId": "M01",
    "referenceVersion": 1,
    "detectedMethodId": "M01",
    "detectedMethodName": "Phương pháp chuẩn",
    "detectedAlternativeMethod": false,
    "methodMatchConfidence": 0.95,
    "maxPossibleScore": 2.5,
    "suggestedScore": 1.5,
    "stepEvaluations": [
      {
        "stepIndex": 1,
        "matchedKeyStepId": "checkpoint_1",
        "stepName": "Biến đổi phương trình",
        "matchedMethodId": "M01",
        "awardedScore": 0,
        "maxScore": 1,
        "status": "CALCULATION_ERROR",
        "isFirstMeaningfulError": true,
        "consequentialError": false,
        "deduction": 1,
        "feedback": "Sai dấu khi chuyển vế.",
        "verifierType": "LLM_ADJUDICATOR",
        "evidence": "$x = -2$",
        "confidence": 0.95
      },
      {
        "stepIndex": 2,
        "matchedKeyStepId": "checkpoint_2",
        "stepName": "Áp dụng công thức",
        "matchedMethodId": "M01",
        "awardedScore": 1.5,
        "maxScore": 1.5,
        "status": "CONSEQUENTIAL_ERROR",
        "isFirstMeaningfulError": false,
        "consequentialError": true,
        "deduction": 0,
        "feedback": "Áp dụng đúng công thức theo kết quả sai ở mốc trước.",
        "verifierType": "LLM_ADJUDICATOR",
        "evidence": null,
        "confidence": 0.95
      }
    ],
    "reviewStatus": "LOW_RISK_READY_FOR_QUICK_APPROVAL",
    "teacherReviewReasons": [],
    "overallFeedback": "Sai dấu khi chuyển vế; các bước sau áp dụng đúng phương pháp.",
    "isAutoGeneratedRubric": false,
    "warningMessage": null,
    "tier1FullyResolved": false,
    "llmAdjudicationUsed": true
  }
}
```

`POST /evaluate-submission-questions` trả `{status, submissionId, totalQuestions, results}`; mỗi phần tử `results` có cùng schema `EssayGradingResult`. HTTP batch này không có trường `totalScore` ở lớp ngoài. Khi xử lý thất bại, API trả HTTP error, không trả kết quả chấm thành công với điểm giả định.

## 2. RabbitMQ từ AI service tới backend

| Routing key | Envelope thực tế | Nơi lấy kết quả |
| --- | --- | --- |
| `essay.grading.completed.v1` | camelCase: `schemaVersion`, `eventId`, `jobId`, `attemptId`, `questionId`, `score`, `feedback`, `rubricBreakdown`, `stepAlignmentDetails`, `occurredAt` | `score` bằng tổng AI đề xuất; parse `stepAlignmentDetails` để lấy toàn bộ result, bao gồm `suggestedScore`, `stepEvaluations`, review. |
| `submission.grading.completed.v1` | snake_case: `schema_version`, `event_id`, `job_id`, `submission_id`, `student_id`, `total_score`, `total_max_score`, `graded_questions`, `overall_feedback`, `occurred_at` | Mỗi `graded_questions[]` có `question_id`, `score`, `suggested_score`, `max_possible_score`, `max_score`, `feedback`, `review_status`, `teacher_review_reasons`, `step_evaluations`, `rubric_breakdown`, `step_alignment_details`. |

Trong batch event, `step_evaluations` là **array object**, nhưng tên trường trong mỗi object vẫn **camelCase**, giống ví dụ HTTP. `score` và `suggested_score` cùng lấy từ `result.suggestedScore`; `max_score` và `max_possible_score` là thang điểm câu hỏi. `total_score`/`total_max_score` được AI service tính ở cấp bài nộp và làm tròn hai chữ số.

Ở cả hai event, breakdown và alignment là **JSON string**, không phải object/array trực tiếp:

- Parse `rubricBreakdown` / `rubric_breakdown` một lần: nhận array với `step_index`, `status`, `deduction`, `awarded_score`, `max_score`, `matched_key_step_id`, `matched_method_id`, `feedback`.
- Parse `stepAlignmentDetails` / `step_alignment_details` một lần: nhận toàn bộ `EssayGradingResult` camelCase. Chuỗi này chứa `teacherReviewReasons` ngay cả khi event đơn lẻ không có trường review ở lớp ngoài.
- Batch đã có `step_evaluations`, không cần frontend parse lại alignment để dựng bước. Backend nên chuẩn hóa transport thành DTO public của mình.

## 3. Quy tắc backend nhận kết quả

Backend đối chiếu ID job/bài nộp/câu hỏi, xử lý event theo cơ chế chống trùng và kiểm tra thang điểm của câu hỏi. Các quy tắc nhận, lưu và bảo vệ điểm giáo viên đã được mô tả ở các phần backend phía trên; không coi việc AI emit đủ trường là bằng chứng receiver đã triển khai.

Backend giữ nguyên cặp điểm bước và thông tin matched; không ghép theo `stepIndex`, không tính `awardedScore` từ deduction. Cặp điểm phải cùng null hoặc cùng có giá trị, với `0 <= awardedScore <= maxScore`. `deduction` không âm. `status` hiện dùng enum uppercase: `CORRECT`, `CALCULATION_ERROR`, `LOGIC_ERROR`, `CONSEQUENTIAL_ERROR`, `SKIPPED`, `AMBIGUOUS`, `OCR_UNCERTAIN`; không đổi thành `passed` khi mô tả raw AI output.

**Phân biệt tổng AI với tổng backend:** AI trả `suggestedScore`. Theo phần “Backend scoring from deductions” trong contract này, backend hiện kiểm tra/tính lại tổng từ deduction khi có đánh giá bước; khi không có phân bổ bước, giữ tổng AI và giới hạn bởi thang điểm backend. Vì vậy frontend lấy trực tiếp **`suggestedScore` trong response public của backend**, không lấy một bản tổng AI cũ để ghi đè kết quả backend. Chuyển backend sang luôn lưu nguyên tổng AI là thay đổi nghiệp vụ riêng, chưa được xác minh/triển khai bởi cập nhật tài liệu này.

Cách giải khác hoàn toàn đúng: `detectedAlternativeMethod=true`, không giả gán ID phương pháp chuẩn. Có phân bổ đáng tin cậy thì trả bước thực tế với điểm backend đã quy đổi và các matched ID null; thiếu phân bổ thì `stepEvaluations=[]`, vẫn có tổng điểm. `referenceId` chỉ nhận diện barem tham chiếu. Giáo viên được đề nghị kiểm tra cách giải khác. Cách giải khác có lỗi hiện chưa có phân bổ riêng.

`reviewStatus` có ba mức: `LOW_RISK_READY_FOR_QUICK_APPROVAL`, `MEDIUM_RISK_REVIEW_RECOMMENDED`, `HIGH_RISK_MANDATORY_REVIEW`. `teacherReviewReasons` là array chuỗi tiếng Việt UTF-8 cho giáo viên. Không dùng nội dung chuỗi làm mã nghiệp vụ. Chuỗi có dấu bị thay bằng `?` là lỗi dữ liệu/encoding, không phải syntax JSON.

## 4. Frontend chỉ đọc và định dạng

Áp dụng theo thứ tự, kiểm tra null/undefined thay vì truthy để giữ điểm 0 hợp lệ:

| Dữ liệu bước backend trả | Hiển thị |
| --- | --- |
| Có `awardedScore`, có `maxScore > 0` | `0/1.65 đ` (định dạng số theo locale UI). |
| `awardedScore = 0`, `maxScore = 0` | “Không tính điểm”. |
| Thiếu cặp điểm, có `deduction > 0` | “Trừ 0.5 đ”. |
| Thiếu cặp điểm, `deduction = 0` | “Không trừ điểm”. |
| Thiếu cả cặp điểm và deduction | Ẩn điểm bước. |

Tổng điểm câu lấy trực tiếp từ `suggestedScore` backend trả. Không cộng điểm bước, không suy ra tổng từ deduction, không ghép barem. Dữ liệu bước thiếu không đồng nghĩa điểm 0. Luồng giáo viên là xem tổng điểm/nhận xét/bằng chứng → kiểm tra lý do review → duyệt hoặc sửa qua backend.


### Backend receiver reconciliation ? 2026-10-04

C# receiver now retains AI provenance, explicit `detectedAlternativeMethod`, `overallFeedback`, auto-generated rubric warnings and review metadata for HTTP single/submission evaluation. Public generic evaluation also exposes `reviewStatus`, `teacherReviewReasons`, reference/method identity and step `evidence`, `confidence`, `verifierType`. An explicit alternative-method boolean takes precedence over the legacy method-name fallback. AI overall feedback is preserved; auto-generated rubric output clears `hasOfficialRubric` and its warning is forwarded.

HTTP client requires the documented result envelope and checks outer submission/question identities; missing result/step arrays and incomplete, duplicate or foreign submission results are rejected. It does not treat a flat grading log as an HTTP response. Scoring remains backend maximum minus deductions when steps exist, otherwise capped AI suggested score; this change does not introduce score-scale conversion.

Teacher HTTP evaluation now stores the complete camelCase result object in `AiFeedbackJson`, with `suggestedScore` replaced by the backend-calculated score. Older stored HTTP results may be bare step arrays; readers must continue supporting them. RabbitMQ persistence retains its existing `suggested_score`, `feedback`, `step_evaluations` shape and adds review/warning/provenance fields plus `ai_result` from alignment. `ai_result.suggestedScore` is producer metadata; the authoritative persisted score remains `AiSuggestedScore` / `suggested_score`. Existing teacher-confirmed scores remain protected. No database migration is required.

Validation for this receiver update: 989 tests passed with PostgreSQL tests excluded, including new HTTP envelope/identity, explicit alternative-method boolean precedence, review/warning and RabbitMQ alignment metadata regressions. This is local automated verification; deployed AI HTTP, RabbitMQ and PostgreSQL integration were not exercised in this run.


### Frontend receiver compatibility ? 2026-10-04

Frontend reads complete camelCase HTTP `AiFeedbackJson` objects, legacy bare step arrays, and RabbitMQ feedback objects with `ai_result` alignment metadata. Persisted outer `suggested_score` and explicit step arrays (including empty arrays) take precedence over producer metadata. The UI preserves explicit alternative-method booleans, overall feedback, review reasons, rubric warnings, reference/method identities and step evidence/confidence/verifier fields. Step points use validated award/cap pairs; missing pairs fall back to deduction without synthesizing points or recalculating totals. Teacher comments read `overallFeedback` before legacy feedback fields. No migration is required.

Verification is local TypeScript and mocked regression testing; deployed HTTP/RabbitMQ integration remains unverified.

Local verification: `tsc -b` and targeted oxlint passed; 19 data regressions passed. The combined grading run had 32 passing and 7 failing tests, including missing UI labels (`3/10 ?? ch?m`, `Ch?m & ti?p theo`). Full UI acceptance is therefore not established.


### Backend grading rubric input reconciliation (2026-10-04)

Source review confirmed that teacher HTTP single-question evaluation sent `reference_method: null`, and submission evaluation omitted it, even when the persisted question had a rubric. Batch grading converted steps but forwarded rubric JSON with stale import identities. This explains the input discrepancy; successful HTTP responses and persisted grades alone did not establish equivalent rubric inputs.

Teacher single-question, submission and class batch grading now share `EssayRubricInput`:

- Resolve the rubric from the persisted assignment question and convert its steps to `reference_method.checkpoints` with step order, description, solution key, score and criteria. Existing native checkpoint objects retain their content and IDs.
- For batch `rubric` JSON, replace embedded assignment/question scope with the containing canonical assignment/question IDs, including legacy casing and snake_case aliases. Preserve rubric identity, official status and content. This normalization occurs at dispatch; it does not repair historical database rows.
- HTTP single/submission sends the same converted `reference_method` as batch. A saved draft rubric is usable input; its presence does not imply official confirmation.
- Only absent/blank rubric input permits AI fallback. Invalid stored JSON or a rubric without usable steps/checkpoints returns 503 instead of silently dropping the teacher rubric.

This correction concerns teacher grading Flows 7, 9 and 10. The freeform evaluator retains its separate inline/assignment rubric resolution. New source changes require deployment and a fresh single/batch runtime comparison; previous Docker/PostgreSQL observations are evidence of the earlier behavior.


### Backend receiver runtime verification (2026-10-04, Vietnam time)

Read-only backend Docker logs for 10:22?10:25 confirmed successful submission batch processing for attempt `43b8a6fa-90bf-4841-82a2-7873a226f852`, followed by HTTP single evaluation for question `a996d6cb-cd72-40bf-a616-6162d430c775` at `8.33/10`. Direct PostgreSQL inspection of the current answer confirmed:

- `AiSuggestedScore=8.33`, six camelCase `stepEvaluations`, total `maxScore=10`, total `deduction=1.67`.
- Every stored step includes `stepName`, award/cap, deduction, matched checkpoint/method IDs, evidence, confidence and verifier.
- `referenceId=M01`, `referenceVersion=1`, `isAutoGeneratedRubric=false`, `warningMessage=null`; review status and teacher review reasons are retained.
- Contradictory mode evidence (`M_o=7,0` in step 5, `mode=6,5` in step 6) is retained as received. Backend mapping does not validate evidence against the original answer or resolve semantic contradictions.

Single grading updates the same answer row, replacing batch `AiFeedbackJson`. Therefore the current row verifies HTTP persistence, not the full earlier raw batch payload. Batch field preservation is supported by receiver source inspection and regression tests; this runtime log only proves successful processing. No frontend rendering verification was performed. The focused receiver/mapping/client/rubric test run passed 36 tests. This evidence does not establish full contract coverage for unrelated flows.


### Student OCR authorization and failure handling (2026-10-04 source correction)

The generic `content_processing/ocr-student-answer` routes remain Teacher-only. Student clients must use the new scoped route:

`POST /api/student/attempts/{attemptId}/questions/{questionId}/files/{attachmentId}/ocr`

No request body is required. Upload the image first via `POST /api/student/attempts/{attemptId}/answers/{questionId}/files`. OCR accepts only an existing, non-deleted image attachment belonging to that student's question/attempt. It verifies Student ownership, an in-progress/unexpired attempt and an essay question. It returns `OcrProcessResultDto` (`extractedText`, `studentSteps`, `confidence`). It does not accept arbitrary image URLs or save OCR text automatically.

Frontend must remove fabricated OCR steps/success notifications. After reviewing/inserting actual OCR output, persist `answerText` with `PUT /api/student/attempts/{attemptId}/answers/{questionId}` and await saving before submit. A browser-local image is not a persisted attachment. OCR preview is not answer persistence. Backend cannot recover an image never uploaded or text never saved by the client.

Teacher single, submission and class batch grading now combine genuine answer text with OCR from every non-deleted saved image attachment, even when text exists. The legacy `(H?c sinh ch?a nh?p b?i l?m)` placeholder is treated as missing text. Text-only and image-only answers are supported; identical extracted text is included once. Derived grading input does not overwrite existing authored text. OCR exceptions and empty raw OCR text stop those grading requests before evaluating that image. The generic OCR service rejects empty recognition with 503; its freeform evaluator propagates OCR failures. Genuinely blank answers without images are rejected with HTTP 400 before grading or queueing. An OCR failure does not establish a zero score or authorize fabricated placeholder solution steps. Batch preparation failure aborts the request; it does not imply all previously tracked entities were graded.

These are source changes requiring deployment and frontend integration. The backend validation run passed 402 related tests excluding PostgreSQL, including added ownership, closed-attempt and OCR-failure regressions. This does not prove that the frontend has removed fake OCR or now saves before submitting, nor that Mathpix failed in the earlier runtime incident.

### Frontend Student OCR integration (2026-10-04)

This local frontend correction supersedes the outstanding frontend source findings in Flow 5B; it does not add runtime deployment evidence. The old `StudentEssayAnswerBox` had fabricated fallback steps and Teacher-only requests, but was not mounted by the inspected active attempt view. The active attempt already uploaded durable files through its attachment tray and lacked OCR controls.

- `studentAttempts.api.ts` now calls only `POST /api/student/attempts/{attemptId}/questions/{questionId}/files/{attachmentId}/ocr`, with no body or Teacher fallback. It rejects malformed/blank `extractedText` and preserves the returned confidence, including zero.
- `AttemptQuestionView` mounts the corrected essay editor. OCR controls use image attachments returned by upload or restored from the attempt snapshot. Local file selection is not treated as upload/OCR success. PDF/Word attachments do not receive image OCR controls.
- Actual `extractedText` is previewed without changing the answer. Explicit **Chèn và lưu nội dung OCR** inserts that text through the existing answer queue and awaits `autosave.flush()` before reporting saved success. Optional step formulas are not appended to the raw text, avoiding duplicate formulas and literal `undefined`. The editor no longer claims unconditional autosave success; the attempt header retains the actual autosave status.
- Request/provider failures preserve existing text and attachment controls and expose retry. Empty OCR does not become fabricated solution steps. Question changes/unmount and deleted attachments invalidate obsolete recognition results.
- Manual submission awaits active upload/OCR/delete requests and then flushes answer saving. Failed/unresolved saving prevents manual submit. The existing deadline path intentionally submits the latest server-committed state without waiting for rejected late saves; it cannot promise that unfinished OCR or unsaved text was included.

Validation: 32 tests passed across `student-ocr-contract`, `student-ocr-submit-save`, `student-essay-flow`, `use-autosave-answers`, and `student-attempt-documents`. Coverage includes scoped routing, 401/403/404/503 without fallback, blank/malformed responses, confidence zero, recovery after OCR failure, preview/insertion separation, obsolete question responses, save-before-submit ordering and refusal to submit after saving fails. Production build passed; lint completed with existing warnings outside these changes. Real Student JWT delivery, actual image OCR, database reload and single/batch comparisons after deployment remain unverified.

### AI coding standards reconciliation (2026-10-04)

HTTP request/response schemas are separated from routes, and HTTP orchestration delegates to essay use cases with FastAPI-injected dependencies. OCR extraction uses an injected provider and preserves failures and zero confidence. Rubric generation no longer returns a fabricated generic rubric after provider failure; arithmetic validation that still fails after one correction raises a terminal grading validation error. Worker rubric generation requires a dependency from its composition root. Production grading logs retain IDs and counts instead of full rubric/result payloads or student scores. Public HTTP failures use generic messages rather than provider exception text. These changes do not implement the pending frontend/student OCR corrections in Flow 5B.


### AI failure and knowledge-index boundaries (2026-10-04)

Rubric synthesis failures propagate to the HTTP/worker boundary; grading does
not substitute generic checkpoints after a provider failure. Supplied malformed
or unusable reference rubrics are rejected rather than silently regenerated.
Transient rubric-generation dependencies return HTTP 503; validation remains
HTTP 400. The message consumer retains bounded retry/DLQ ownership.

Essay RAG accesses only the knowledge index on the configured pgvector database.
Backend migrations own its schema and must install
`uq_knowledge_chunks_content_hash`; AI runtime does not execute DDL. Embedding
clients are injected by composition roots. Retrieval uses lexical token overlap,
cosine similarity, source quality, and method-diversity/duplicate reranking;
reserved context-budget/hierarchical-fallback settings are documented in README.


### Atomic official rubric index replacement (2026-10-04)

AI ingestion matches `docId` / `questionId` as well as legacy `doc_id` /
`question_id` metadata when replacing a reference. Embedding completes before
storage mutation. Deletion and chunk/vector upsert share one connection and
transaction, serialized per document with a transaction-scoped advisory lock.
A write failure rolls back the index replacement. This does not make Backend
business writes and AI ingestion one distributed transaction.


### Backend contract reconciliation (2026-10-06)

Current backend rejects missing, empty, whitespace-only and legacy placeholder
answers without usable image OCR with HTTP 400 before grading or committing batch
outbox messages. This supersedes older blank-answer behavior descriptions.
OCR failure or empty recognition remains an availability error, not a zero grade.
Batch commands use `job_type: ai.essay.grading`, one message per eligible attempt.

Deploy `20261006050527_AddKnowledgeChunkContentHashUniqueIndex` after the existing
migrations. It replaces the nonunique content-hash index with
`uq_knowledge_chunks_content_hash`. Existing non-null duplicate hashes must be
reconciled before applying it; the migration does not delete duplicates.
EF CLI generated the migration, designer and snapshot. The migration was then
adjusted to add the missing baseline `ExamImportQuestionCorrections.Rubric` column
only when absent and preserve it on rollback because existing databases may
already contain it. The active teacher-reference migration is
`20261004160159_AddTeacherReferenceToAssignmentQuestion`; references to
`20261004103501` in historical runtime evidence are not current deployment instructions.
