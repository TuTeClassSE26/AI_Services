# STEM Math Visual — Đặc tả toàn diện kiến trúc, quy chuẩn SGK, template, hợp đồng tích hợp và nghiệm thu

Ngày cập nhật: **23/10/2026**. Trạng thái: **Tài liệu hợp nhất chính thức (Consolidated Master Document)**.

> [!NOTE]
> Tài liệu này hợp nhất toàn bộ 5 tài liệu thành viên của phân hệ STEM Visual:
> 1. **Kiến trúc & Ràng buộc Pipeline** (Master Architecture Spec)
> 2. **Quy chuẩn vẽ hình Toán THPT chuẩn SGK** (nguồn từ `THPT_VISUAL_DRAWING_RULES.md`)
> 3. **Phạm vi bao phủ Template và Developer Workflow** (nguồn từ `THPT_VISUAL_TEMPLATE_COVERAGE.md`)
> 4. **Hợp đồng tích hợp hệ thống AI Services – Backend – Frontend** (nguồn từ `STEM_VISUAL_AI_BACKEND_CONTRACT.md`)
> 5. **Ma trận nghiệm thu 10 nhóm hình vẽ THPT với 64 ca mục tiêu** (nguồn từ `THPT_VISUAL_10_GROUP_ACCEPTANCE.md`)
>
> Mọi quy tắc domain, wire contract, migration EF Core, quy ước đồ họa và tiêu chí nghiệm thu được bảo toàn đầy đủ tại một nguồn sự thật duy nhất (Single Source of Truth).

---

## 1. Cách sử dụng và thứ tự ưu tiên
- Mục 2–18 là contract hiện hành. Những lựa chọn ghi **cần ADR** chưa phải quyết định production.
- Phụ lục A giữ nguyên contract tam giác đã chốt, áp dụng riêng cho template đó; yêu cầu chung mới về output, storage, version và exposure vẫn phải áp dụng.
- Phụ lục B là chỉ mục test tham khảo, cần bổ sung theo contracts mới; không phải evidence rằng các tests đã tồn tại hoặc pass.
- Phụ lục C là lịch sử lỗi và baseline cũ. Trạng thái lịch sử không tự trở thành acceptance của working tree hiện tại.
- Khi phát hiện xung đột, ghi contract decision và sửa nguồn quy tắc trong tài liệu này trước khi đổi implementation/tests. Không nới expected behavior để làm suite pass.

Một obligation chỉ có một rule ID và một owner. Acceptance phải dẫn rule, revision, positive/negative tests và kết quả thực tế. Số tests, lint pass và demo đẹp không thay thế correctness.

---

## 2. Mục tiêu sản phẩm và ranh giới
Sản phẩm phải hỗ trợ bốn nhóm: **hình học phẳng, đồ thị hàm số, bảng biến thiên và hình học không gian tĩnh**, với phong cách gần SGK, font tiếng Việt/toán học rõ và output dùng được cho web lẫn xuất/in. Mỗi nhóm được bật theo supported templates đã nghiệm thu, không hứa hỗ trợ mọi bài Toán.

Teacher review quyết định candidate nào được dùng. AI-service chỉ phát artifact đã kiểm chứng ở trạng thái `REVIEW_REQUIRED`; `completed` không đồng nghĩa `approved` hoặc `published`.

### 2.1 Kiến trúc triển khai hiện hành

**Quyết định hợp đồng FIG-01 — câu có hình chứa dữ kiện:** Luồng `AI_FIGURE_DATA_QUESTIONS` hiện chọn một số slot ngay tại blueprint, tạo `figureSource` trước rồi tạo câu hỏi đọc dữ kiện từ hình. Đây là nhánh tạo câu hỏi đã triển khai; CORE-01 bên dưới áp dụng cho **visual job sau khi câu hỏi đã chốt**, không phủ định nhánh figure-first này. `visualRole=data` có nghĩa hình là nguồn dữ kiện bắt buộc; `visualRole=none` là câu thường. Chi tiết cú pháp, fallback và giới hạn nằm trong `AI_FIGURE_DATA_QUESTIONS.md`.

```text
Blueprint Toán → chọn slot phù hợp trong hạn mức 10–30%
  → tạo figureSource → tạo/kiểm tra câu hỏi đọc hình
  → nếu không đạt: chuyển thành câu thường, giữ số câu
Question Generation hoàn tất
  → mọi verification, retry và final assignment quality gates
  → immutable final question snapshot
  → Backend cấp identity/version, policy và operation identity
  → independent Visual Job
  → Trust → Need/Exposure/Capability → Extract → Validate Data
  → Requirement → Spec → Validate Spec → Render
  → Verify Structure/Layout → Verify Semantics → Verify Leakage
  → Atomic Storage → REVIEW_REQUIRED
  → Teacher Approval → Backend Publish Gate
```

Hạn mức 10–30% là **số slot được thử** khi có chủ đề phù hợp, không là cam kết tỷ lệ SVG cuối. Câu không khớp topic, `figureSource` không parse được, câu không qua verification/kiểm tra lộ dữ kiện hoặc visual job thất bại đều có thể làm số hình hiển thị thấp hơn mức này, kể cả bằng 0. Backend đặt policy `required` cho câu `data`; thiếu hình đã duyệt thì không publish câu phụ thuộc hình. Không đếm visual `UNSUPPORTED`, `FAILED` hoặc chưa duyệt như hình đã tạo.

Routing hiện chỉ chạy cho môn Toán từ lớp 6: `topic` từ yêu cầu cần đạt/mục kiến thức được so từ khóa để chọn family. Bảng biến thiên, bảng xét dấu và đồ thị là nhóm ưu tiên; trục số, tập hợp số, nửa khoảng, sơ đồ Venn và một số hình học là nhóm tùy chọn trừ khi topic yêu cầu đọc hình. Với N câu, số slot tối thiểu là `ceil(0.1N)`, tối đa `max(1, floor(0.3N))`; chỉ lấy slot thật sự khớp family, không ép câu không phù hợp thành câu có hình. Từ “tập hợp” chung hoặc bài toán lực lượng tập chưa tự bảo đảm match Venn/cardinality.

**CORE-01:** Visual job độc lập không gọi lại upstream để repair, không thay stem/choices/statements/reference hoặc grading status. Nhánh figure-first của Question Generation tạo câu có `visualRole`/`figureSource` trước khi final quality gates; events Assignment v1 giữ routing/schema version hiện hành và mang hai trường này theo hợp đồng đã triển khai. Snapshot adapter nhận final `GeneratedMcq`, `GeneratedTrueFalse`, `GeneratedEssay`; context visual chỉ chứa metadata cần thiết như locale/options, không cần TeacherRequest để quyết định capability.

**CORE-02:** Reference được bảo toàn cho audit/teacher preview, không là nguồn givens cho student visual. V1 không độc lập chấm lại toàn bộ reference. Upstream reference sai dù status passed là limitation phải công bố; không được tuyên bố full question/reference correctness từ visual gates.

### 2.2 Hướng nâng cấp có điều kiện

```text
Blueprint/RAG → Structured Problem Data → Mathematical Validation
                                    ├→ Question
                                    ├→ Reference
                                    └→ Visual
```

Shared Problem Data trước Question là kiến trúc tương lai, không phải dependency ngầm của nhánh hiện hành. Chỉ triển khai sau task/ADR riêng: typed upstream schemas, reviewer data revision contract, regeneration semantics, compatibility và benchmark. Reviewer thay facts phải đổi data revision, reverify question/reference và invalidate visual cũ. Không trộn hai flow trong cùng release mà thiếu migration.

---

## 3. Phạm vi và capability registry
Bảng accepted templates chính thức cho Toán THPT (đồng bộ giữa AI-Services và Backend `AcceptedTemplates`):

| Template ID | Version | Capability / Domain | Phạm vi bài toán Toán THPT hỗ trợ | Trạng thái |
|---|---|---|---|---|
| `right_triangle_two_legs_hypotenuse_v1` | 1 | `plane_geometry` (`math.geometry2d`) | Tam giác vuông với 2 cạnh góc vuông cho trước, góc vuông $90^\circ$, tìm cạnh huyền | Production accepted |
| `general_triangle_v1` | 1 | `plane_geometry` (`math.geometry2d`) | Tam giác thường / tù / nhọn (SAS: 2 cạnh kề và góc xen giữa, góc $\ne 90^\circ$; SSS), tính cạnh đối diện hoặc các cạnh | Production accepted |
| `solid_geometry_v1` | 1 | `solid_geometry` (`math.solid_geometry`) | Hình học không gian: chóp ($S.ABCD, S.ABC$), tứ diện, lăng trụ, hình hộp/lập phương, phân biệt nét liền và nét đứt (`stroke-dasharray="6,4"`) | Production accepted |
| `function_graph_v1` | 1 | `function_graph` (`math.function_graph`) | Đồ thị hàm số bậc nhất ($y=ax+b$) và parabol bậc hai ($y=ax^2+bx+c$), hệ trục $Ox, Oy$, đỉnh $I$, đường dóng nét đứt | Production accepted |
| `variation_table_v1` | 1 | `variation_table` (`math.variation_table`) | Bảng biến thiên 3 dòng chuẩn SGK ($x, y', y$ với điểm tới hạn, dấu đạo hàm $+/ -/ 0$, mũi tên biến thiên $\nearrow, \searrow$) | Production accepted |

**Bổ sung hiện hành của nhánh figure-first, chưa được nâng thành production acceptance theo CAP-01/OUT-05:** `number_line_v1` (`math.number_line`), `venn_diagram_v1` (`math.venn`) và `venn_cardinality_v1` (`math.venn_cardinality`) có parser, spec và mục `AcceptedTemplates` ở Backend. Các mẫu này chỉ nhận grammar tường minh; cấu hình cho phép và test cục bộ không chứng minh teacher review hay tính đúng cho mọi câu. G3 bỏ hàng kết quả trục số/vùng tô Venn khi câu thường yêu cầu học sinh tạo kết quả; chỉ giữ chúng khi `figureSource` mang dữ kiện hình. Venn lực lượng hai tập đã có một ca kiểm SVG không lộ đáp án, vẫn cần bộ fixture độc lập và nghiệm thu tích hợp trước khi coi là accepted.

| Capability | Supported Templates | Mở rộng sau nghiệm thu | Ngoài release này |
|---|---|---|---|
| `plane_geometry` | `right_triangle_two_legs_hypotenuse_v1`, `general_triangle_v1` | Đường tròn, đa giác, vector, hệ thức lượng khác | Dựng hình tùy ý, constraints chưa công bố |
| `function_graph` | `function_graph_v1` (bậc nhất, parabol bậc hai) | Bậc ba, phân thức hữu tỉ bậc 1/1, bậc 2/1 | Hàm ẩn, tham số, từng khúc (piecewise) |
| `variation_table` | `variation_table_v1` (bảng 3 dòng xác định từ hàm bậc 1, bậc 2) | Bậc 3, phân thức, hàm lượng giác | Bảng biến thiên là đáp án của câu hỏi "Lập BBT..." (bị chặn bởi Gate G9) |
| `solid_geometry` | `solid_geometry_v1` (chóp, tứ diện, lăng trụ, hộp) | Thiết diện, khối tròn xoay (nón, trụ, cầu) | Dynamic 3D/editor, hình chiếu không kiểm chứng |

**CAP-01:** Registry versioned là nguồn capability duy nhất, gồm: capability ID, template ID/version, schema versions, supported grammar/forms/constraints, roles, scale modes, extractor, validators, compiler, renderer và exposure policy. Enum hoặc keyword không chứng minh runtime support.

**CAP-02:** `geometry2d` legacy và `plane_geometry` phải có mapping/migration rõ. Existing payload/hash không bị silently rewrite. Chốt normalized representation tại adapter versioned; golden compatibility tests giữ dữ liệu cũ đọc được. Không để hai IDs cùng semantics được chọn tùy tiện giữa stages.

**CAP-03:** Keywords chỉ là candidate routing. Supported decision phải có parsed evidence đúng template. Unparsed mathematical clauses, extra givens/claims, ambiguous ownership hoặc unsupported constraints phải fail closed. Input hợp lệ ngoài grammar trả `UNSUPPORTED`; input thuộc grammar nhưng mâu thuẫn/invalid trả typed failure.

Ngoài sản phẩm đợt này: animation, visual editor, photorealistic generation, Lý/Hóa, dynamic geometry. Direct image generation không là canonical renderer cho Math correctness; nếu thử nghiệm thì là nhánh riêng, không bypass deterministic gates.

---

## 4. Need, exposure, capability và policy
**DEC-01:** Tách bốn kết quả: `need` (required/optional/unknown), `exposure` (allowed/forbidden/ambiguous), `capability` (supported/unsupported/invalid), `policy` (OFF/AUTO/REQUIRED). Không suy need từ renderer support hoặc policy OFF.

Thứ tự: verify trust → xác định dependencies và intent → exposure → capability → áp policy. Có thể short-circuit provider calls sau decision nhưng không làm mất unknown necessity. Parsing evidence được reuse; không parse khác nhau giữa assessor/extractor/validator.

| Tình huống | Outcome | Necessity | Downstream |
|---|---|---|---|
| Hash/source integrity fail, AUTO/OFF | `BLOCKED_BY_QUESTION` | null; is_required null | Không extract/render |
| Hash/source integrity fail, REQUIRED | `BLOCKED_BY_QUESTION` | required; is_required true | Không extract/render |
| Trusted nhưng upstream status/content không eligible | `BLOCKED_BY_QUESTION` | Need đã xác định hoặc unknown; REQUIRED luôn required | Không render |
| Đề tự đủ, không phụ thuộc hình; AUTO | `NOT_REQUIRED` | optional | Không gọi providers, kể cả bài hình học |
| Đề tự đủ nhưng giáo viên yêu cầu hình; REQUIRED | `PENDING` nếu template hỗ trợ | required theo yêu cầu giáo viên | Chạy các gate và đưa hình vào review |
| Trusted, OFF, need optional hoặc absent | `DISABLED` hoặc legacy `NOT_REQUIRED` theo event migration ADR | optional | Không render; không đổi source status |
| OFF và dependency required hoặc policy semantics đã yêu cầu hình | `DISABLED` | required | Backend không cho publish thiếu hình |
| AUTO/REQUIRED, scope được nhận diện nhưng chưa có template | `UNSUPPORTED` | Theo dependency; REQUIRED là required | Không render |
| Template data invalid/ambiguous | `FAILED` hoặc `BLOCKED_BY_QUESTION` theo stage | Preserve resolved need | Typed finding; không sửa đề |
| Visual là requested answer, exposure forbidden | `NOT_REQUIRED` nếu đề tự đủ; `BLOCKED_BY_QUESTION` nếu dependency chưa giải quyết | Theo dependency | Không tự gắn đáp án |
| Exposure ambiguous | `BLOCKED_BY_QUESTION` | Unknown nếu chưa xác định | Teacher action, không render |
| Supported + exposure allowed + AUTO/REQUIRED | `PENDING` → stages | optional/required | Render nếu gates pass |

OFF legacy mapping là quyết định cần chốt trước thay event semantics; các invariants trust/required không được thay. Error/detail code cho exposure và ambiguity cần bổ sung vào visual event schema versioned, không tự sửa Assignment v1.

**DEC-02:** Không trả `NOT_REQUIRED` chỉ vì thiếu keywords hình học 2D. Ví dụ “Cho đồ thị…”, “Cho bảng biến thiên…”, “Cho tứ diện…” phải đi qua capability/dependency classification trước.

**DEC-03:** Phân biệt “Cho bảng biến thiên…” (provided data có thể required), “Lập bảng biến thiên…” (requested answer), “Vẽ đồ thị…” và “Dựa vào đồ thị…”. Với câu tìm nghiệm/cực trị/tiệm cận, đường cong hoặc arrows có thể tự tiết lộ đáp án dù không có numeric annotation; template phải quy định permitted exposure. Không chỉ blacklist final answer digits.

**DEC-04 — nguồn dữ kiện hình:** Với `visualRole=data`, G2–G3 và kiểm tra ngữ nghĩa đọc `snapshot.visual_source = figureSource`; `stem` là nội dung học sinh thấy và phải nhắc tới hình nhưng không chép dữ kiện ẩn. `figureSource` nằm trong snapshot/hash và chỉ dành cho service/giáo viên. Với câu thường, `visual_source = stem`. `figureSource` có đủ dữ kiện để vẽ **không** đồng nghĩa mọi dữ kiện hoặc kết quả suy ra từ nó đều được phép hiển thị. G9 phải xét câu hỏi yêu cầu tìm gì trước khi phát hình. Không lấy reference/đáp án làm nguồn vẽ.

---

## 5. Shared DTOs, identities và source integrity
**DAT-01 — Snapshot:** Immutable, versioned, strict nested DTO; bảo toàn stem, choices/statements IDs, reference/checkpoints, verification status và business/temporary identity. Missing required reference theo upstream contract, blank content, duplicate IDs hoặc extra nested fields phải reject. MCQ/TF/Essay phải JSON round-trip.

**DAT-02 — Trust:** Artifact loader dùng object reference được access layer cho phép; verify raw bytes SHA-256 trước deserialize; tiếp theo verify schema/version và canonical snapshot hash. File bytes checksum đúng không thay canonical hash; hash tự nhất quán trong file không thay expected identity từ caller. Không lấy arbitrary local path/network URL ngoài storage resolver policy. Không log private reference.

**DAT-03 — Canonicalization:** ADR chốt JSON sorting, Unicode normalization, number/unit representation và fields tham gia hash. Không dùng Python object repr hoặc tùy ý float formatting. Snapshot hash bao gồm content/reference/status/identity theo contract, loại trừ chính field hash. Golden vectors chứng minh equivalent serialization và material changes. Bảo toàn original text/provenance dù normalized để compare.

**DAT-04 — Problem Data:** Phân biệt candidate và validated. Objects/constraints/unknowns/claims có typed IDs, semantic keys, source spans hoặc supplied artifact provenance. Claims TF không được promoted thành given; derived facts có nguồn và exposure riêng. ID duy nhất không chứng minh semantic uniqueness.

**DAT-05 — Requirement:** Frozen capability/template identity, exact problem/snapshot binding, required semantic inventory, label roles, forbidden facts, scale, audience, layout/output limits. Repair không thêm role, primitive hoặc nới forbidden rules.

**DAT-06 — Spec:** Restricted typed union theo capability; references có kind/cardinality/owner; inventory bijection. Render IDs là identifiers, không mang mathematical semantics. Không infer unknown owner từ tên như `s_BC`. Geometry/spec/layout numbers hữu hạn và trong limits.

**DAT-07 — Binding:** Snapshot hash + question identity/version + problem revision/hash + requirement revision/hash + spec revision/hash + template/schema versions phải nhất quán xuyên stages. Numeric version bằng nhau không đủ nếu owner/hash khác. Deep freeze tại validated boundaries; repair tạo object mới và downstream revalidate.

Production phải có persisted question ID/version. Local preview có thể temporary identity `(assignmentJobId, sequence, snapshotHash)` được đánh dấu rõ; không publish trước Backend mapping. Visual ID/version được Backend cấp; source visual identity chỉ là precondition, không là quyền tự cấp `sourceVersion + 1`.

---

## 6. Stage contracts và failure routing
| Gate | Input → output | Điều kiện pass | Failure responsibility |
|---|---|---|---|
| G0 | Request/source/options → resolved context | Source exactly-one, schemas/policy/operation hợp lệ | Loader/schema typed failure |
| G1 | Snapshot → trusted eligible snapshot | Checksums/hash/identity/completeness/status đúng | Block question; null trust semantics |
| G2 | Trusted snapshot → decision + template evidence | Need/exposure/capability phân biệt | Decided hoặc typed invalid finding |
| G3 | Evidence → validated Problem Data | Facts hai chiều, no extra/omitted math clause | Block extraction, không sửa upstream |
| G4 | Validated data → frozen requirement | Inventory/roles/exposure/scale đóng | Requirement failure |
| G5 | Data + requirement → validated spec | Typed refs, bijection, labels/geometry/layout anchors | Bounded spec repair |
| G6 | Spec + pinned renderer config → bytes + render manifest | MIME/content/size/budget, safe output | Render failure; transient retry cùng spec |
| G7 | Actual output + requirement/spec → structure/layout report | Required primitives/labels/markers thực sự hiện, layout đọc được | Visual verification failure |
| G8 | Trusted bindings + actual output → semantic report | Owner/value/unit/relation và snapshot link đúng | Consistency failure |
| G9 | Exposure rules + actual output → leakage report | Không forbidden fact qua content/metadata/attributes | Leakage failure |
| G10 | Passed reports + artifacts → durable manifest | Atomic immutable commit, exact hashes/version | Storage failure; không completed |
| G11 | Exact candidate + actor action → approval | Permissions, current snapshot, valid reports | Backend conflict/stale/unauthorized |
| G12 | Approval + necessity → publish | Pin approved exact version; required visual hiện hữu | Backend blocks publish |

**ERR-01:** Mỗi failure giữ stage, gate, rule ID, error/detail code, retryable, finding owner và safe artifact refs. Report DTO phải chứa codes mà pipeline đọc. Không phát generic TRANSPORT cho lỗi domain đã biết. Malformed XML/numbers/missing files là expected input failures; không uncaught exception.

**ERR-02:** Terminal events serialize nullable necessity, outcomes round-trip qua consumer/publisher. `FAILED`, `UNSUPPORTED`, `DISABLED`, `NOT_REQUIRED`, `BLOCKED_BY_QUESTION`, `STALE` kết thúc pending đúng contract. Không phát completed với missing/duplicate/failed mandatory G7–G9.

---

## 7. Quy chuẩn vẽ hình Toán THPT (Chuẩn SGK)

> **Renderer hiện hành:** native SVG viết bằng Python (`native_svg_renderer.py`, class `NativeSvgRenderer`), không dùng TikZ/LaTeX, Docker image hay compiler. Các đoạn nhắc TikZ/dvisvgm trong log và kết quả có ngày bên dưới là lịch sử của baseline cũ.

Tài liệu này đồng bộ bộ quy ước SGK do người dùng cung cấp với các gate và template hiện có. Đây là tiêu chí thiết kế và kiểm thử, **không phải tuyên bố rằng mọi dạng hình bên dưới đã được hỗ trợ**. Phạm vi parser và template thực tế nằm trong Mục 8 (Danh mục template bao phủ).

### 7.Thứ tự ưu tiên

1. **Đúng toán học:** tọa độ, dấu, miền xác định, quan hệ vuông góc/song song, cạnh thấy/khuất và điểm thuộc hình phải đúng dữ kiện.
2. **Không lộ lời giải:** chỉ ghi dữ kiện đã cho. Không ghi giá trị, nghiệm, tiêu điểm, tiệm cận, giao điểm, thiết diện hoặc tính chất mà đề yêu cầu học sinh tìm/chứng minh, kể cả khi hệ thống tính được chúng để dựng hình. Ký hiệu ẩn như `?` chỉ dùng khi template cho phép.
3. **Dễ đọc:** nhãn không chồng nét hoặc nhau, có đủ khoảng trắng, nét phụ phân biệt với nét chính.
4. **Thống nhất SGK:** nền trắng hoặc trong suốt khi đặt trên nền trắng; nét đen, font Latin Modern được nhúng vào SVG; không thêm màu, lưới, khung, bóng hoặc hiệu ứng trang trí.

Nếu không đủ dữ kiện để dựng đúng hoặc để bảo đảm không lộ đáp án, trả trạng thái `UNSUPPORTED`, `AMBIGUOUS` hoặc `FAILED` theo gate tương ứng. Không tự điền số đo hay quan hệ hình học. Hình ước lệ chỉ mô tả các quan hệ đã cho; kích thước trên giấy không được hiểu là số đo thực.

### 7.Quy tắc chung

| Thành phần | Quy tắc áp dụng |
| --- | --- |
| Điểm, đường, mặt | Điểm dùng chữ hoa; đường thẳng dùng chữ thường hoặc `Δ`; mặt phẳng dùng `(P)`, `(ABC)` hoặc ký hiệu đã cho. Giữ tên trong đề. |
| Nét | Biên/cạnh thấy là nét liền; nét khuất, đường chiếu, trục đối xứng, tiệm cận là nét đứt khi cần. Xác định cạnh khuất theo phép chiếu và bề mặt che khuất, không chỉ theo vị trí “ở phía sau”. |
| Ký hiệu | Chỉ thêm góc vuông, vạch cạnh bằng nhau, dấu song song và mũi tên vectơ khi quan hệ đã được cho hoặc là hệ quả được phép thể hiện. Không đánh dấu kết luận cần chứng minh. |
| Tỷ lệ | Dùng cùng tỷ lệ hai trục cho hình học tọa độ và conic khi hình dạng/khoảng cách quan trọng. Đồ thị hàm số có thể dùng tỷ lệ khác hai trục nhưng phải giữ đúng tọa độ, dấu và đặc trưng. |
| Nhãn | Dịch **nhãn** khi bị chồng; không dịch điểm toán học. Chỉ ghi số liệu và đơn vị có trong đề. |
| Đầu ra | SVG vector đơn sắc qua renderer và gate kiểm tra. PDF không phải định dạng đầu ra của pipeline hiện tại. |

Các giá trị 0.8–1.0 pt cho nét chính, 0.5–0.7 pt cho nét phụ và 2–3 pt cho chấm điểm trong bản quy tắc gốc là **mục tiêu thị giác**, không phải hằng số hiện hành: renderer đang dùng hệ tọa độ SVG/bp và verifier kiểm tra thuộc tính cụ thể của profile đó. Không đổi kích thước riêng lẻ khi chưa cập nhật đồng thời renderer, verifier và golden tests.

### 7.Quy tắc theo nhóm

| Nhóm | Điều kiện toán học và trình bày | Giới hạn cần nhớ |
| --- | --- | --- |
| Oxy, điểm, vectơ | `Ox` sang phải, `Oy` hướng lên; `O` tại giao trục. Điểm theo tọa độ thật; vectơ đi từ điểm đầu đến điểm cuối. Đường chiếu dùng nét đứt nếu có. Mặc định không vẽ lưới. | Template tọa độ có đường gióng và mũi tên; các trục `curve_axis_x/y` của đồ thị và conic được thêm đầu mũi tên/nhãn trong `spec_generator.py`. Không thêm vạch đơn vị tùy ý. |
| Đồ thị hàm số | Đường liên tục phải trơn; cắt nhánh tại tiệm cận/ngoài miền xác định; tiếp tuyến đúng đạo hàm; đầu mút đóng/rỗng theo dấu `≤/<`. Tiệm cận nét đứt. | Chỉ vẽ loại hàm parser chấp nhận. Không ghi cực trị/nghiệm nếu chính là đáp án cần tìm. |
| Hình phẳng | Đường cao vuông góc cạnh hoặc đường kéo dài; trung tuyến đến trung điểm; phân giác chia đôi góc; tiếp tuyến đường tròn vuông góc bán kính. | Không suy ra quan hệ từ một hình ước lệ. |
| Bảng biến thiên, xét dấu | Mốc `x` tăng dần; dấu đạo hàm khớp mũi tên; phân biệt nghiệm `0` với điểm loại `||`; không ghi giá trị hàm ở điểm ngoài miền xác định. | Cấu trúc bảng xét dấu tùy biểu thức, không ép ba hàng `x, y', y`. Không điền kết quả nếu đề yêu cầu lập bảng. |
| Miền nghiệm/tích phân | Biên liền cho `≤, ≥`, biên đứt cho `<, >`; chọn đúng phía và giao miền. Nếu gạch miền bị loại, phải giữ quy ước này trong toàn hình và ghi rõ trong đặc tả. | Miền tích phân tổng quát và miền phi tuyến chưa có template hoàn chỉnh. |
| Hình không gian, Oxyz | Phép chiếu phải giữ quan hệ thuộc mặt, giao tuyến và song song. Cạnh khuất chỉ đứt ở đoạn thực sự bị che. Ba trục Oxyz biểu diễn hệ vuông góc trong không gian dù không vuông trên giấy. | Không dùng góc biểu kiến 2D làm số đo góc 3D. Thiết diện tổng quát chưa được hỗ trợ. |
| Khối tròn xoay | Đáy nằm ngang biểu diễn bằng elip; cung trước liền, cung khuất đứt; bán kính từ tâm đến biên, đường kính đi qua tâm; đường cao vuông góc đáy. | Dạng hiện có là sơ đồ ước lệ, không phải mô hình giao cắt 3D tổng quát. |
| Đường tròn lượng giác | Tâm `O`, bán kính một đơn vị, chiều góc dương ngược chiều kim đồng hồ; `cos` theo hoành độ, `sin` theo tung độ. | Chỉ đánh dấu góc/giá trị được cho hoặc được phép thể hiện. |
| Conic | Elip có hai trục đối xứng; hyperbol có hai nhánh và tiệm cận đúng; parabol có đỉnh, trục, tiêu điểm/đường chuẩn đúng công thức. Hai trục dùng cùng tỷ lệ nếu bảo toàn hình dạng. | Chỉ thêm tiêu điểm, đỉnh, tiệm cận và nhãn khi đó là dữ kiện hoặc không lộ điều cần tìm. Renderer hiện chưa vẽ đủ mọi thành phần này. |
| Toán ứng dụng | Giản lược vật thể thành quan hệ toán học; mặt đất ngang, tường/cột đứng, chiều cao vuông góc nền; góc nâng/hạ lấy với phương ngang. | Không thêm chi tiết trang trí hoặc quỹ đạo ngoài mô hình được parser hỗ trợ. |

### 7.Áp dụng trong pipeline

- `need_assessor.py` quyết định có cần hình và template có nhận diện được hay không. Một chủ đề nằm trong bảng trên **không** tự động thành `SUPPORTED`.
- `problem_extractor.py` và `problem_validator.py` kiểm tra dữ kiện/quan hệ; `requirement_builder.py` đánh dấu yếu tố cần có và giá trị không được lộ.
- `spec_generator.py` dựng hình từ dữ kiện; `spec_validator.py` kiểm tra schema, ràng buộc và nhãn. `native_svg_renderer.py` vẽ SVG bằng Python thuần rồi áp style SGK đơn sắc với font Latin Modern ghim phiên bản.
- Các gate G7–G9 và `strict_svg_verifier.py` kiểm tra SVG, số phần tử và chống lộ đáp án. Gate G9 không thể tự suy luận mọi lời giải toán; mỗi template mới vẫn cần test cho câu hỏi hỏi đúng yếu tố hình có thể tiết lộ.
- Backend chỉ chấp nhận `template_id` và phiên bản trong `AcceptedTemplates`. Hình hiện được backend tự gắn `APPROVED` khi kết quả hoàn thành hợp lệ và còn khớp phiên bản câu hỏi; giáo viên xem/xóa/tạo lại trên giao diện.

### 7.Việc cần làm khi mở rộng hoặc sửa template

1. Thêm ví dụ được hỗ trợ, ví dụ nhập nhằng, và câu hỏi yêu cầu tìm yếu tố dễ lộ đáp án.
2. Cập nhật parser, extractor, validator, generator, renderer, verifier và allowlist nếu cần; không đánh dấu “đã hỗ trợ” chỉ vì parser nhận dạng.
3. Kiểm tra vị trí/tọa độ, nét liền/đứt, nhãn và G9 bằng test trên `VisualSpec` lẫn SVG. Với hình ước lệ, kiểm tra quan hệ thay vì độ dài giả định.
4. Cập nhật ma trận bao phủ và ghi rõ các giới hạn còn lại.

---

## 8. Danh mục template và ma trận bao phủ theo chuyên đề Toán THPT

Tài liệu này đặc tả chi tiết phạm vi các dạng hình vẽ Toán học bậc Trung học Phổ thông (THPT) đã được hỗ trợ trong hệ thống AI STEM Visual.

Quy tắc toán học, trình bày và giới hạn chung được đồng bộ tại Mục 7 (Quy chuẩn vẽ hình SGK). Bảng dưới đây mô tả **phạm vi nhận dạng theo template**, không bảo đảm mọi chi tiết SGK đều đã có trên SVG.

Taxonomy G1–G10 và 64 ca nghiệm thu mục tiêu nằm tại Mục 16 (Ma trận nghiệm thu 64 ca). Các mã nhóm này khác mã gate G0–G12 của pipeline. Chỉ tiêu 64 ca chưa có nghĩa mọi tiểu loại đã qua kiểm thử hoặc đã được renderer hỗ trợ.

> [!IMPORTANT]
> **Nguyên tắc "Được hỗ trợ" (Supported)**:
> Một dạng bài toán chỉ được coi là hỗ trợ khi và chỉ khi toàn bộ chuỗi mắt xích sau hoạt động đồng nhất và đã vượt qua kiểm thử:
> 1. **Parser đề bài**: Nhận diện chính xác cú pháp toán học tường minh từ văn bản đề (Snapshot Stem).
> 2. **Kiểm định dữ liệu (Gate G3)**: Trích xuất đúng số liệu hình học, không suy diễn kích thước vô căn cứ.
> 3. **Bộ sinh đặc tả (Spec Generator)**: Tạo cấu trúc hình học `VisualSpec` chuẩn xác.
> 4. **Bộ vẽ hình (Native SVG Renderer)**: Vẽ trực tiếp SVG chuẩn SGK bằng Python từ `VisualSpec` đã kiểm tra.
> 5. **Bộ kiểm duyệt chất lượng & an toàn (Gates G7–G9)**: Kiểm tra cấu trúc SVG, hình học thuộc phạm vi gate và các dạng lộ đáp án mà requirement xác định. Vẫn cần test theo từng loại câu hỏi; các gate không chứng minh tính đúng đắn của mọi bài toán.
> 6. **Backend Allowlist**: Danh mục mẫu được cấu hình cho phép trong `Backend`.

---

### 8.1. Nguyên Tắc An Toàn Toán Học & Tiêu Chuẩn Thẩm Mỹ

1. **Chuẩn đồ họa SGK Việt Nam**:
   - Màu sắc đơn sắc (đen trắng hoặc thang xám nhẹ), nền trong suốt/trắng.
   - SVG cuối dùng nét đen, font Latin Modern được nhúng, nhãn đỉnh in hoa ($A, B, C...$). Kích thước nét/điểm là token của renderer và verifier, chưa phải chuẩn pt thống nhất cho mọi hình.
   - Ký hiệu góc và cạnh khuất chỉ xuất hiện ở các template có dữ kiện và logic dựng tương ứng; cần kiểm tra trên từng hình.
2. **Không tự ý bịa số liệu**:
   - Nếu template có phép dựng tọa độ/độ dài chính xác, hình phải giữ đúng các số liệu đó. Các hình ước lệ không được diễn giải theo tỷ lệ thật.
   - Với các bài toán ước lệ (Schematic), hình vẽ chỉ mang tính chất minh họa trực quan trực tiếp theo cấu trúc giả thiết, không ép số đo giả định.
3. **Chống lộ đáp án (Gate G9)**:
   - Nếu đề bài yêu cầu học sinh *"Tính diện tích"*, *"Lập bảng biến thiên"* hay *"Tìm thiết diện"*, hệ thống chỉ vẽ hình minh họa đề bài ban đầu, **tuyệt đối không vẽ sẵn lời giải hay điền kết quả cần tìm** lên hình vẽ.

---

### 8.2. Bảng Ma Trận Bao Phủ Theo Chuyên Đề Toán THPT

#### 8.2.1. Ma trận mở rộng G01–G12 và trạng thái nghiệm thu

G01–G12 dưới đây là **bộ mã phạm vi mới do sản phẩm đề xuất**, không phải G1–G10 trong `taxonomy.py` hoặc các gate G0–G12. Chưa đổi wire/audit taxonomy sang bộ mã này. `GAP` nghĩa là còn biến thể chưa triển khai hoặc chưa có bằng chứng qua toàn bộ G2–G9; `UNVERIFIED` nghĩa là có code mẫu nhưng thiếu bộ fixture độc lập và kiểm thử negative. Không suy `PASS` từ tên parser, Backend allowlist hoặc số test tổng.

| Mã | Phạm vi cần đạt | Code hiện có / khoảng trống chính | Trạng thái toàn nhóm |
|---|---|---|---|
| G01 | Trục số, tập hợp, khoảng/đoạn, bất phương trình một ẩn, giao/hợp/hiệu, chấm đặc/rỗng | `number_line_v1` có khoảng hữu hạn/vô hạn và phép toán hai khoảng tường minh; bất phương trình một ẩn tổng quát, nhiều tập và điểm kết quả đơn chưa được nghiệm thu | GAP |
| G02 | Tam giác, tứ giác, đa giác, đường cao/phân giác/trung tuyến, đường tròn | Có triangle/schematic/round templates; phép dựng đa giác và quan hệ phẳng tổng quát còn thiếu | GAP |
| G03 | Vectơ 2D, cộng vectơ, hình bình hành, hình chiếu, góc | Có `vector_coordinate_v1`; chưa đủ các phép dựng vectơ theo mọi biến thể | GAP |
| G04 | Đường thẳng, parabol, bậc 3/4, phân thức, mũ/log/lượng giác | Có `function_graph_v1`, `extended_graph_v1`, `piecewise_graph_v1`; cần fixture và oracle riêng cho từng family/miền xác định/leakage | GAP |
| G05 | Đường tròn, elip, hypebol, parabol, tiêu điểm/tiếp tuyến | Có conic/line-circle templates; tiêu điểm, tiếp tuyến và mọi biến đổi chưa đầy đủ | GAP |
| G06 | Giao nửa mặt phẳng, đa giác miền nghiệm, miền tích phân, tô vùng | Có `linear_region_v1`, `linear_system_v1`; miền tích phân và diện tích phi tuyến chưa có | GAP |
| G07 | Tứ diện, chóp, lăng trụ, hộp, thiết diện, giao tuyến | Có solid/section templates cho cấu hình tường minh; thiết diện/giao tuyến tổng quát thiếu | GAP |
| G08 | Song song/vuông góc 3D, góc nhị diện, hình chiếu, khoảng cách | Có `pyramid_relations_v1` cho vài cấu hình; góc nhị diện/khoảng cách và quan hệ tổng quát thiếu | GAP |
| G09 | Điểm, vectơ, đường/mặt/mặt cầu Oxyz | Có `coordinate_space_v1` cho dữ kiện tường minh; quan hệ và giao cắt Oxyz tổng quát thiếu | GAP |
| G10 | Trụ, nón, nón cụt, cầu, chỏm cầu, khối do quay miền phẳng | Có round schematic cho trụ/nón/cầu; nón cụt, chỏm cầu, khối quay và khối ghép thiếu | GAP |
| G11 | Lưới, hình lặp/ghép theo quy luật, đa giác, sơ đồ cây | Chưa có template riêng được nối đủ G2–G9 | GAP |
| G12 | Đường tròn lượng giác, bảng biến thiên/xét dấu, sơ đồ Venn | Có round/variation/sign/Venn templates và Venn lực lượng **hai tập đủ bốn dữ kiện**; ba tập có lực lượng, dữ kiện thiếu và nhiều vùng trong một câu còn thiếu | GAP |

Để chuyển **một biến thể** sang PASS: công bố grammar và exposure, có fixture dương và âm độc lập, kiểm `ProblemData`, `VisualSpec` và actual SVG qua G7–G9, kiểm visual job và Backend binding/approval, ghi revision và lệnh/kết quả thực tế. Chỉ chuyển **cả nhóm** sang PASS khi mọi biến thể trong cột phạm vi cần đạt có evidence tương ứng. Ma trận này là backlog nghiệm thu, chưa phải chứng nhận đã triển khai toàn bộ G01–G12.

**Evidence cục bộ ngày 23/10/2026, working tree chưa đóng revision:** `python -m pytest tests/unit/services/stem_visual/test_expanded_visual_families.py tests/unit/test_figure_first.py -q` → 84 passed; Ruff trên các file STEM Visual thay đổi → passed. Có ca dương/âm kiểm việc câu thường không nhận hàng kết quả trục số hoặc vùng tô Venn, trong khi `visualRole=data` vẫn giữ dữ kiện hình. Ca Venn lực lượng 42/23/19/8 kiểm spec chỉ có số đã cho, TikZ/Trusted SVG output và G7–G9 cục bộ; dữ kiện mâu thuẫn, thiếu hoặc lặp số lực lượng bị từ chối. Đây là evidence cho **một số biến thể** G01/G12, chưa có broker/Backend/Frontend acceptance hoặc PASS của toàn nhóm. Các nhóm G02–G11 chưa được nghiệm thu bởi lần chạy này.

**Đối chiếu catalog KNTT:** [acceptance_catalog.md](acceptance_catalog.md) là fixture độc lập 158 ca L1/L3 cho lớp 10–12, không thay ma trận G01–G12 hay taxonomy 64 ca. `python -m tools.acceptance_catalog_eval` đọc riêng *Đề LaTeX* và kỳ vọng có hình, không nạp Expected/Oracle vào pipeline. Chạy cục bộ ngày 23/10/2026 sau sửa grammar/đơn vị: 52 `SPEC_GENERATED`, 4 `NOT_REQUIRED`, 102 `UNSUPPORTED`, 0 `FAILED`. Với image `tuteclass-stem-tex:local` theo immutable ID, 52 spec qua TikZ/dvisvgm và G7–G9 cục bộ; `renderer_actual` ghi engine thực tế từng ca. Báo cáo JSON trong `artifacts/acceptance_catalog_tikz_eval.json` có fingerprint catalog/evaluator/file set chính và mã từng ca. Kết quả chỉ là triage: 56 `UNVERIFIED`, 102 `GAP`, **0 ca được ghi PASS**. Các ca trục số `T10-C01-B02-L1/L3`, tam giác SAS `T10-C03-B06-L1` và một phần hình hộp `T11-C07-B26-L3` có oracle unit độc lập; vẫn cần oracle/layout đầy đủ cho các ca khác, âm tính, nhiều lần chạy, visual job và Backend/Frontend review trước khi nâng trạng thái. Ca trung điểm/trọng tâm `T10-C04-B09-L3` được chuyển đúng sang `UNSUPPORTED`; hai ca không gian `T11-C07-B26-L3`, `T11-C07-B27-L3` qua G3/G5 sau khi bỏ đơn vị `cm` tự thêm, nhưng chưa được nghiệm thu 3D.

#### 8.2.2. Ba lớp đóng nghiệm thu theo catalog

Catalog 158 ca là tập chốt cho lần nghiệm thu này. `UNSUPPORTED`, `FAILED` và `UNVERIFIED` là ba hàng việc riêng, không được nâng PASS nhờ tăng số ca `SPEC_GENERATED`. Mỗi thay đổi phải giữ nguyên stem/reference upstream, tuân exposure và ghi trạng thái từng `test_id` trên cùng fingerprint code/catalog/renderer.

| Lớp | Việc phải làm | Điều kiện đóng |
|---|---|---|
| 1 — `UNSUPPORTED` | Phân nhóm theo primitive/grammar; triển khai template versioned qua G2–G9, Backend allowlist và negative fixtures. Đề ngoài grammar công bố vẫn trả `UNSUPPORTED`; không ép nhận bằng keyword hoặc hình chung. | Từng ca trong phạm vi catalog có template đúng dữ kiện/intent và output được kiểm; ca không cần hình được quyết định theo AUTO. |
| 2 — `FAILED` | Sửa root cause ở stage sở hữu, phân biệt unsupported form với dữ kiện thật sự invalid. Không tự thêm đơn vị, điểm, quan hệ hoặc đổi số để qua gate. | Reproduction cũ có outcome đúng và positive/negative family tests; G3, G5, G7–G9 và renderer chạy lại. |
| 3 — `UNVERIFIED` | Oracle độc lập theo từng ca cho dữ kiện, hình học/đồ thị/bảng/miền, nét, nhãn, tính không lộ đáp án; kiểm TikZ source/compile và actual SVG, chạy lặp, teacher review và binding/publish. | Chỉ ca có revision, artifact, oracle kết quả, reviewer và bằng chứng tích hợp mới PASS; `SPEC_GENERATED`/G7–G9 chung là chưa đủ. |

Các ca `T10-C01-B02-L1/L3` có oracle cục bộ cho khoảng và điểm đặc/rỗng. `T10-C04-B09-L3` là tam giác thường có trung điểm/trọng tâm: right-triangle parser phải trả `UNSUPPORTED` cho đến khi có template tương ứng. `T11-C07-B26-L3` và `T11-C07-B27-L3` có độ dài không ghi đơn vị: G3/G5 không được tự gắn `cm`; spec thành công vẫn phải kiểm đường chéo/đường cao và quan hệ 3D theo oracle. Các trạng thái và số lượng cuối cùng cập nhật sau lần chạy lại với image TeX ghim ID, không dùng số của baseline trước sửa làm nghiệm thu.

#### 8.2.3. Đối chiếu bằng chứng mới nhất và ý nghĩa của `PASS` cục bộ (23/10/2026)

Baseline 52 `SPEC_GENERATED`/102 `UNSUPPORTED` ở mục 8.2.1 và trong `acceptance_catalog.md` là kết quả của lần chạy cũ. Report hiện có `artifacts/acceptance_catalog_eval.json` đọc đủ 158 ca: 154 `SPEC_GENERATED`, 4 `NOT_REQUIRED`, không có `UNSUPPORTED`/`FAILED`; 158 dòng ghi `PASS`. SHA-256 của catalog và evaluator trong report này khớp file hiện tại. Có 158 record trong `acceptance_reviews.json`, mỗi record nêu reviewer, revision, ngày và đường dẫn oracle test. Đây là tiến bộ về routing và bao phủ fixture cục bộ, không tự sửa trạng thái ma trận G01–G12 hoặc taxonomy 64 ca.

**Giới hạn quan trọng của report:** 154/154 hình trong report mới dùng `native_svg_fallback`. `apply_reviews()` nâng `UNVERIFIED` thành `PASS` khi bốn trường review không rỗng và file oracle tồn tại; hàm đó không chạy oracle, không đối chiếu assertion theo từng `test_id`, không kiểm artifact đã lưu hay phê duyệt giáo viên/Backend. Một số record dùng reviewer `teacher-review-ci` và cùng file oracle cho nhiều ca. Vì vậy `PASS` ở đây là **nhãn của evaluator cục bộ theo điều kiện hiện tại**, chưa phải nghiệm thu sản phẩm theo mục 8.2.2. Không diễn giải nó thành 158 hình đã được duyệt.

Report `artifacts/acceptance_catalog_tikz_eval.json` xác nhận 52 spec chạy `tikz_dvisvgm` ở baseline cũ, nhưng SHA-256 evaluator và các file triển khai trong report đó khác working tree hiện tại. Không được ghép 52 lần render TikZ cũ với 154 spec/158 `PASS` mới để tuyên bố 154 ca đã qua TikZ. Muốn đóng gate hiện hành, chạy lại `python -m tools.acceptance_catalog_eval --require-tikz --require-no-gaps` với `STEM_TEST_RENDERER_IMAGE` ghim immutable image ID, lưu report và actual SVG/TikZ theo cùng fingerprint; kiểm oracle độc lập từng ca, negative fixtures, leakage, nhiều lần chạy và luồng binding/review/publish. Bốn ca `NOT_REQUIRED` phải được kiểm theo policy `AUTO`, không tính là hình đã render.

`AI_FIGURE_DATA_QUESTIONS.md` mô tả nhánh question generation có `visualRole=data` và `figureSource`, quota slot 10–30%, retry/fallback sang câu thường. Catalog evaluator chỉ dựng synthetic MCQ từ *Đề LaTeX* rồi chạy visual pipeline; nó không tạo câu qua nhánh figure-first, không chấm đáp án/reference và không chứng minh quota hình thực tế. Với câu `data`, vẫn phải bảo toàn `figureSource` trong snapshot/hash, kiểm stem không lộ dữ kiện và chặn publish khi thiếu hình được duyệt. Các parser mới, kể cả `piecewise_graph_v1`, chỉ chứng minh grammar được thử trên một số fixture; cần kết quả theo template/role trước khi nâng bảng capability ở mục 3 thành production accepted.

**Lần chạy bổ sung cùng ngày:** Docker image `sha256:6926a6ad98513b710c3b10d2af9338c877653f1f590e86b8c88b8ae3b166fdac` đã render 154/154 ca cần hình qua `tikz_dvisvgm`; 4 ca trả `NOT_REQUIRED`. Report `artifacts/acceptance_catalog_tikz_current.json` và thư mục `artifacts/acceptance_catalog_tikz_current/<test_id>/` chứa SVG/TikZ cùng SHA-256 từng ca. Sau khi siết review gate, report ghi **158 `UNVERIFIED`**, không còn nâng `PASS` chỉ vì record và file oracle tồn tại. Bộ test catalog/acceptance cục bộ pass. Đây là bằng chứng render và structural gates, chưa là chứng nhận semantic oracle từng ca hoặc luồng teacher approval/publish. Điều kiện đóng còn lại: kết quả oracle gắn đúng từng ca và artifact, kiểm negative/leakage, reviewer phê duyệt hình/câu thật, rồi chạy end-to-end figure-first → visual job → Backend/Frontend publish gate trên cùng revision.

#### 8.2.4. Hợp đồng nghiệm thu hình theo từng ca và lộ trình đóng (24/10/2026)

**Mục tiêu cuối:** kiểm đủ 158 ca của catalog hiện tại, không ép 158 `PASS`. Mỗi ca phải có kết luận truy vết được: `PASS` nếu đáp ứng hợp đồng, `GAP` nếu phát hiện thiếu/sai hoặc nhánh cục bộ chưa hoàn tất, `UNVERIFIED` khi thiếu chứng cứ. `NOT_REQUIRED` là **trạng thái pipeline**, không phải lời chứng nhận hình đã đúng. Không đổi state machine của evaluator thành `FAIL`/`BLOCKED` trong đợt này. Hình có SVG và qua compile/G7–G9 mới đạt technical validity, chưa đạt mathematical correctness hoặc SGK/pedagogical compliance.

**Bốn lớp chứng cứ, tuyệt đối không trộn input với đáp án:**

1. **Fixture** là ca trong `acceptance_catalog.md`; evaluator chỉ đưa `request` vào snapshot giả và dùng `figure_expectation` để chọn policy. `case_sha256` hiện là SHA-256 của JSON chuẩn hóa gồm `test_id`, `request`, `figure_expectation`, `expected_output`, `oracle`; nó **không** phải hash riêng của đề. Sửa bất kỳ trường nào làm review cũ mất hiệu lực. `catalog_sha256` là hash toàn file; `implementation_file_sha256` là tập fingerprint code, không thay thế revision triển khai.
2. **Visual Contract** là file riêng `docs/acceptance_visual_contracts.json`, khóa bằng `test_id` và version, không sửa fixture. Mỗi ca ghi `visual_role` (`none` hoặc `data`), `expected_status`, và các điều kiện có ID duy nhất thuộc `must_render`, `must_hold`, `must_not_reveal`. `must_render` kiểm đối tượng/nhãn/nét thực sự phải có trong SVG; `must_hold` kiểm quan hệ trong mô hình/spec dù không cần chú thích đáp án; `must_not_reveal` kiểm điều cấm giao cho học sinh. Contract của ca `NOT_REQUIRED` vẫn phải có điều kiện xác minh lý do không cần hình và không phát SVG. `contract_sha256` là hash bản ghi JSON chuẩn hóa của ca, độc lập với `case_sha256` và `svg_sha256`.
3. **Oracle** là cách kiểm độc lập từng điều kiện: phép tính/toạ độ, kiểm spec/TikZ/SVG gốc và kiểm thủ công phần SGK khó tự động hóa. `Expected Output`/`Oracle` trong catalog chỉ là nguồn soạn contract, không tự là kết quả chạy oracle. Không đưa contract, oracle hoặc kết luận cần chứng minh vào `visual_source`. Với bài yêu cầu học sinh vẽ/chứng minh, hình oracle đầy đủ có thể bị exposure cấm phát; với `visualRole=data`, dữ kiện hình nằm ở `figureSource`, không lấy reference/đáp án làm nguồn vẽ. `must_not_reveal` không cho phép vẽ sai quan hệ thật.
4. **Review Evidence** gắn đúng `test_id`, `case_sha256`, `contract_sha256`, `svg_sha256` (nếu có SVG), revision và reviewer. Mỗi rule phải có kết quả `PASS`/`FAIL`, phương pháp và ghi chú có thể kiểm tra lại trên artifact gốc. Một finding sai hình gắn SHA-256 SVG; output đổi thì finding stale và phải kiểm lại. Approval trong review record không được tự suy ra từ việc tồn tại file oracle hay manifest; evaluator không chạy phép chứng minh toán học thay người duyệt.

**Gate:** ca không có contract, contract chưa đủ ba loại điều kiện phù hợp, hash contract sai, thiếu evidence cho một rule, rule `FAIL`, manifest không khớp fixture/SVG, hoặc chưa có phê duyệt tường minh đều **không thể lên `PASS`**. `GAP` đã xác nhận không được review record nâng ngược thành `PASS` nếu chưa sửa output và xác minh lại. Chỉ dùng `PASS` cục bộ sau khi đầy đủ bằng chứng trên; `PASS` cục bộ vẫn **khác** approval của câu hỏi và SVG trong Backend/Frontend. `--require-no-gaps` tiếp tục là gate nghiêm ngặt: mọi ca phải `PASS`, không dùng nó làm chỉ số tiến độ giai đoạn pilot.

**Triển khai theo chiều sâu nhưng không giảm phạm vi cuối:**

| Giai đoạn | Phạm vi | Điều kiện rời giai đoạn |
|---|---|---|
| Chuẩn hóa | Schema contract, canonical hash, review gate, negative tests cho hash/rule/stale artifact | Một ca có thể đánh giá từ fixture đến quyết định và không thể PASS bằng evidence thiếu hoặc cũ. |
| Pilot 10–15 ca | Chọn ca có/không hình, `GAP`/`UNVERIFIED`, hình không gian, đồ thị, trục số, lượng giác, leakage; số lượng là đề xuất, không phải quota | Từng ca có contract, oracle kiểm thực sự, actual SVG, evidence từng rule và kết luận; lỗi renderer được phân về stage gốc. |
| Mở rộng theo family | Đi từ lỗi dữ kiện/thiếu đối tượng/leakage tới 3D, đồ thị, lượng giác, vectơ, sơ đồ/thống kê/Venn | Mỗi biến thể được tuyên bố hỗ trợ có fixture dương/âm, kiểm quan hệ, nét/nhãn, exposure và lý do chưa hỗ trợ nếu còn thiếu. |
| Toàn catalog | Cả 158 ca, bao gồm mọi `UNVERIFIED`; thêm L2/chủ đề mới với ID và hash mới, không sửa ngầm baseline | Mỗi ca có kết luận gắn contract/fixture/artifact/reviewer; thống kê coverage và tồn đọng rõ ràng. |
| Tích hợp AI Question Generation | Snapshot thật qua figure-first hoặc câu thường → visual job → binding/review/publish | Câu `data` không publish nếu thiếu approved SVG; câu thường không nhận hình lộ đáp án; hash và artifact qua các dịch vụ khớp nhau. |

**Quy tắc chẩn đoán:** ảnh ghép chỉ giúp chọn ca cần điều tra; xác nhận trên SVG gốc, spec/source TikZ và dữ kiện đề. Nếu hình thiếu M/N/đoạn nối, truy ngược G2 trích dữ kiện → G3 spec → template → TikZ/SVG → G7–G9, bổ sung reproduction dương/âm rồi sửa stage sở hữu, không vá ảnh tổng hợp. Nếu quy tắc SGK chưa rõ, giữ `UNVERIFIED`, không tự chế thêm nét/đường phụ hoặc cho `PASS` theo cảm tính. Không sửa dữ kiện bài để làm renderer qua gate.

**Tiến độ triển khai contract, không phải tiến độ nghiệm thu:** `acceptance_visual_contracts.json` có đủ 158 ID, gồm 15 bản `reviewed` ở pilot đa family và 143 bản `draft`. Draft chuyển *Expected Output/Oracle* thành rule có cấu trúc để lập hàng việc; không được hiểu là đã soạn xong visual oracle độc lập, không được duyệt chỉ vì đủ ba field. Bản `reviewed` mới được phép đi tới bước kiểm evidence; ngay cả các bản đó chưa có oracle result và teacher approval hợp lệ, nên chưa PASS. Gate từ chối `draft` dù manifest khai `PASS`. Trước khi đổi một draft sang `reviewed`, người duyệt phải: đối chiếu lại đề gốc và mục tiêu học tập; phân tách `must_render` theo từng đối tượng bắt buộc, `must_hold` theo quan hệ đo được, `must_not_reveal` theo chính câu hỏi; xác định artifact đang kiểm là hình năng lực nội bộ hay SVG giao học sinh; ghi phương pháp kiểm độc lập và trường hợp âm; rà quy ước SGK theo family; tăng `version` và chạy lại hash/evidence. Tất cả ca còn `UNVERIFIED`/`GAP` đều nằm trong phạm vi đóng cuối, không chỉ các finding đã biết.

**Lần chạy TikZ trên contract inventory hiện tại:** dùng image immutable `sha256:6926a6ad98513b710c3b10d2af9338c877653f1f590e86b8c88b8ae3b166fdac`, report `artifacts/acceptance_contract_full_tikz.json`, artifact `artifacts/acceptance_contract_full_tikz/<test_id>/`. Có 154 `SPEC_GENERATED` chạy đúng `tikz_dvisvgm`, 4 `NOT_REQUIRED`; 25 `GAP` khớp finding SVG, 133 `UNVERIFIED`, **0 `PASS`**. Cả 158 record vẫn thiếu `oracle_result`, `artifact_manifest` đã duyệt, `review_decision` và `contract_sha256` trong review record; 143 còn `draft_visual_contract`. Hai finding Pascal cũ trở thành stale vì SVG đổi; không được tự nâng PASS chỉ từ G7–G9. Report này giữ output theo exact hash nhưng không chứng minh 133 ca còn lại đúng. Không trộn artifact lần chạy này với report native fallback hoặc lần chạy TikZ cũ khi phê duyệt. Report còn lưu hash của catalog, contract, finding/review file, toàn bộ mã STEM Visual và immutable renderer image ID.

| Nhóm chuyên đề | Các mẫu đã hỗ trợ kiểm thử | Phạm vi đang tiếp tục phát triển |
| :--- | :--- | :--- |
| **Hình học phẳng & Vectơ** | • Tam giác vuông (biết 2 cạnh góc vuông hoặc cạnh huyền + 1 cạnh).<br>• Tam giác thường dạng $c-g-c$ (SAS - biết 2 cạnh kề và góc xen giữa).<br>• Tứ giác ước lệ (hình bình hành, hình thoi, hình chữ nhật, hình vuông, hình thang).<br>• Vectơ cơ bản trên cạnh và quy tắc hình bình hành. | Bài toán quỹ tích phức tạp, các phép dựng hình nâng cao với đường tròn, chứng minh đẳng thức vectơ tổng quát. |
| **Hình học tọa độ Oxy** | • Biểu diễn hệ trục tọa độ với các điểm cụ thể $A(x_A; y_A), B(x_B; y_B)...$<br>• Vectơ $\vec{AB}$ nối hai điểm tọa độ.<br>• Đường Conic chính tắc: Elip $\frac{x^2}{a^2} + \frac{y^2}{b^2} = 1$, Hypebol $\frac{x^2}{a^2} - \frac{y^2}{b^2} = 1$.<br>• Conic tịnh tiến theo vectơ $\vec{v}(h; k)$ hoặc quay một góc cụ thể. | Phương trình đường cong tổng quát chứa tích chéo $xy$, tiếp tuyến conic, bài toán cực trị tọa độ nhiều bước. |
| **Đồ thị hàm số & Giải tích** | • Hàm bậc nhất $y = ax + b$, bậc hai parabol $y = ax^2 + bx + c$.<br>• Hàm phân thức bậc nhất $y = \frac{ax+b}{cx+d}$, hàm đa thức bậc 3, 4.<br>• Hàm lượng giác cơ bản ($\sin x, \cos x, \tan x, \cot x$), hàm căn thức, $\ln x, \log_a x$.<br>• Hàm ghép/phân nhánh (Piecewise) với 2 nhánh phân tách tại 1 điểm mốc. | Tự động ghi tiếp tuyến, giao điểm, tiệm cận; hàm số ghép $\ge 3$ nhánh, hàm phân thức bậc cao, tô màu tích phân diện tích hình phẳng / thể tích khối tròn xoay. |
| **Bảng biến thiên & Bảng xét dấu** | • Bảng biến thiên tam thức bậc 2 (dạng đỉnh parabol, chiều mũi tên $\pm\infty$; điểm neo dựng bảng không hiện thành chấm).<br>• Bảng xét dấu tam thức bậc 2 ($f(x) = ax^2 + bx + c$).<br>• Bảng xét dấu phân thức hữu tỉ bậc nhất trên bậc nhất ($f(x) = \frac{ax+b}{cx+d}$). | Bảng biến thiên hàm phân thức bậc hai trên bậc nhất, bảng biến thiên đạo hàm bậc ba tổng quát. |
| **Trục số & dãy số** | • Tối đa bốn khoảng/đoạn tường minh, có biên mở/đóng và đầu vô hạn; tập điểm hữu hạn; dãy $u_n$ bằng biểu thức số học an toàn; các điểm $M_n(n;u_n)$ với 5 số hạng đầu trên Oxy. | Kết quả giao/hợp/hiệu/phần bù chỉ được vẽ khi đã là dữ kiện hình qua `figureSource`, không phải đáp án câu thường yêu cầu tìm. Chưa có semantic/leakage acceptance trên SVG; dãy truy hồi, bất phương trình tổng quát và biểu thức ngoài grammar chưa hỗ trợ. |
| **Sơ đồ Venn** | • Hai hoặc ba tập `A`, `B`, `C` với một vùng giao/hợp/hiệu/phần bù được chỉ định tường minh; hai tập với bốn lực lượng `|U|, |A|, |B|, |A∩B|` nhất quán. | Chưa nhận ba tập có lực lượng hoặc thiếu dữ kiện; không tạo nhiều vùng kết quả từ một câu và không tô sẵn vùng mà học sinh phải xác định. |
| **Bất phương trình & Miền nghiệm** | • Nửa mặt phẳng biểu diễn miền nghiệm của bất phương trình bậc nhất 2 ẩn ($ax + by \le c$).<br>• Hệ 2 đến 4 bất phương trình bậc nhất 2 ẩn (vẽ các đường biên và gạch bỏ miền không thuộc nghiệm). | Miền nghiệm phi tuyến (chứa parabol, đường tròn), bài toán tối ưu quy hoạch tuyến tính tìm giá trị lớn nhất/nhỏ nhất tại đỉnh. |
| **Hình học không gian & Oxyz** | • Khung dây hình chóp ($S.ABCD, S.ABC$).<br>• Lăng trụ tam giác $ABC.A'B'C'$, hình hộp chữ nhật / hình lập phương.<br>• Thiết diện hình tứ diện cắt bởi mặt phẳng đi qua 3 trung điểm cạnh.<br>• Hình chóp với M, N là trung điểm SA, SB; SA vuông góc đáy; tam giác ABC vuông tại A và độ dài SA, AB tường minh.<br>• Tọa độ điểm trong không gian $Oxyz$. | Các quan hệ song song/vuông góc tổng quát, góc nhị diện, khoảng cách, hình chiếu tùy ý, thiết diện tổng quát và khối đa diện phức tạp. |
| **Khối tròn xoay & Lượng giác** | • Mô hình ước lệ: Khối nón, khối trụ, khối cầu (vẽ đường sinh, đáy elip và nét khuất).<br>• Đường tròn lượng giác đơn vị với một hoặc nhiều góc tường minh dạng độ hoặc bội hữu tỉ của $\pi$. | Điểm nghiệm suy ra từ phương trình lượng giác, góc tổng quát $\alpha + k2\pi$, hình khai triển và thiết diện khối tròn xoay. |
| **Mô hình toán thực tế** | • Bài toán chiếc thang tựa vào tường (tam giác vuông thực tế).<br>• Bài toán bóng nắng và chiều cao của tháp/cây. | Bài toán cầu treo Parabol/Catenary, mặt cắt bồn chứa chất lỏng, bài toán chuyển động vật lý ném xiên. |

---

### 8.3. Chi Tiết Các Template ID Hiện Có

Hệ thống quản lý từng loại hình vẽ thông qua một định danh mẫu (`template_id`). Dưới đây là hướng dẫn cú pháp và ví dụ cho từng mẫu:

#### 8.3.1. Nhóm Tam Giác & Hình Học Phẳng

##### 8.`right_triangle_v1` (Tam giác vuông)
- **Cú pháp nhận diện**: Đề bài nêu rõ tam giác 3 chữ cái, vuông tại một đỉnh, kèm số đo 2 cạnh có đơn vị độ dài hợp lệ (`cm`, `m`, `dm`, `mm`).
- **Ví dụ đề bài**:
  > *"Cho tam giác $ABC$ vuông tại $A$ có $AB = 6\text{ cm}$, $AC = 8\text{ cm}$. Tính độ dài cạnh huyền $BC$."*
- **Hình xuất ra**: Tam giác vuông đúng tỷ lệ, có ô vuông góc $90^\circ$ tại đỉnh $A$, nhãn độ dài hiển thị cạnh $AB, AC$, cạnh $BC$ hiển thị dấu hỏi chấm `?` (không lộ đáp án $10$).

##### 8.`general_triangle_v1` (Tam giác thường SAS)
- **Cú pháp nhận diện**: Đề bài cho 2 cạnh kề và góc xen giữa ($\widehat{A}, \angle B, \dots$).
- **Ví dụ đề bài**:
  > *"Cho tam giác $ABC$ có $AB = 6$, $AC = 8$ và $\widehat{A} = 30^\circ$. Hãy tính diện tích tam giác $ABC$."*
- **Hình xuất ra**: Tam giác chuẩn xác góc $30^\circ$ tại $A$, cạnh đáy nằm ngang, hiển thị nhãn độ dài 2 cạnh kề, cạnh thứ ba hoặc phần diện tích không bị lộ trước kết quả.

##### 8.`schematic_geometry_v1` & `round_schematic_v1` (Hình ước lệ & Khối tròn xoay)
- **Mục đích**: Dùng cho các bài toán hình học mô tả cấu trúc chung hoặc khối tròn xoay khi đề bài không cho tọa độ thực.
- **Hỗ trợ**:
  - Tứ giác: Hình bình hành (`parallelogram`), hình thoi (`rhombus`), hình thang (`trapezoid`), hình chữ nhật, hình vuông.
  - Mô hình thực tế: Cái thang (`ladder`), bóng cọc (`shadow`).
  - Khối tròn xoay: Khối nón (`cone`), khối trụ (`cylinder`), khối cầu (`sphere`), đường tròn lượng giác (`unit_circle`).

---

#### 8.3.2. Nhóm Tọa Độ Oxy & Đường Conic

##### 8.`coordinate_plane_v1` & `vector_coordinate_v1`
- **Cú pháp nhận diện**: Đề bài cho danh sách các điểm có tọa độ cụ thể dạng $A(x; y), B(x; y)$ hoặc chỉ rõ vectơ $\vec{AB}$.
- **Ví dụ đề bài**:
  > *"Trong mặt phẳng $Oxy$, cho ba điểm $A(1; 2)$, $B(4; 6)$ và $C(-2; 3)$. Biểu diễn tam giác $ABC$ và vectơ $\vec{AB}$."*
- **Hình xuất ra**: Hệ trục $Oxy$ có mũi tên ở chiều dương, các điểm theo tọa độ và mũi tên vectơ nếu đề nêu vectơ. Đường gióng/giá trị trên trục phụ thuộc dữ kiện template; không tự thêm cho mọi điểm.

##### 8.`conic_standard_v1` & `transformed_conic_v1`
- **Cú pháp nhận diện**:
  - Dạng chính tắc: $\frac{x^2}{a^2} + \frac{y^2}{b^2} = 1$ hoặc $\frac{x^2}{a^2} - \frac{y^2}{b^2} = 1$.
  - Dạng biến đổi: Kèm từ khóa tịnh tiến theo vectơ $\vec{v}(h; k)$ hoặc quay quanh gốc tọa độ.
- **Ví dụ đề bài**:
  > *"Cho elip $(E): \frac{x^2}{16} + \frac{y^2}{9} = 1$. Tịnh tiến $(E)$ theo vectơ $\vec{v}(2; -1)$."*
- **Hình xuất ra**: Đường cong conic theo tham số đã trích xuất, hệ trục có mũi tên chiều dương và nhãn `x`, `y`. Hiện chưa bảo đảm vẽ/ghi nhãn tiêu điểm, trục đối xứng hoặc tiệm cận cho mọi conic; đặc biệt không được ghi các yếu tố mà đề yêu cầu học sinh tính.

##### 8.`line_circle_oxy_v1` (Hai đường thẳng và một đường tròn)
- **Cú pháp nhận diện**: Trong Oxy, đề cho đúng hai phương trình `d_1: ax+by+c=0`, `d_2: ax+by+c=0` và một đường tròn `(C): (x-h)^2+(y-k)^2=r^2` với hệ số số học tường minh. Chấp nhận số mũ `^{2}` của LaTeX.
- **Hình xuất ra**: Hai đường thẳng và đường tròn trên cùng hệ trục, cùng tỷ lệ hai chiều; chỉ ghi nhãn `d1`, `d2`, `C`. Không đánh dấu giao điểm, tâm, bán kính hay kết luận đúng/sai chưa được cho như dữ kiện.

---

#### 8.3.3. Nhóm Bất Phương Trình & Miền Nghiệm

##### 8.`linear_region_v1` (Nửa mặt phẳng nghiệm)
- **Cú pháp nhận diện**: Bất phương trình bậc nhất 2 ẩn dạng $ax + by \le c$, $ax + by > c$...
- **Ví dụ đề bài**:
  > *"Biểu diễn miền nghiệm của bất phương trình $2x - y \ge 4$ trên mặt phẳng tọa độ $Oxy$."*
- **Hình xuất ra**: Đường thẳng bờ $d: 2x - y = 4$, vùng không phải miền nghiệm được gạch sọc chéo thanh mảnh theo đúng quy ước SGK.

##### 8.`linear_system_v1` (Hệ bất phương trình bậc nhất 2 ẩn)
- **Cú pháp nhận diện**: Hệ từ 2 đến 4 bất phương trình bậc nhất phân tách bởi dấu phẩy, chấm phẩy hoặc khối `\begin{cases}`.
- **Ví dụ đề bài**:
  > *"Xác định miền nghiệm của hệ bất phương trình: $x \ge 0$, $y \ge 0$, $x + y \le 4$."*
- **Hình xuất ra**: Đa giác miền nghiệm (tam giác hoặc tứ giác), các phần mặt phẳng bên ngoài bị gạch bỏ, hiển thị rõ các đỉnh giao điểm.

---

#### 8.3.4. Nhóm Đồ Thị Hàm Số & Bảng Biến Thiên

##### 8.`function_graph_v1` & `extended_graph_v1`
- **Cú pháp nhận diện**: Hàm số $y = f(x)$ thuộc danh mục các hàm THPT an toàn (đa thức, hữu tỉ, căn thức, mũ, logarit, lượng giác).
- **Ví dụ đề bài**:
  > *"Cho hàm số $y = x^3 - 3x + 1$. Vẽ đồ thị hàm số."*
- **Hình xuất ra**: Đường biểu diễn được lấy mẫu trong `VisualSpec` rồi render bằng native SVG. Điểm uốn, cực trị và tiệm cận chỉ được thêm khi template có logic tương ứng và không tiết lộ điều đề hỏi.
- **Parabol có dữ kiện phụ tường minh**: Với $y=ax^2+bx+c$, điểm $A(x;y)$ trên parabol và đường thẳng $d:y=mx+n$, hình có thể vẽ parabol, tiếp tuyến tại A và các giao điểm với d nếu đề yêu cầu. Các giao điểm chỉ có ký hiệu hình học, không ghi sẵn tọa độ hay phương trình tiếp tuyến. Nhận số mũ `²`, `^2`, `^{2}`.
- **Hàm phân thức bậc nhất trên bậc nhất**: Với $y=(ax+b)/(cx+d)$, hình vẽ hai nhánh đồ thị, tiệm cận đứng/ngang bằng nét đứt và đánh dấu giao điểm với $Ox$, $Oy$ khi tồn tại. Hình chỉ ký hiệu các giao điểm, không ghi sẵn tọa độ hoặc phương trình tiệm cận.
- **Giới hạn cụ thể**: Phân thức bậc cao hơn và các cấu hình parabol có đối tượng phụ ngoài grammar tường minh vẫn cần template riêng.

##### 8.`number_line_v1` (Trục số, tập hợp và dãy số)
- **Cú pháp nhận diện**: Tối đa bốn khoảng/đoạn với đầu mút số hữu hạn hoặc $\pm\infty$, như `A = [-2; 3)`, `B = (1; 5]`; danh sách điểm số tường minh; hoặc $u_n$ xác định bằng biểu thức số học đơn giản. Dạng $M_n(n;u_n)$ vẽ 5 điểm đầu trên Oxy.
- **Hình xuất ra**: Nhiều hàng khoảng với biên đặc/rỗng, mũi tên cho đầu vô hạn; các điểm dãy trên trục số hoặc Oxy. Mã chỉ đưa hàng kết quả giao/hợp/hiệu/phần bù vào spec khi snapshot có `visualRole=data` và `figureSource` mô tả kết quả như dữ kiện hình. Với câu thường yêu cầu học sinh tìm kết quả, chỉ vẽ các khoảng đã cho. Không tuyên bố nhánh này accepted trước khi có test semantic/leakage trên SVG.

##### 8.`venn_diagram_v1` (Sơ đồ Venn tường minh)
- **Cú pháp nhận diện**: Văn bản nêu “sơ đồ Venn gồm 2 tập hợp A, B” hoặc “3 tập hợp A, B, C” và chỉ định **một** vùng cần tô bằng biểu thức giao, hợp, hiệu hoặc phần bù. Bài toán lực lượng tập thuộc mẫu riêng bên dưới.
- **Hình xuất ra**: Khung `U`, hai hoặc ba vòng và nhãn tập. Nét gạch vùng chỉ xuất hiện khi vùng là dữ kiện hình trong `figureSource`; câu thường yêu cầu học sinh tô vùng nhận khung chưa tô.

##### 8.`venn_cardinality_v1` (Lực lượng hai tập)
- **Cú pháp nhận diện**: Đủ bốn dữ kiện tường minh `|U|`, `|A|`, `|B|`, `|A∩B|`, hoặc diễn đạt tương ứng về tổng số học sinh, số thuộc A/B và số tham gia cả hai; kiểm `0 ≤ |A∩B| ≤ min(|A|,|B|)` và `|A∪B| ≤ |U|`.
- **Hình xuất ra**: Khung `U`, hai vòng A/B và hàng chú giải chỉ ghi bốn số **đã cho**. Không điền số chỉ thuộc A/B, số ngoài hai tập hoặc tô sẵn tập kết quả. Ví dụ 42/23/19/8 đã chạy qua pipeline và kiểm SVG cục bộ; không đồng nghĩa nghiệm thu mọi cách diễn đạt hay tích hợp Backend.

##### 8.`piecewise_graph_v1` (Đồ thị hàm phân nhánh)
- **Cú pháp nhận diện**: Hàm ghép 2 biểu thức với điều kiện $x \le x_0$ và $x > x_0$.
- **Ví dụ đề bài**:
  > *"Cho hàm số $f(x) = \begin{cases} 2x + 1 & \text{khi } x \le 1 \\ x^2 & \text{khi } x > 1 \end{cases}$."*
- **Hình xuất ra**: Đồ thị gồm 2 nhánh nối liền hoặc gián đoạn, đầu mút có dấu chấm tròn đặc (khi lấy dấu bằng) hoặc tròn rỗng (khi lấy dấu ngặt).

##### 8.`variation_table_v1`, `quadratic_sign_table_v1` & `rational_sign_table_v1`
- **Mục đích**: Dựng bảng biến thiên và bảng xét dấu theo bố cục SGK bằng native SVG.
- **Đề kết hợp parabol và xét dấu trên trục số**: Hiển thị đồ thị, trục đối xứng, đỉnh và giao điểm ký hiệu `x1`, `x2`; trục số dùng biên rỗng cho bất đẳng thức nghiêm và biên đặc cho phương trình bằng không. Không điền sẵn nghiệm số hoặc tô khoảng nghiệm khi câu hỏi yêu cầu học sinh tự tìm.
- **Hỗ trợ**:
  - Bảng biến thiên parabol: Hàng $x$ chứa $-\infty, x_0, +\infty$; hàng $y'$ chứa dấu; hàng $y$ chứa mũi tên biến thiên.
  - Bảng xét dấu: Phân biệt rõ điểm làm biểu thức bằng $0$ (ký hiệu `0`) và điểm không xác định (ký hiệu gạch đôi `||`).

---

#### 8.3.5. Nhóm Hình Học Không Gian & Thiết Diện

##### 8.`solid_geometry_v1` (Hình chóp, lăng trụ, hộp)
- **Cú pháp nhận diện**: Tên khối đa diện chuẩn ($S.ABCD$, $S.ABC$, $ABC.A'B'C'$, $ABCD.A'B'C'D'$...).
- **Đặc điểm**: Đáy được bố trí theo góc nhìn phối cảnh nghiêng chuẩn, các cạnh khuất vẽ nét đứt (`dashed`), các cạnh nhìn thấy vẽ nét liền (`solid`).

##### 8.`pyramid_relations_v1` (Quan hệ trong hình chóp)
- **Cú pháp nhận diện**: Hình chóp $S.ABCD$ với đáy hình bình hành, M/N là trung điểm SA/SB; hoặc $S.ABC$ với SA vuông góc mặt đáy, có thể kèm tam giác ABC vuông tại A và độ dài SA/AB.
- **Hình xuất ra**: Hình chóp ước lệ, điểm trung điểm và ký hiệu vuông góc/độ dài đúng giả thiết. Mệnh đề yêu cầu chứng minh, hình chiếu và góc cần tính không được coi là giả thiết.
- **Giới hạn**: Chưa bao phủ mọi bài về song song, vuông góc, khoảng cách, góc nhị diện và thiết diện.

##### 8.`tetrahedron_section_v1` & `tetrahedron_arbitrary_section_v1` (Thiết diện tứ diện)
- **Cú pháp nhận diện**: Đề bài tứ diện $S.ABC$ hoặc $ABCD$ có mặt phẳng cắt đi qua 3 trung điểm cạnh.
- **Hình xuất ra**: Đa giác thiết diện (tam giác hoặc tứ giác phẳng) được tô bóng mờ (hatching) hoặc vẽ viền nổi bật cắt qua các mặt của tứ diện.

---

### 8.4. Quy Trình Mở Rộng Thêm Mẫu Mới (Developer Workflow)

Khi cần bổ sung một dạng bài toán mới vào hệ thống:

```mermaid
flowchart LR
    A["1. Grammar Parser"] --> B["2. Problem Extractor"]
    B --> C["3. Gate G3 Validator"]
    C --> D["4. Spec Generator"]
    D --> E["5. Native SVG Renderer"]
    E --> F["6. Gate G7-G9 Verifier"]
    F --> G["7. Backend Allowlist"]
```

1. **Viết Parser riêng biệt** trong `app/services/stem_visual/templates/` với biểu thức chính quy chặt chẽ, từ chối sớm (`UNSUPPORTED`) các trường hợp nhập nhằng.
2. **Khai báo Dataclass Evidence** với đầy đủ các trường `template_id`, `match_status`, `reason`, `detail_code`.
3. **Đăng ký vào `need_assessor.py` và `problem_extractor.py`** theo thứ tự ưu tiên từ mẫu hẹp đến mẫu rộng.
4. **Cập nhật renderer/verifier** cùng nhau, giữ SVG cuối đơn sắc và font Latin Modern đã ghim trong `font_profile.py`.
5. **Bổ sung Unit Test** trong `tests/unit/services/stem_visual/` với các test case đề bài thực tế từ SGK (ít nhất 5-10 đề mẫu).
6. **Cập nhật danh sách mẫu trong cấu hình Backend** để cho phép sinh visual trên giao diện giáo viên.

---

### 8.5. Lưu Ý Dành Cho Giáo Viên & Quản Trị Viên

- **Hình được tự lưu sau khi qua kiểm tra**: Khi kết quả hợp lệ và còn khớp phiên bản câu hỏi, backend gắn candidate `APPROVED`; giáo viên có thể xem, xóa hoặc tạo lại. Operation vẫn có thể mang trạng thái `REVIEW_REQUIRED`, nên cần phân biệt trạng thái operation với candidate.
- **Tùy chọn tạo hình**: Với những câu hỏi có thể giải mà không nhất thiết phải có hình, hệ thống sẽ coi hình vẽ là *tùy chọn* (`optional`). Giáo viên có thể chủ động bấm **"Tạo hình minh họa"** hoặc xóa hình nếu muốn học sinh tự tưởng tượng.

---

## 9. Capability contract — hình học phẳng
**PLN-01:** Slice đầu `right_triangle_two_legs_hypotenuse_v1`; grammar và detailed semantic contract ở phụ lục A. Không hardcode ABC/thứ tự tên/đỉnh vuông. Unknown chỉ length cạnh huyền; đúng hai given leg lengths dương với unit được support, đúng một given right angle; không extra mathematical facts.

**PLN-02:** Point labels đúng tên point; given segments có quantity/unit tương đương; unknown segment có nonempty placeholder được allowlist; right-angle marker không text. Point label/free notes không được dùng chứa answer. Role/cardinality refs đúng từng primitive; mỗi semantic object có đúng một render owner.

**PLN-03:** Illustrative geometry vẫn đúng incidence/right angle và nondegenerate, nhưng không đo từ pixels để suy given lengths. Exact mode chỉ enabled sau contract/tolerance/benchmark riêng. Reversed endpoints/renamed render IDs giữ semantics; owner mismatch phải reject dù counts đúng.

**PLN-04 — Tam giác tổng quát (`general_triangle_v1`):** Hỗ trợ tam giác thường, tù hoặc nhọn (SAS: 2 cạnh kề và góc xen giữa, e.g. $\widehat{A}=120^\circ$; SSS). Tính toán toạ độ các đỉnh thông qua định lý Cosin ($a^2 = b^2 + c^2 - 2bc\cos A$). Tự động căn giữa khung hình $800\times 600$, vẽ ký hiệu góc (arc marker), nhãn cạnh và đỉnh, phân biệt cạnh unknown bằng placeholder hợp lệ.

---

## 10. Capability contract — đồ thị hàm số
**GRF-01:** FunctionData gồm allowlisted expression AST, variable, domain intervals, exclusions, units và provenance. Slice đầu finite numeric coefficients cho linear/quadratic; max degree/coefficient magnitude/range là config versioned. Parsing symbolic text không được execute arbitrary code. Unsupported operator/form trả decision, không approximate tùy tiện.

**GRF-02:** Spec có axes orientation, origin, viewport, x/y scale/ticks, domain window, branches, sampling/error settings, allowed annotations. Mathematical coordinates tách screen coordinates. Không crop feature quan trọng đã required; adaptive sampling không tự nối discontinuity hoặc tạo false branch.

**GRF-03:** Verify sampled/path coordinates bằng independent evaluator và tolerance policy; kiểm tra axis transform, signs, domain endpoints, holes và asymptotes khi template support. Rational extension phải split branches tại denominator zeros; không một polyline nối qua pole. Sai axis scaling là consistency failure dù curve nhìn hợp lý.

**GRF-04:** Required labels/ticks phải có exact semantic owners; không extra root/extremum/asymptote labels nếu exposure forbid. Question đã cho graph nhưng thiếu đủ data để reconstruct phải block/unsupported, không chọn một hàm “trông giống”.

**GRF-05 — Template đồ thị hàm số (`function_graph_v1`):** Hỗ trợ hàm bậc nhất ($y=ax+b$) và parabol bậc hai ($y=ax^2+bx+c$). Tự động sinh hệ trục toạ độ $Ox, Oy$ với gốc toạ độ $O$, các mũi tên định hướng, đỉnh parabol $I(-\frac{b}{2a}, -\frac{\Delta}{4a})$, các giao điểm trục hoành/tung (nếu có), đường dóng toạ độ nét đứt (`stroke-dasharray="6,4"`), và đường cong hàm số mịn theo miền xác định.

---

## 11. Capability contract — bảng biến thiên
**TAB-01:** VariationData gồm function binding hoặc supplied verified table facts; ordered breakpoints, intervals, derivative signs, monotonic direction, endpoint/critical values, one-sided limits và undefined markers. Infinity là typed enum, không float infinity trong generic numeric fields. Có source/provenance từng cell.

**TAB-02:** Table spec có rows/columns, spans, cell owners, arrows, separators, limit markers và audience. Phân biệt zero derivative, undefined derivative, undefined function và discontinuity; không reuse cùng symbol nếu meanings khác. Breakpoints sorted unique theo equivalence rule; duplicate equivalent values reject.

**TAB-03:** Trong supported function contract, deterministic math analysis có thể tính derivative/sign/limits để dựng hoặc verify facts allowed; không chấm lại reference. Sign intervals có test points/evidence hoặc symbolic certificate phù hợp, không tin chuỗi arrows do LLM sinh. Unsupported symbolic outcome trả failure có lý do, không “assume increasing”.

**TAB-04:** Verify actual row/cell inventory, column order, derivative signs, arrow direction và one-sided values. Blank/hidden cell không được pass vì table border tồn tại. Supplied table có consistency không xác định cần teacher action; complete table cho task “lập bảng” bị exposure gate chặn.

**TAB-05 — Template bảng biến thiên (`variation_table_v1`):** Hỗ trợ bảng biến thiên 3 dòng chuẩn SGK cho hàm số bậc nhất và bậc hai. Dòng 1 ($x$) hiển thị miền giá trị và các điểm tới hạn có sắp thứ tự ($-\infty, x_0, +\infty$). Dòng 2 ($y'$) hiển thị dấu đạo hàm ($+, -, 0$). Dòng 3 ($y$) hiển thị các mũi tên biến thiên ($\nearrow, \searrow$) cùng các giá trị cực trị và giới hạn biên. Bị chặn bởi Gate G9 nếu bài toán yêu cầu 'Lập bảng biến thiên'.

---

## 12. Capability contract — hình học không gian
**SOL-01:** SolidData gồm vertices 3D, edges/faces, incidence, givens/unknowns và coordinate construction provenance. Spec tách world geometry với camera/projection/layout. Constraint solver không được tự chọn realization mâu thuẫn đề; underdetermined shape chỉ dùng illustrative realization nếu template cho phép và không thêm property chưa given.

**SOL-02:** Validate coplanarity/noncoplanarity, point-on-edge/plane, parallel/perpendicular và lengths bằng world coordinates/semantic constraints. Degenerate faces/solids, repeated vertices, wrong incidence hoặc tolerance boundary fail. Không suy góc vuông 3D từ projected angle 90°.

**SOL-03:** Visible/hidden edges có rule theo camera và face topology; dashed style không là decor tùy ý. Chọn camera deterministic từ template hoặc supplied versioned option. Required vertices/edges không bị collapse/overlap làm unreadable; camera đổi phải reverify visibility/layout và tạo spec revision.

**SOL-04:** Một picture 2D không đủ xác nhận all 3D facts; audit giữ world model và projection binding. Height, foot, intersection hoặc auxiliary plane chỉ hiện khi exposure cho phép. Không tự thêm đường phụ giải bài. Thiết diện phức tạp mở contract riêng.

**SOL-05 — Template hình học không gian (`solid_geometry_v1`):** Hỗ trợ chóp tam giác ($S.ABC$), chóp tứ giác ($S.ABCD$), tứ diện ($ABCD$), lăng trụ tam giác ($ABC.A'B'C'$), và hình hộp/lập phương ($ABCD.A'B'C'D'$). Các cạnh bị che khuất (như $AC, AB$ trong chóp hoặc các cạnh đáy sau) bắt buộc phải vẽ bằng nét đứt (`stroke-dasharray="6,4"` trong SVG hoặc `\draw[dashed]` trong TikZ), các cạnh nhìn thấy vẽ nét liền. Điểm được biểu diễn bằng hình tròn đen nhỏ ($r=3\text{px}$).

---

## 13. Renderer, output và phong cách SGK
**REN-01:** Năm templates trong bảng production accepted vẫn là baseline release ban đầu; các mẫu thêm ở Backend allowlist cần acceptance riêng. Renderer duy nhất là native SVG (Trusted Svg Renderer + style SGK). Lý/Hóa và các môn khác cần task/contracts riêng; chỉ bật templates Toán đã accepted, không hứa hỗ trợ mọi bài. Renderer không được sửa câu hỏi đã chốt; nhánh figure-first của Question Generation được mô tả tại FIG-01.

**REN-02:** Trusted compiler chỉ nhận validated spec; phát commands từ templates allowlist. Text escaped, math từ typed AST/compiler, không raw TeX/LaTeX do LLM/user sinh, arbitrary preamble/package/file include/macros. Renderer adapter không thực thi expression bằng eval/exec.

**REN-03:** TeX runner cần isolation, no network, restricted filesystem, disabled shell escape, CPU/memory/time/output limits và bounded concurrency. Disable shell escape một mình không là sandbox. Pinned engine/package/font/compiler/template versions được ghi audit. Required fonts không có phải typed failure hoặc approved fallback version, không silently phụ thuộc máy.

**REN-04:** SVG (`image/svg+xml`) là canonical rendered artifact và đầu ra hình duy nhất giao Backend/Frontend trong release Toán này: validated VisualSpec → native SVG renderer → SVG. Không có source `.tex` hay PDF/DVI trung gian; manifest không còn trường `sourceRenderRef`. Canonical data/spec vẫn là source of truth về semantics. Manifest dùng `outputRef` cho exact SVG với checksum và snapshot/visual binding. Renderer/conversion có version/hash/budget; kiểm spec trước render và actual SVG ở G7–G9, không suy output đúng chỉ vì render thành công. Teacher duyệt một candidate gắn với exact SVG. Backend/Frontend không render lại hình; Frontend dùng approved SVG cùng question DTO.

**REN-05:** Trước completed, verify MIME/bytes, dimensions, parseable format, namespaces, allowed tags/attributes, no scripts/external resources/unsafe markup; SVG transform/style phải thuộc supported emitted subset. Unknown output feature reject thay vì bỏ qua. Renderer success flag không thay checks này.

**REN-06 — Style SGK đen trắng:** Nền trắng (`#FFFFFF`), đường/chữ/ký hiệu màu đen (`#000000`), độ dày đường $1.5\text{px}$, font tiếng Việt và toán học `Be Vietnam Pro`. Nét liền cho cạnh thấy, nét đứt (`stroke-dasharray="6,4"`) cho cạnh khuất theo verified visibility. Nhãn điểm, axes/ticks/arrows, góc vuông/góc/đoạn bằng nhau theo templates. Chốt widths, minimum text size và spacing bằng fixtures đối chiếu mẫu SGK; labels không chồng nét, clip hoặc che ký hiệu. Teacher đánh giá SVG đen trắng ở kích thước sử dụng thực tế; style không thay semantic/leakage gates. Tuyệt đối không dùng màu sắc trang trí, không tô màu highlight đáp án (Gate G9).

---

## 14. Verify actual output: structure, layout, semantics và leakage
**OUT-01 — Inventory:** Mỗi required semantic role map đúng một node/primitive actual với expected kind/content. Shape và label không thay thế nhau. Duplicate IDs/owners, missing/extra primitives và labels, invisible nodes hoặc defs-only content phải reject. Không tin `rendered_elements` do renderer khai báo nếu chưa đối chiếu bytes.

**OUT-02 — Visibility/layout:** Check font metrics/text bounds, clipping regions, actual viewport/viewBox, transforms, stroke bounds, markers, overlaps và contrast/opacity/hidden styles trong supported subset. Missing/nonfinite/invalid coordinates reject. Anchor trong frame không đủ. Nếu format không cho verify đầy đủ cần independent raster/layout check với documented tolerances; không gán pass mặc định.

**OUT-03 — Semantics:** Compare owner+quantity+unit+relation từ actual output với validated data/spec. Không chỉ tìm expected number trong label. Given label grammar đóng, trailing tokens hoặc `3 cm = 99 cm` reject. Equivalent units pass theo canonical conversion; `3 cm`→`3 m` reject. Missing label là failure. Actual endpoints, axes, table arrows, projection và hidden edges phải match mathematical bindings.

**OUT-04 — Leakage:** Duyệt toàn output content, text/tspan, title/desc/metadata, attributes, alternate descriptions, PDF embedded text/metadata và accessible preview; không dựa ID chứa `note/answer/BC`. Chặn unknown/forbidden labels, derived forbidden facts và answer-role annotations. Legal given có số trùng answer không tự bị block; whitelist theo semantic role/owner, không global digit blacklist. Unicode/math forms/equivalent units cần normalize theo supported grammar. Arbitrary extra text là closed-inventory violation dù không match final answer string.

**OUT-05 — Independent evidence:** Generator và verifier không chỉ gọi cùng helper rồi xác nhận output mình đã sinh. Shared normalization/schema có thể dùng; expected facts từ independently authored fixtures, separate evaluator/resolver và actual bytes parser. Renderer manifest là evidence bổ trợ, không oracle.

**OUT-06 — Reports:** G7/G8/G9 duy nhất mỗi gate, immutable, đầy findings/codes/verifier version. Failed/missing gates chặn G10 và completed. Failure injection chứng minh publication boundary kiểm tra serialized payload, không chỉ trusted in-memory object.

---

## 15. Hợp đồng tích hợp hệ thống (AI Services – Backend – Frontend)

Ngày cập nhật: **14/10/2026**. Revision: **draft-6**. Trạng thái: **AI local implementation đã hoàn thiện và kiểm thử 100% bằng Python/C# cho 5 templates THPT: tam giác vuông, tam giác thường/tù, đồ thị hàm số (parabol/bậc nhất), bảng biến thiên và hình học không gian (chóp, lăng trụ, hộp); Backend AcceptedTemplates đã đồng bộ**.

Nguồn quy tắc domain và acceptance: phần đặc tả kiến trúc của tài liệu này. Tài liệu này cụ thể hóa ranh giới AI–Backend, không thay thế các gates G0–G12. Payload visual v2 dưới đây là đề xuất thay đổi so với code v1 hiện tại; chỉ bật sau khi hai bên thống nhất schema, hash và storage profile. Nếu có xung đột, cập nhật quyết định trong master spec và contract này cùng revision trước khi triển khai.

### 15.1. Baseline và luồng tích hợp

Hai đoạn baseline dưới đây mô tả **trạng thái lịch sử trước tích hợp v2**, không là trạng thái triển khai hiện tại: Backend nhận `ai.assignment.generate.completed`, mapper cấp `QuestionId`, upload result JSON rồi chuyển job sang `ReviewRequired`; lúc đó chưa có luồng Backend `ai.visual.*`. AI trả final questions trực tiếp trong assignment completed v1, visual worker chưa nối và còn tự cấp identity/local storage. Trạng thái v2 mới hơn ở mục 15.12; nhánh figure-first hiện hành ở FIG-01.

```text
AI: blueprint → chọn slot figure-first → figureSource → câu hỏi đọc hình hoặc fallback text
  → verification/retry → final assignment quality gates
  → ai.assignment.generate.completed (v1 giữ nguyên)
Backend: giữ raw questions → cấp review identity → lưu immutable snapshots
  → commit review metadata + visual reservations + outbox
  → ReviewRequired (visual có thể còn pending)
Outbox → ai.visual.generate.requested (v2)
AI: G0–G10 → completed / decided / failed
Backend: đối chiếu operation + identity/version/hash → lưu candidate/history
Teacher: sửa câu / regenerate / approve exact candidate
Backend: publish gate → tạo AssignmentQuestion + pin approved visual
```

Không chờ tạo `AssignmentQuestion` để cấp identity. Review question revision là dữ liệu bền vững trước publish. Assignment job `ReviewRequired` không đồng nghĩa visual đã ready hay publishable.

#### 15.1.1 Phạm vi và output đã chọn — 14/10/2026

STEM Visual triển khai cho **Toán trước**. Năm templates của release baseline ở bảng dưới là phạm vi accepted ban đầu; `number_line_v1`, `venn_diagram_v1` và `venn_cardinality_v1` là mở rộng figure-first đang cần nghiệm thu exposure/semantic riêng. Lý/Hóa/các môn khác ngoài release này. Nhánh figure-first chọn slot và bổ sung `visualRole`/`figureSource` trong kết quả Question Generation; visual job độc lập chỉ đọc immutable final snapshot sau khi Backend cấp identity. Visual failure không sửa câu, đổi question verification status hoặc gọi lại generation để repair. Routing và schema version của Assignment v1 giữ nguyên.

Renderer: validated VisualSpec → native SVG renderer (Python) → SVG chuẩn SGK. **SVG là đầu ra hình duy nhất giao cho Backend/Frontend trong release này.** Style SGK đen trắng theo REN-06: nền trắng, nét/chữ đen (`#000000`), nét khuất đứt (`stroke-dasharray="6,4"`), font tiếng Việt chuẩn toán học `Be Vietnam Pro` và nhãn/ký hiệu đọc rõ, tuyệt đối không lộ đáp án số (Gate G9).

| Template ID | Version | Domain | Đặc tả hình học / toán học chuẩn SGK |
|---|---|---|---|
| `right_triangle_two_legs_hypotenuse_v1` | 1 | `math.geometry2d` | Tam giác vuông với 2 cạnh góc vuông cho trước, ký hiệu góc vuông $90^\circ$, cạnh huyền unknown |
| `general_triangle_v1` | 1 | `math.geometry2d` | Tam giác thường / tù / nhọn (SAS: 2 cạnh kề và góc xen giữa, góc $\ne 90^\circ$), cạnh đối diện unknown |
| `solid_geometry_v1` | 1 | `math.solid_geometry` | Hình chóp ($S.ABCD, S.ABC$), tứ diện, lăng trụ, hình hộp với quy tắc nét đứt (dashed) cho cạnh khuất chuẩn SGK |
| `function_graph_v1` | 1 | `math.function_graph` | Đồ thị hàm số bậc nhất ($y=ax+b$) và parabol bậc hai ($y=ax^2+bx+c$), hệ trục $Ox, Oy$, đỉnh $I$, đường gióng toạ độ nét đứt |
| `variation_table_v1` | 1 | `math.variation_table` | Bảng biến thiên 3 dòng chuẩn SGK ($x, y', y$ với điểm tới hạn, dấu đạo hàm, và mũi tên biến thiên $\nearrow, \searrow$) |

`number_line_v1`, `venn_diagram_v1` và `venn_cardinality_v1` có parser/spec và Backend allowlist trong working tree, nhưng chưa được cộng vào năm mẫu accepted của baseline. Bảng accepted ở đây không phải danh sách toàn bộ mã đã có.

| Artifact mục tiêu | MIME | Vai trò |
|---|---|---|
| SVG | `image/svg+xml` | Canonical rendered artifact, hình approved hiển thị cùng stem |

Manifest dùng `outputRef` cho SVG (`image/svg+xml`); không cần thêm `webOutputRef` cho cùng hình. Các refs giữ checksum/MIME và cùng exact question/visual binding. Không có PDF/PNG deliverable hoặc approval riêng. Renderer/conversion profile/version nằm trong manifest/cache key; verify SVG thực tế trước completed. Giáo viên duyệt một candidate gắn với exact SVG; kiểm spec trước render và SVG sau render không phải hai lượt teacher approval.

Backend trả approved web artifact qua signed URL trong cùng question response có questionId/version. Frontend không join hình theo index hoặc tự vẽ lại hình. Renderer choice không thay các nghĩa vụ mapping/version/hash/outbox/approval bên dưới.

### 15.2. Ownership và identity

| Field / dữ liệu | Owner | Quy tắc |
|---|---|---|
| `assignmentJobId` | Backend | Identity job sinh bộ câu hỏi |
| `sourceSequence` | AI | `sequence` nguyên bản, integer > 0, unique trong assignment job |
| `orderIndex` | Backend | Thứ tự hiển thị; đổi thứ tự không đổi source identity |
| `questionId` | Backend | UUID cấp một lần tại review, giữ khi publish |
| `questionVersion` | Backend | Integer > 0; tăng khi snapshot content/reference/status đổi |
| `snapshotHash` | Backend + AI kiểm chứng | SHA-256 của canonical snapshot theo profile đã chốt |
| `jobId` trong visual envelope | Backend | UUID của visual job, khác assignment job |
| `operationId` | Backend | UUID nghiệp vụ; reservation/version chỉ thuộc một operation |
| `visualId`, `visualVersion` | Backend | Reserve trước enqueue; AI không tự cấp hoặc tăng version |
| Problem/requirement/spec revisions, reports | AI | Bind đúng snapshot và target visual identity |
| Approval và published selection | Backend | Pin exact candidate/version/hash, có actor và permission |

**INT-01:** Mapping `(assignmentJobId, sourceSequence) → questionId` unique, persisted và retry không tạo ID khác. Mapper đọc `sequence` của AI, không thay bằng counter. Missing/duplicate/invalid sequence phải reject contract hoặc đưa vào migration xử lý rõ; không tự đoán. `orderIndex` độc lập.

**INT-02:** Lưu raw `GeneratedQuestion` trước mapper exam import. Không dựng trusted snapshot từ explanation/rubric/answer đã được mapper chuẩn hóa hoặc fallback. MCQ giữ choices/correctLabels/solution; TF giữ statement IDs/content/verdicts; Essay giữ solutionMethod/checkpoints/finalAnswer. Unknown question type không được silently skip trong nhánh snapshot integration.

**INT-03:** `Guid.NewGuid()` chỉ cấp identity khi tạo mapping mới. DB uniqueness/CAS hoặc reservation quyết định identity reuse khi retry/concurrent delivery; không phụ thuộc riêng `ProcessedEvent`.

### 15.3. Persistence và outbox ở Backend

Tên bảng/entity dưới đây là gợi ý; obligations không phụ thuộc tên:

| Record | Dữ liệu tối thiểu |
|---|---|
| ReviewQuestionRevision | questionId, assignmentJobId, sourceSequence, questionVersion, snapshotHash, hashProfile, snapshotRef, verification state |
| VisualOperation | operationId, visualJobId, questionId/version/hash, target visualId/version, idempotencyKey, request hash/options, deadline, trạng thái |
| VisualCandidate | target identity, snapshot binding, manifestRef/hash, outputRef/hash, necessity, status, reports, approval actor/time/binding |

**INT-04:** Upload immutable raw result/snapshot trước; sau đó trong cùng DB transaction lưu mappings/revisions/reservations, outbox, processed event và chuyển job review. Outbox chỉ phát request khi snapshot đã durable. Không gửi broker trực tiếp thay outbox trong transaction.

Object storage không tham gia rollback DB: dùng immutable keys, checksum và create-if-absent/CAS tương đương. Retry reuse object chỉ khi bytes/binding đúng; không overwrite object committed bằng IDs mới. Object mồ côi được cleanup theo lifecycle policy. Review JSON được sửa phải tạo revision/pointer mới, không làm mất snapshot cũ đang được operation sử dụng.

DB transaction phải xử lý cả duplicate `messageId` và business duplicate cho cùng generation job. Event mới với content khác sau khi đã chốt generation result là conflict, không remap silently. Có unique mapping và concurrency control trên review aggregate.

### 15.4. Snapshot và hashing

Snapshot giữ shape của `FinalQuestionSnapshot`: `jobId` là **assignment job ID**, `sequence` là AI source sequence; `backendQuestionId`, `questionVersion`, `questionType`, `stem`, choices/statements/reference, `verificationStatus`, `rejectReasons`, `snapshotHash`. Production không cho `backendQuestionId` null. Snapshot phải strict, immutable, đủ dữ liệu theo question type; reference chỉ dùng audit/teacher preview, không làm givens cho hình học sinh.

**FIG-02 — trường của câu có dữ kiện hình:** Assignment result có `visualRole` (`data`/`none`) và nullable `figureSource`. `data` bắt buộc `figureSource` khác rỗng; Backend chỉ chép hai trường vào snapshot khi câu thật sự mang dữ kiện hình. `figureSource` tham gia canonical hash, sửa nó làm snapshot/visual cũ stale. `stem` và hình là hai phần học sinh thấy; `figureSource` không đưa vào student DTO. Câu `none` giữ snapshot/hash tương thích với dạng cũ. Backend gửi policy `required` cho `data`, `auto` cho câu thường, trừ khi cấu hình `off`.

**FIG-03 — fallback trước final output:** Figure-first thử tối đa hai lượt. Nếu không parse được nguồn hình, verification không `passed`, câu lộ dữ kiện hoặc provider lỗi, slot trở về câu thường và gỡ `visualRole=data`. Khi đã có bản draft, đưa dữ kiện hình về `stem` trước khi gỡ role; khi chưa có draft, sinh câu thường theo lô. Không giảm số câu của đề. Fallback này xảy ra **trước** immutable final snapshot, khác với visual job `UNSUPPORTED`/`FAILED` sau snapshot; job sau không được sửa câu.

**INT-05:** Bytes checksum của snapshot object và canonical snapshot hash là hai phép kiểm tra riêng. AI verify raw bytes trước deserialize, rồi schema/version, canonical hash và expected identity từ request. Không dùng hash trong snapshot làm expected trust anchor duy nhất.

Hash profile cần chốt trước rollout, với identifier versioned như `stem-snapshot-v1`. Profile phải quy định đầy đủ:

- Fields được include/exclude, null/defaults; loại trừ `snapshotHash` khỏi chính input hash.
- JSON key ordering, Unicode normalization/escaping, UTF-8, whitespace.
- Numeric representation và giới hạn số; reject NaN/Infinity, không dùng object repr.
- Array order, lựa chọn/statement IDs, reference/checkpoints và verification state.
- Thay đổi field nào là material revision; UI order/temporary URLs nằm ngoài snapshot.

**Chưa chốt thuật toán canonicalization chi tiết trong draft này.** Python helper hiện có không tự trở thành cross-language standard. C# và Python phải chạy cùng golden input → canonical bytes → expected hash, gồm MCQ/TF/Essay, tiếng Việt, null/defaults, số và thay đổi reference/status. Không bật v2 nếu profile/golden vectors chưa được nghiệm thu.

### 15.5. Wire contract visual v2

JSON camelCase, UTF-8. Envelope giữ `jobId`, `jobType = ai.visual.generate`, `schemaVersion = 2`, UUID `messageId`, nullable `correlationId`, UTC `requestedAt`. Request/event DTO strict; unsupported schema version reject rõ. V1 assignment events không đổi.

#### 15.5.1 Binding chung

Request và mọi event visual có các fields dưới đây:

| Field | Type | Bắt buộc |
|---|---|---|
| `operationId` | UUID | Có |
| `assignmentJobId` | UUID | Có |
| `sourceSequence` | integer > 0 | Có |
| `questionId` | UUID | Có |
| `questionVersion` | integer > 0 | Có |
| `questionSnapshotHash` | 64 lowercase hex | Có, expected hash của Backend |
| `snapshotHashProfile` | string | Có, profile được hai bên support |
| `visualId` | UUID | Có, target reservation |
| `visualVersion` | integer > 0 | Có, target reservation |

Các field identity trong snapshot/manifest phải bằng binding chung. Không match bằng stem text, `orderIndex`, tên file hay chỉ version number. Với G0 failure chưa đọc được snapshot, event vẫn echo expected binding của request; không thay bằng `unknown` hoặc version 1 mặc định.

#### 15.5.2 Requested

Routing key: `ai.visual.generate.requested`. Ngoài envelope/binding chung:

| Field | Type / quy tắc |
|---|---|
| `idempotencyKey` | Nonempty string, bind operation + exact snapshot + options; same key khác request hash là conflict |
| `visualPolicy` | Wire values `off`, `auto`, `required` (enum OFF/AUTO/REQUIRED); Backend truyền explicit, không dựa default |

| `questionSnapshot` | Inline snapshot hoặc null |
| `snapshotArtifactRef` | ArtifactRef hoặc null; đúng một snapshot source |
| `deadlineAt` | UTC timestamp, deadline operation không reset khi redelivery |
| `sourceVisual` | Null hoặc `{sourceVisualId, sourceVisualVersion}` cho regenerate; chỉ precondition, không cấp target |

`auto` chỉ tự tạo hình khi nội dung câu hỏi phụ thuộc vào hình (ví dụ “dựa vào hình”). Bài hình học tự đủ dữ kiện trả `NOT_REQUIRED`. Giáo viên vẫn có thể yêu cầu tạo hình bằng `required`; với template được hỗ trợ, AI tạo candidate để review dù đề không nhắc đến hình.

Production ưu tiên artifact ref; inline dùng cho payload nhỏ/test theo broker size limit đã chốt. Snapshot cần wrapper schema/version được chốt cùng hash profile. Options như locale/output/config phải có profile versioned và tham gia idempotency; không thêm optional field tự do trước khi thống nhất schema.

Reservation validation diễn ra ở Backend khi enqueue và attach; AI verify internal request bindings. Nếu cần AI kiểm chứng reservation trực tiếp, chốt token/verifier protocol trước rollout, không giả định đã có endpoint.

#### 15.5.3 Progress và terminal events

| Routing key | Payload ngoài envelope/binding | Backend xử lý |
|---|---|---|
| `ai.visual.generate.progress` | `stage`, `attempt` > 0 | Update operation, không approve/attach artifact |
| `ai.visual.generate.completed` | `necessity`, `manifest`, `manifestRef` | Chỉ candidate `REVIEW_REQUIRED`, đối chiếu manifest và stored bytes |
| `ai.visual.generate.decided` | `status`, nullable `necessity`, `decisionReason`, nullable `detailCode` | Kết thúc pending cho non-artifact outcome |
| `ai.visual.generate.failed` | nullable `necessity`, `failedStage`, nullable `gateId`, `errorCode`, nullable `detailCode`, `attempt`, `retryable` | Terminal failed, lưu finding và không thay approved candidate hợp lệ |

Completed yêu cầu necessity resolved (`optional` hoặc `required`). Decided status: `NOT_REQUIRED`, `DISABLED`, `UNSUPPORTED`, `BLOCKED_BY_QUESTION`, `STALE`. Trust failure AUTO/OFF giữ necessity null; REQUIRED giữ required. Null không được tự map thành optional. Necessity unknown hoặc unresolved dependency phải chặn publish cho đến khi được xử lý theo master spec.

**INT-06:** Terminal event có stable `messageId` cho cùng committed outcome khi resend; broker retry giữ operation/job/target identities. Backend dedupe message và enforce terminal transition theo operation; conflicting terminal outcomes là conflict. Progress đến sau terminal không reopen operation. At-least-once transport không phải exactly-once business processing.

#### 15.5.4 ArtifactRef và manifest

ArtifactRef v2:

```json
{
  "storageProfileId": "stem-private-v1",
  "objectKey": "stem-visual/<operationId>/<visualId>/<visualVersion>/output.svg",
  "mimeType": "image/svg+xml",
  "checksumSha256": "<64 lowercase hex>",
  "sizeBytes": 12345,
  "dimensions": [1024, 768]
}
```

Đây là minh họa shape, placeholder checksum không phải payload hợp lệ. `sizeBytes` integer > 0; `dimensions` null hoặc hai integers > 0. `storageProfileId` resolve bucket/prefix/permissions bằng config server; không cho caller chọn arbitrary bucket, local path hay network URL. Credentials và signed URLs không nằm trong queue/manifest.

Manifest giữ fields hiện có và bổ sung operation binding/hash profile, necessity, exact template/schema/renderer/config versions và hashes của problem/requirement/spec. Có snapshot/problem/requirement/spec refs, canonical output ref, optional preview ref, report/audit refs. `questionId` bắt buộc production. `manifestRef` trỏ manifest JSON immutable; nội dung inline `manifest` phải bằng nội dung object đã kiểm checksum. Manifest không chứa ref/hash của chính nó gây vòng hash; ref đó nằm ở event/DB.

G7/G8/G9 mỗi gate đúng một passed report; mọi mandatory gate thất bại/thiếu phải chặn completed. Report chứa gate/rule codes, verifier version và bindings cần thiết. Chỉ completed sau G10 durable commit toàn bộ artifacts/audit. Backend verify identity/status, required report inventory và artifact integrity; các mathematical verifiers thuộc AI.

### 15.6. Storage và delivery

**INT-07:** AI storage adapter dùng cùng authorized object storage contract với Backend. Upload staging immutable objects, kiểm tra persisted checksum, rồi commit immutable manifest/pointer. Partial upload không phát completed. Retry reuse committed output chỉ khi full input/config/audit binding đúng; không chỉ so SVG hash.

Backend cấp URL có thời hạn sau permission check cho teacher/student. Database và review JSON giữ object refs, không lưu signed URL làm identity. Reference/problem/audit artifacts chỉ teacher/service; student chỉ nhận approved safe visual và public question content. SVG/output phải qua các security/leakage gates của master spec.

AI terminal publication cần recovery: persist outcome/event identity trước gửi; resend khi publish thất bại mà không tạo visual version mới. Broker retry/dead-letter có deadline/global attempt budget, domain invalid failures không retry vô ích. Queue/exchange names, allowed prefixes, expiry/retention, size/time limits là deployment profile phải chốt trước integration.

### 15.7. Sửa câu, regenerate, approval và publish

**INT-08:** Sửa stem/choices/statements/reference tạo immutable question revision mới, update current pointer bằng expected-version CAS và làm approval cũ stale. Không giữ upstream `passed` cho content giáo viên đã sửa. Save edit không tự là verification. Giáo viên xem nội dung và đáp án rồi gọi `POST /api/exam-imports/{jobId}/questions/{questionId}/visuals/confirm-question` với `questionVersion` và `snapshotHash` hiện tại. Backend kiểm quyền, giai đoạn review và đáp án, sau đó tạo revision mới với `teacherVerification: { verifiedByUserId, verifiedAt }` trong snapshot đã hash. `verificationStatus` AI vẫn là `needs_review`; revision có xác nhận hợp lệ mới đủ điều kiện tạo hình/publish. Sửa tiếp tạo revision mới không có xác nhận. AI G1 chấp nhận `passed` hoặc `needs_review` có `teacherVerification` hợp lệ gắn với version > 1.

Reorder UI không đổi snapshot revision nếu hash profile loại orderIndex. Đổi score chỉ không regenerate khi được profile xác định là metadata ngoài visual snapshot; không tự quyết định theo tên field.

**INT-09:** Regenerate reserve target version mới bằng Backend transaction/CAS; sourceVisual chỉ kiểm precondition. Completed cũ đến sau edit/cancel lưu history/stale, không attach current. Candidate mới failed không invalidate approval cũ nếu snapshot vẫn đúng.

Approval API nhận expected questionVersion/snapshotHash và exact visualId/version, kiểm owner/permission, operation validity, reports và stored checksums. Persist actor/time và exact binding; không approve latest tự động.

**INT-10:** Publish tạo `AssignmentQuestion` với ID review đã cấp và pin revision/approved candidate trong cùng transaction/CAS. Nếu edit cạnh tranh làm current version đổi, publish conflict. Required visual thiếu/stale/unapproved hoặc necessity chưa resolved thì block. Optional visual chỉ được remove khi đề tự đủ và question review còn hợp lệ. Một visual unsupported không tự trở thành optional.

Frontend render stem và approved figure như hai phần của cùng câu hỏi. Hạ tầng `ImageKey/figureUrls` có thể dùng để delivery, nhưng không thay candidate identity/approval. Muốn hình ở giữa đoạn đề phải bổ sung versioned placement/content-block contract; draft này dùng figure block sau stem, trước choices/statements. Trả review candidate riêng và không dùng nó cho student publish.

### 15.8. Migration và phần việc hai bên

| Backend | AI Services |
|---|---|
| Giữ AI sequence/raw questions, persisted mapping | Giữ assignment generation v1 và final quality gates |
| Review revisions + unique/CAS + reservation | Visual v2 DTOs và strict binding verification |
| Snapshot/hash profile + cross-language fixtures | Cùng profile/fixtures, bytes checksum trước deserialize |
| Outbox publisher và visual consumers/dedupe | Dùng target identity, bỏ tự tăng version |
| Shared authorized storage + signed URL delivery | Storage resolver/adapter production, durable manifest |
| Edit invalidation, approval APIs, publish pinning | Stable terminal events, idempotent retries/audit |

Schema v2 rollout consumer trước producer, feature flag mặc định OFF. Không đổi shape v1 silently; phân luồng theo schemaVersion với migration/topology đã thống nhất. V1 local preview không được attach/publish như v2 production candidate. Không bật thêm capability chỉ vì enum đã có; dùng accepted template registry.

Các quyết định còn cần chốt: hash profile/golden vectors (ADR-02), reservation/event identity (ADR-03), snapshot wrapper và v1/v2 routing (ADR-01), storage/deadline/retention limits (ADR-06), teacher-verification provenance/eligibility. Các mục này là release blockers, không ngăn hai bên triển khai draft DTO và adapter trong feature flag.

#### 15.8.1 Quy tắc database migration bắt buộc

**INT-11:** Migration Backend phải sinh bằng EF Core CLI sau khi sửa entity/configuration. Không tự tạo, chỉnh tay, gộp hoặc viết lại migration/designer đã sinh; không chỉnh tay model snapshot để làm diff theo ý muốn. Không sửa migration đã merge/áp dụng. Nếu migration mới chưa áp dụng bị sai: sửa model/configuration, remove migration bằng CLI rồi generate lại. Baseline snapshot không khớp phải điều tra/reconcile lịch sử bằng tooling và review riêng; không tự sửa snapshot để né diff.

Chạy từ `D:\Code\VSCode\CSharp\Capstone\BackEnd` (paths theo README Backend):

```powershell
dotnet ef migrations add AddStemVisualReviewMetadata --project src/TuteClass.Infrastructure --startup-project src/TuteClass.API --context ApplicationDbContext --output-dir Persistence/Migrations
dotnet ef migrations list --project src/TuteClass.Infrastructure --startup-project src/TuteClass.API --context ApplicationDbContext
dotnet ef migrations script --idempotent --project src/TuteClass.Infrastructure --startup-project src/TuteClass.API --context ApplicationDbContext
```

Remove chỉ migration mới chưa áp dụng:

```powershell
dotnet ef migrations remove --project src/TuteClass.Infrastructure --startup-project src/TuteClass.API --context ApplicationDbContext
```

Sau review SQL và kiểm chứng trên database test, apply bằng deployment workflow được phép:

```powershell
dotnet ef database update --project src/TuteClass.Infrastructure --startup-project src/TuteClass.API --context ApplicationDbContext
```

Tên migration minh họa; không chạy database update/remove tự động chỉ vì tài liệu có command. Commit generated migration/designer/snapshot cùng model/configuration; ghi CLI commands, migration name và SQL/schema validation evidence trong PR. Thay đổi chỉ thuộc metadata STEM Visual, không chỉnh schema/luồng Question Generation ngoài phạm vi được yêu cầu. Kiểm diff để không drop/recreate bảng hoặc thay cột không liên quan.

#### 15.8.2 Contract Backend–Frontend

**INT-12:** Backend là nguồn quyết định current revision, selected/approved visual và quyền publish. Frontend không nhận broker event AI trực tiếp, không tự cấp version/hash/visual ID, không ghép hai danh sách theo index/sequence hoặc chọn candidate mới nhất. Mỗi question response chứa visual binding của chính câu đó. Routes/DTO dưới đây là contract mục tiêu; route names phải chốt với Backend trước implementation, không xác nhận API đã có.

Question review response giữ content fields hiện có và thêm:

| Field | Type / ý nghĩa |
|---|---|
| `questionId` | UUID giữ từ review đến publish |
| `questionVersion` | Current revision > 0 |
| `questionSnapshotHash` | Hash current revision, Frontend chỉ echo |
| `orderIndex` | Display order, không dùng map visual |
| `visual` | Null khi chưa có visual metadata, hoặc object dưới đây |

Visual object:

| Field | Type / quy tắc |
|---|---|
| `necessity` | `optional`, `required`, null nếu chưa resolved |
| `generationStatus` | `PENDING`, `REVIEW_REQUIRED`, `NOT_REQUIRED`, `DISABLED`, `UNSUPPORTED`, `BLOCKED_BY_QUESTION`, `STALE`, `FAILED`; đây là operation state, không phải approval |
| `activeOperationId` | UUID hoặc null, cho operation đang được theo dõi |
| `selectedCandidate` | Candidate được Backend chọn để review hoặc null |
| `approvedCandidate` | Exact candidate đã duyệt và còn valid hoặc null; không tự thay bởi candidate mới |
| `canApprove`, `canRegenerate`, `canRemove` | Backend-computed booleans, server vẫn recheck khi action |
| `issues` | Safe typed codes/messages; không chứa private reference cho student |

Candidate DTO chứa `visualId`, `visualVersion`, `questionId`, `questionVersion`, `questionSnapshotHash`, `outputHash`, `mimeType = image/svg+xml`, `artifactUrl`, UTC `urlExpiresAt`, `approvalStatus` (`pending`, `approved`, `rejected`, `stale`) và safe verification summary. URL sinh sau permission check, không là identity. Có thể selected B đang review và approved A vẫn valid trên cùng snapshot; pending/failed regenerate không xóa A. Student/published response chỉ trả approved exact SVG được pin, không candidate history, source TeX, reports private hoặc answer/reference.

**INT-13:** Khi render teacher candidate, Frontend đối chiếu questionId/version/hash của candidate với question đang hiển thị; mismatch thì không hiển thị như current, refresh dữ liệu. SVG chỉ được nhúng như ảnh từ authorized artifact URL (ví dụ `<img src="...">`), không inject raw SVG qua innerHTML, không compile TikZ. Nền/nét/font theo REN-06; URL hết hạn refresh qua Backend, không regenerate visual hoặc đổi candidate. Frontend không sửa text SVG để khớp đề.

Actions dùng authenticated Backend API, gửi expected bindings:

| Action | Input bắt buộc | Kết quả |
|---|---|---|
| Save question edit | questionId, expected questionVersion/hash, edited fields | Revision hiện hành mới, visual stale nếu material change |
| Regenerate | questionId, expected questionVersion/hash, idempotencyKey; source visual identity nếu có | Backend reserve/enqueue; trả operationId và target visualId/version |
| Approve/reject | questionId, expected questionVersion/hash, exact visualId/version, expected outputHash | Backend recheck, trả updated review state |
| Remove optional visual | questionId, expected questionVersion/hash, exact visualId/version | Backend kiểm necessity/self-contained question; required không được silent remove |
| Publish | Expected review revision/concurrency token và exact selected question/approved visual bindings theo publish DTO đã chốt | Atomic validation/pinning; stale/missing-required block |

Conflict do stale revision trả HTTP 409 với machine code và current safe bindings; validation/publish block trả HTTP 422 với typed issues; 401/403 cho auth/permission. Frontend refresh và yêu cầu người dùng review lại, không auto-retry approval/publish trên revision mới. Việc save edit không tự approve hoặc tự coi verification passed.

Review updates qua polling hoặc SSE do Backend cung cấp; mọi update phải có question/operation binding. Response cũ đến sau navigation/edit/refresh không được overwrite state mới; cache keyed theo questionId/version và visualId/version/outputHash. Delete/reorder giữ identity, không tái gán SVG cho câu khác. Null visual/necessity không chứng minh câu optional hoặc publishable; UI hiển thị trạng thái chưa xác định, Backend giữ publish gate.

Frontend chỉ gửi nội dung câu và các expected tokens cần thiết; Backend dựng snapshot/hash/operation từ dữ liệu authoritative, không tin hash hoặc artifact URL do Frontend tự tính/gửi như nguồn sự thật. GenerationStatus và approvalStatus là hai trạng thái riêng.

### 15.9. Integration acceptance

| ID | Scenario | Expected |
|---|---|---|
| I01 | AI sequences khác display order; duplicate/missing sequence | Mapping đúng source sequence; invalid reject, không tự đếm thay |
| I02 | Generation redelivery/concurrent duplicate; DB rollback sau upload | IDs không đổi khi commit/retry; không overwrite committed object; không outbox trỏ snapshot thiếu |
| I03 | MCQ/TF/Essay golden fixtures ở C# và Python | Canonical bytes/hash giống nhau, material change đổi hash |
| I04 | Bytes checksum đúng nhưng canonical/expected hash hoặc identity sai | AI reject trước extract/render |
| I05 | Same idempotency key khác options/snapshot | Conflict; không reuse hoặc overwrite output |
| I06 | Hai regenerate cùng source version | Target reservations unique; active selection Backend quyết định |
| I07 | Edit khi render đang chạy; completed đến muộn | History/stale; không attach current, approval cũ mất hiệu lực |
| I08 | G7/G8/G9 thiếu/duplicate/failed; output/manifest checksum sai | Không review-ready completed/attach |
| I09 | Partial storage upload hoặc terminal publish failure | Không ready partial; retry recover đúng identity/event |
| I10 | AUTO/OFF trust fail; REQUIRED fail; mọi decided outcome | Nullable necessity round-trip; pending kết thúc, required semantics giữ |
| I11 | Progress/duplicate terminal sau terminal | Không reopen/tạo candidate trùng; conflict có audit |
| I12 | Approve A, candidate B failed với cùng snapshot | A còn valid; publish pin A |
| I13 | Required missing/stale, unresolved necessity, concurrent edit/publish | Publish block/conflict |
| I14 | Unauthorized review/download; student fetch private reference | Access layer từ chối; student chỉ nhận approved safe output |
| I15 | Feature OFF và assignment v1 regression | Generation giữ contract; required dependency không silent publish |
| I16 | Teacher edit chưa reverified; round-trip mapper/reference | Không reuse passed cũ; raw reference không bị fallback sửa trong snapshot |
| I17 | Migration review và apply trên database test | Sinh bằng CLI, không hand-edit; diff/SQL không đổi tables/columns ngoài STEM Visual scope |
| I18 | Frontend reorder/delete, navigation và response đến muộn | Hình bind đúng question/revision; response cũ không overwrite state mới |
| I19 | URL SVG hết hạn, selected B/approved A, student preview | Refresh URL không đổi identity; publish pin A hợp lệ; student không nhận unapproved/private artifacts |
| I20 | FE approve/publish với stale tokens; SVG injection | Backend conflict/block; FE refresh không tự approve revision mới, không inject raw SVG |

Acceptance report phải ghi contract revision, code revisions, test IDs/results, storage/broker profile và remaining limitations. Tài liệu này chưa xác nhận bất kỳ scenario nào đã pass.

### 15.10. Code anchors để triển khai

- AI assignment schema/handler: `app/schemas/assignment_generation.py`, `app/workers/handlers/assignment_generation_handler.py`.
- AI visual contracts/adapter/handler/store: `app/schemas/stem_visual.py`, `app/services/stem_visual/snapshot_adapter.py`, `app/workers/handlers/visual_generation_handler.py`, `app/services/stem_visual/artifact_store.py`.
- Backend repo: `src/TuteClass.Application/Services/Assignments/Helpers/AssignmentGenerationResultMapper.cs`, `AssignmentService.AiGenerateEvents.cs`, `AssignmentService.Publish.cs`.
- Backend event dispatch: `src/TuteClass.Infrastructure/Messaging/ExamImportEventMessageProcessor.cs`.

Các anchors mô tả baseline; entity/API migrations cụ thể thuộc PR triển khai, không được hiểu là đã tồn tại chỉ vì được nêu trong contract.

### 15.11. AI mapping baseline trước integration v2 — historical

Mục 11 giữ trạng thái kiểm tra trước remediation để truy vết. Trạng thái hiện hành và evidence nằm tại mục 12; các câu “chưa triển khai” ở mục 11 không còn mô tả working tree hiện tại.

Phần mapping đã được triển khai phía AI, chưa phải acceptance toàn bộ wire contract v2:

- `map_generated_questions_to_snapshots` nhận final questions và mapping `sourceSequence → (questionId, questionVersion)` do Backend cấp; không dùng vị trí list làm identity, reject mapping thiếu/thừa, duplicate sequence/ID và version invalid. Assignment generation v1 tiếp tục trả questions như cũ, không tự gọi adapter trước khi Backend cấp ID.
- Visual DTO nhận `schemaVersion = 2` với binding chung và timezone-aware deadline. Handler dùng reserved visual identity, kiểm snapshot assignment ID/sequence/question ID/version/hash trước pipeline và đối chiếu manifest trước completed. Mọi visual event echo expected binding, kể cả G0/transport failure.
- Artifact input v2 chỉ đọc qua injected `snapshot_loader(ArtifactRef) → bytes`; không đọc arbitrary local path. Handler verify bytes checksum trước deserialize. Composition production chưa cấu hình resolver này; thiếu resolver trả typed failure, không fallback local path.
- Terminal message IDs được dẫn xuất ổn định theo visual job ID/event family để resend cùng job giữ ID. Đây chưa thay thế persisted outcome/outbox recovery hoặc operation idempotency xuyên restart.
- `snapshotHashProfile = python-json-v1` gọi helper Python hiện tại, chỉ dùng local/integration development. Profile khác bị reject rõ; **chưa phải canonicalization standard đã nghiệm thu với C#**. Không gửi production profile `stem-snapshot-v1` trước khi chốt ADR/golden vectors.
- Output vẫn dùng local store ở composition hiện tại. ManifestRef, ArtifactRef storage profile/size, extended manifest operation/audit bindings và production storage commit của mục 5–6 chưa được triển khai. Không coi completed local có binding v2 là production candidate đủ contract.

Backend phải triển khai mapping/revisions/reservations/outbox/consumer và review/publish gates. Rollout production vẫn bị chặn bởi các phần còn thiếu trên; không thay đổi assignment generation v1 để nhúng URL ảnh vào stem.

### 15.12. AI implementation hiện hành và evidence

Nhánh visual v2 độc lập, flag `STEM_VISUAL_V2_ENABLED=false` mặc định. Assignment generation v1 không gọi visual worker nhưng **có** nhánh figure-first tạo `figureSource` và `visualRole` trước final output. `map_generated_questions_to_snapshots` dùng source sequence và Backend IDs/versions; visual worker dùng reservation và expected hash Backend cấp.

Nhánh v2 dùng `stem-snapshot-draft-1`: canonical JSON theo UTF-16 key order, C# decimal-safe numbers và SHA-256. Sáu golden vectors của Backend được lưu ở `tests/fixtures/stem_visual_golden_vectors.json`; Python và C# cùng kiểm canonical bytes/hash. Snapshot ref có storage profile/size/checksum và authorized key; raw bytes được kiểm trước parse/hash/schema. `python-json-v1` chỉ còn cho nhánh local/v1. Inline v2 chỉ dùng local/test và vẫn phải giữ exact hash/binding.

ArtifactStore v2 dùng S3 conditional create và read-back checksum; keys nằm dưới operation/visual reservation. Manifest v2 có exact bindings, necessity, template/version, renderer/config version, canonical hashes, required refs và bound G7/G8/G9 reports. Event completed có `manifestRef` tới immutable JSON; `outputRef` chỉ trỏ SVG. Audit là artifact riêng. Terminal outcome được lưu theo operation trước khi publish broker; retry/restart gửi nguyên event đã lưu. Same reservation với request khác bị conflict. Storage phải dùng cùng bucket/profile Backend tại deployment.

Renderer là `NativeSvgRenderer` viết bằng Python, chạy ngay trong worker, không cần Docker image hay TeX. Font Latin Modern được nhúng với checksum ghim. G7–G9 kiểm SVG thực tế trong tập con đóng: tọa độ geometry/nhãn, màu đen và việc lộ đáp án. Registry và acceptance của từng template vẫn bắt buộc; lỗi render trả typed render failure.

Local evidence: real TeX container, local MinIO conditional writes/replay, RabbitMQ delivery/exact terminal resend, Python golden/profile negative cases, altered SVG negative cases, và C# harness deserialize DTO Backend thực tế + verify hashes/manifest/artifacts. Commands:

```powershell
docker build -t tuteclass-stem-tex:local tools/stem-tex
$env:STEM_TEST_RENDERER_IMAGE = docker image inspect tuteclass-stem-tex:local --format '{{.Id}}'
$env:STEM_TEST_MINIO_IMAGE = docker image inspect minio/minio:latest --format '{{.Id}}'
$env:STEM_TEST_RABBIT_IMAGE = docker image inspect rabbitmq:4-management --format '{{.Id}}'
$env:STEM_SAVE_CONTRACT_FIXTURE_DIR = 'artifacts/stem-contract-check'
python -m pytest tests/unit/services/stem_visual/test_production_contract.py tests/integration/test_stem_visual_s3.py -m 'not requires_broker'
python -m pytest tests/integration/test_stem_visual_broker.py -m requires_broker
dotnet run --project tests/contracts/stem-wire -- artifacts/stem-contract-check tests/fixtures/stem_visual_golden_vectors.json
```

Local tests chứng minh wire/bytes/replay của **một template**, chưa là acceptance production. Backend producer vẫn OFF cho đến khi exact template/version, renderer image/version, config version, shared storage, broker topology và Frontend review/publish hoàn tất. FE DTO/API, permissions, publish gate và DB migrations thuộc Backend/Frontend; AI không sửa migration. Teacher rubric đối chiếu SVG với mẫu SGK và deployment smoke qua broker/PostgreSQL vẫn cần nghiệm thu trước bật flag.

---

## 16. Ma trận nghiệm thu 10 nhóm hình vẽ THPT (64 ca mục tiêu)

Đây là taxonomy **hình vẽ** G1–G10, khác với gate G0–G12 của pipeline. Một hình có thể thuộc nhiều nhóm. `app/services/stem_visual/taxonomy.py` là registry mã nhóm và chỉ tiêu ca kiểm thử. Có mẫu nhận diện trong một nhóm không đồng nghĩa mọi trường hợp của nhóm đã được hỗ trợ.

Mỗi artifact production ghi `visualFamilies` trong `audit.json` từ `ProblemData` đã trích xuất. Đây là nhãn theo nhóm cho truy vết và báo cáo; không phải chứng chỉ đạt toàn bộ các ca thuộc nhóm. `VisualResultManifest` vẫn giữ nguyên wire contract hiện hành.

### 16.Quy tắc nghiệm thu từng ca

Một ca đạt khi snapshot, dữ kiện trích xuất, `VisualSpec`, SVG sau TikZ và bản xem trước đều đồng nhất. Oracle phải kiểm tra quan hệ toán học (tọa độ, thuộc cạnh/mặt, tiếp xúc, giao cắt, chiều góc, miền xác định), quy ước SGK (nét thấy/khuất, rỗng/đặc, nền trắng, nét đen), vị trí nhãn và dữ kiện lộ ra. Biên dịch TikZ thành công không đủ. Nếu thiếu dữ kiện hoặc có mâu thuẫn, kết quả đúng là từ chối có mã cụ thể; không dùng hình chung để báo thành công.

Chỉ hiển thị **dữ kiện đã cho**. Khi đề yêu cầu tìm nghiệm, tọa độ, công thức, cực trị, đồ thị hoặc thiết diện, hình không được điền kết quả đó. Ca kiểm thử phải có bản âm: đổi một dữ kiện, đảo một quan hệ hoặc thêm một mâu thuẫn rồi xác nhận pipeline không giữ hình cũ hay tự suy đoán.

### 16.64 ca mục tiêu

| ID | Nội dung | Oracle chính |
| --- | --- | --- |
| G1-01 | Tam giác thường với cạnh và góc đã cho | Góc, cạnh và nhãn dữ kiện khớp; không ghi cạnh cần tính |
| G1-02 | Tam giác vuông, cân, đều | Ký hiệu vuông/bằng nhau đúng giả thiết |
| G1-03 | Tứ giác bình hành, thang, thoi, chữ nhật, vuông | Song song, góc, cạnh thuộc đúng loại hình |
| G1-04 | Đường cao, trung tuyến, phân giác, trung trực | Chân đường, trung điểm, phân đôi góc đúng |
| G1-05 | Đường tròn nội tiếp và ngoại tiếp | Tiếp xúc/đi qua đỉnh, tâm đúng quan hệ |
| G1-06 | Tiếp tuyến, dây và cung tròn | Bán kính vuông góc tiếp tuyến, dây có hai đầu trên tròn |
| G2-01 | Hai đường song song, vuông góc và giao điểm | Góc và giao điểm đúng, không nhầm đường kéo dài |
| G2-02 | Góc có hướng và góc giữa vectơ | Chiều quay, gốc và đầu vectơ đúng |
| G2-03 | Tịnh tiến và đối xứng | Ảnh điểm/đường bảo toàn quan hệ và khoảng cách |
| G2-04 | Phép quay và vị tự | Tâm, chiều, tỉ số và ảnh hình đúng |
| G2-05 | Đồng dạng và đồng quy/thẳng hàng | Tỉ lệ, giao điểm, điểm thuộc đường đúng |
| G3-01 | Điểm, vectơ và khoảng cách trong Oxy | Trục cùng tỉ lệ, vị trí và hướng vectơ đúng |
| G3-02 | Hai đường thẳng cắt/song song/vuông góc | Hệ số và giao điểm đúng hoặc không có |
| G3-03 | Đường thẳng với đường tròn | Số giao điểm, tiếp xúc và vị trí đúng |
| G3-04 | Elip, tiêu điểm và đường chuẩn | Trục, tiêu điểm/đường chuẩn đúng khi là dữ kiện |
| G3-05 | Hypebol, hai nhánh và tiệm cận | Không nối qua tiệm cận, cùng tỉ lệ trục |
| G3-06 | Parabol, tiêu điểm, tiếp tuyến | Đỉnh, trục, tiếp tuyến đúng và không lộ đáp án |
| G4-01 | Góc dương, âm và quá một vòng | Cung có hướng và điểm cuối đồng vị trí khi đồng dư |
| G4-02 | Sin, cos, tan, cot và hình chiếu | Trục, nét chiếu, dấu theo góc phần tư đúng |
| G4-03 | Nghiệm phương trình và dây cung | Không ghi nghiệm nếu đó là yêu cầu; dây chỉ khi đã cho |
| G4-04 | Góc liên quan và tham số | Không thay góc biến thiên bằng một giá trị cố định như dữ kiện |
| G5-01 | Hàm bậc nhất và bậc hai | Trục, đỉnh, giao điểm theo biểu thức/miền xác định |
| G5-02 | Hàm bậc ba và bậc bốn trùng phương | Số nhánh và cực trị đúng đạo hàm |
| G5-03 | Phân thức hữu tỉ | Loại điểm cực, tách nhánh và tiệm cận |
| G5-04 | Hàm lượng giác | Chu kỳ, biên độ, pha và đoạn được cho |
| G5-05 | Hàm mũ và lôgarit | Miền xác định, tiệm cận và giao trục |
| G5-06 | Hàm trị tuyệt đối và căn thức | Góc gấp/đầu miền và nhánh hợp lệ |
| G5-07 | Hàm từng đoạn | Đầu mút rỗng/đặc đúng dấu bất đẳng thức |
| G5-08 | Nhiều hàm trên cùng trục | Chung hệ tỉ lệ, không nhầm nhãn/nhánh |
| G6-01 | Giao điểm và nghiệm đồ thị | Điểm đánh dấu phải là dữ kiện hoặc không lộ đáp án |
| G6-02 | Tiếp tuyến và cát tuyến | Tiếp xúc đúng đạo hàm, cát tuyến đúng giao điểm |
| G6-03 | Tiệm cận đứng, ngang, xiên | Nét đứt, không có nhánh băng qua điểm loại |
| G6-04 | Cực trị và điểm uốn | Vị trí đúng khi được phép hiển thị |
| G6-05 | Đối xứng | Trục/tâm đúng trên hình, không suy đoán từ bố cục |
| G6-06 | Điểm rỗng/đặc, giới hạn một phía | Đầu mút và nhánh đúng miền xác định |
| G6-07 | Miền xác định và vị trí tương đối | Khoảng không xác định không có nét đồ thị |
| G7-01 | Khoảng, đoạn và nửa khoảng | Đầu rỗng/đặc và hướng chính xác |
| G7-02 | Hợp, giao và hiệu hai tập | Chỉ hiển thị tập kết quả nếu đã được cho |
| G7-03 | Nghiệm bất phương trình trên trục số | Biên và vùng đúng dấu, không lộ nghiệm cần tìm |
| G7-04 | Dãy điểm, hội tụ và vô cực | Thứ tự, giới hạn/chiều mũi tên đúng |
| G8-01 | Hình chóp, tứ diện | Đỉnh, đáy, cạnh và mặt đúng incidence |
| G8-02 | Lăng trụ và hình hộp | Cạnh tương ứng song song, mặt đáy đúng |
| G8-03 | Lập phương và hộp chữ nhật | Cạnh thấy/khuất theo phép chiếu nhất quán |
| G8-04 | Hình trụ và hình nón | Đáy elip, đường sinh, phần cung khuất |
| G8-05 | Nón cụt và cầu | Biên và thiết diện chuẩn đúng đối tượng |
| G8-06 | Đường chéo và điểm trên cạnh/mặt | Điểm phụ thuộc đúng cạnh/mặt, nhãn không chồng |
| G8-07 | Nhiều mặt che khuất | Chỉ đoạn thật sự bị che dùng nét đứt |
| G9-01 | Hai đường thẳng song song/vuông góc | Phân biệt quan hệ 3D với hình chiếu 2D |
| G9-02 | Hai đường chéo nhau | Không đánh dấu giao điểm biểu kiến |
| G9-03 | Đường thẳng song song/vuông góc mặt phẳng | Chân, dấu vuông và mặt chứa góc đúng |
| G9-04 | Hai mặt phẳng và giao tuyến | Giao tuyến nằm trên cả hai mặt |
| G9-05 | Thiết diện tam giác | Đỉnh thiết diện thuộc đúng cạnh/mặt |
| G9-06 | Thiết diện tứ giác phức tạp | Thứ tự đa giác và cạnh thấy/khuất đúng |
| G9-07 | Hình chiếu song song/vuông góc | Chân chiếu và hướng chiếu đúng |
| G9-08 | Góc giữa đường và mặt | Góc nằm trong mặt phẳng chứa hình chiếu |
| G9-09 | Góc nhị diện | Mặt phẳng đo vuông góc giao tuyến |
| G9-10 | Khoảng cách, đường cao | Đoạn ngắn nhất vuông góc đúng đối tượng |
| G10-01 | Điểm và vectơ Oxyz | Ba tọa độ và hướng trục nhất quán |
| G10-02 | Đường thẳng và mặt phẳng Oxyz | Điểm thuộc đường/mặt đúng phương trình |
| G10-03 | Mặt cầu Oxyz | Tâm và bán kính đúng dữ kiện |
| G10-04 | Giao tuyến, giao điểm 3D | Không nhầm giao nhau với chéo nhau |
| G10-05 | Hình chiếu trên mặt phẳng | Chân chiếu đúng tọa độ khi đã cho |
| G10-06 | Khoảng cách và góc Oxyz | Không dùng góc biểu kiến của hình vẽ làm góc 3D |
| G10-07 | Mặt cầu cắt/tiếp xúc mặt phẳng | Đúng 0/1/vô số giao điểm và đường tròn giao |

Chỉ tiêu theo nhóm: G1=6, G2=5, G3=6, G4=4, G5=8, G6=7, G7=4, G8=7, G9=10, G10=7; tổng 64. Mỗi ID cần một fixture hợp lệ, một biến thể âm và báo cáo `PASS`, `GAP` hoặc `UNVERIFIED` gắn revision. Bảng này là **danh sách nghiệm thu**, chưa phải tuyên bố 64 ca đã đạt.

---

## 17. Storage, version, events và concurrency
**STO-01:** Artifacts gồm snapshot hoặc durable authorized ref, problem, requirement, spec, source render khi có, canonical output, preview, verification reports và manifest. Keys có operation/job/visual/version; exact identity/hash của mọi artifact nằm trong manifest. Version identity uniqueness được enforce ngoài per-job directory.

**STO-02:** Existing version chỉ reuse khi full identity/input/config/output/audit hashes trùng và persisted bytes còn đúng checksums. Same SVG nhưng khác snapshot/problem/requirement/report không là idempotent. Manifest malformed, thiếu hash hoặc file corrupt phải fail closed; không catch rồi ghi đè.

**STO-03:** Atomic commit: write immutable temporary objects, verify stored checksums, validate manifest, commit pointer/manifest bằng create-if-absent hoặc transaction/CAS. Consumer không thấy partial ready set. Failure sau output upload giữ recoverable staging; retry không overwrite committed version. File implementation phải có equivalent atomic/concurrency semantics trước được gọi durable production storage.

**JOB-01:** Backend cấp target visual ID/version hoặc reservation token/CAS; request chứa expected source snapshot/version khi regenerate. Hai jobs cùng source không tự tính một target version. Worker verify reservation, không chọn `latest + 1`.

**JOB-02:** Idempotency key bind operation + exact snapshot + options/request identity. Duplicate/redelivery returns/reuses committed outcome, không tạo candidate nghiệp vụ khác. Event có stable event/operation identity để Backend dedupe; transport at-least-once có thể gửi lại cùng event, không hứa exactly-once delivery.

**JOB-03:** Pipeline không re-read changing question giữa stages. Backend khi attach/approve/publish dùng expected versions; late completed lưu history, không attach current snapshot. Cancel/stale có explicit outcome và artifact lifecycle policy. Candidate failed không invalidate approved bản cũ nếu snapshot còn đúng.

Events giữ routing `ai.visual.generate.requested/progress/completed/decided/failed` và schema version agreed BE/FE. Consumer topology, durable queue/retry/dead-letter và terminal publication được integration test riêng. Feature flag và accepted template registry điều khiển rollout; không bật capability chỉ vì enum tồn tại.

---

## 18. Retry, budgets và observability
**BUD-01:** Spec attempts = initial + max repairs; hiện slice cho max repairs integer 0–2, reject bool/noninteger/out of range. History giữ actual attempts, spec fingerprint, findings và generation failures. Changed spec với same findings vẫn được tiếp tục trong budget; same spec+same findings mới là stagnation.

**BUD-02:** Render transient retries giữ validated spec; deterministic invalid data/spec/leakage không broker-retry vô ích. Repair output phải tạo new spec revision rồi G5–G9 chạy lại. Job deadline/global attempts tồn tại xuyên broker redelivery; local counters reset không được làm budget vô hạn.

**BUD-03:** Proposed benchmark defaults: max 100 elements/spec, 200 characters/label, viewport 2048×2048, output 5 MB, render deadline 10s, concurrency 2/worker. Chốt per-capability limits, numeric ranges, expression depth, sample count, TeX/conversion/verification/total deadline và max broker retries trước pilot. Đây không là SLO đã đo.

Metrics/logs gồm IDs/versions, capability/template/renderer, stages/rules, durations, attempts, failure codes, dedup hits, storage conflicts, teacher accept/regenerate, p50/p95. Không log full reference/secrets/private artifacts. Failure observability giữ stage gốc; artifact downloads qua permission layer.

---

## 19. Teacher review và publish
Review UI hiển thị question, visual và teacher-only reference, findings, versions, necessity và candidate history. Student preview không dùng artifact teacher-only. Giáo viên accept/reject/regenerate/remove optional visual; action có actor và expected snapshot/problem/visual versions.

**REV-01:** Approve exact verified candidate và snapshot, không “approve latest”. Permissions checked Backend. Question facts đổi làm approval stale; publish phải reverify/reapprove. Visual REQUIRED không được remove rồi silent publish; optional removal chỉ được nếu question tự đủ và upstream review vẫn hợp lệ.

**REV-02:** Publish pin exact approved question/visual versions và passed artifact hashes. Approved A vẫn có thể publish A nếu valid dù candidate B mới hơn; B failed không tự thay A. No current approval hoặc required output missing => block. AI-service không tự cấp approval.

---

## 20. Ma trận bắt lỗi và quy trình acceptance
Mỗi dòng cần baseline valid độc lập; mutate một invariant mỗi ca, assert exact gate/rule/code và no forbidden downstream call. Positive counterparts phải pass để tránh validator reject mọi thứ.

| Family | Positive variations | Negative mutations | Owner/rules |
|---|---|---|---|
| Boundary/trust | MCQ/TF/Essay round-trip, inline/ref | Wrong bytes/hash/identity/status, upstream mutation, duplicate IDs | CORE, DAT, G0/G1 |
| Decisions | AUTO/OFF/REQUIRED × need × supported × exposure | AUTO unsupported masked; provided vs requested table confused; unknown defaulted optional | DEC, G2 |
| Parsing/data | Renamed/reversed/equivalent units, declared supported forms | Extra/unparsed clause, missing/duplicate facts, claims as given | CAP, DAT, G3 |
| Typed refs/bijection | Arbitrary render IDs, valid owner/cardinality | Missing/extra/wrong-kind/nonexistent refs; duplicate semantic owner; endpoint mismatch | DAT, PLN, G5 |
| Labels/units | Legal point/given/unknown role text | Missing/blank label, cross-role text, sign/unit/token extra, Unicode answer | PLN, OUT, G5/G7–G9 |
| Graphs | Domain windows, extreme valid coefficients | False branch, pole connection, wrong axis, hidden ticks | GRF, G3/G5/G8 |
| Tables | Correct intervals/signs/limits | Reordered columns, wrong arrow, missing cell, undefined as zero, leaked complete answer | TAB, DEC, G8/G9 |
| Solids | Camera variation, renamed vertices | Wrong incidence, degenerate solid, false perpendicularity, hidden edge wrong | SOL, G3/G5/G8 |
| Actual output | Pinned font/layout and expected previews | All labels removed, marker removed, invisible group, transform offscreen, huge text, overlaps | REN/OUT, G6/G7 |
| Leakage/security | Given matching answer number, allowed math | Generic text, attributes/metadata, nested tspan, executable TeX/script/external URLs | REN/OUT, G6/G9 |
| Persistence | Full identical replay, committed artifact checksums | Same SVG different input, corrupt manifest, partial commit, changed report/output hash | STO, G10 |
| Transport/races | Dedupe replay, reserved versions | Concurrent regenerate, late completed, retry budget reset, terminal publish fail | JOB/BUD, integration |
| Review/publish | Approved exact version, optional removal | Stale/unauthorized approval, required missing, approve A attach B | REV, Backend G11/G12 |

### 16.1 Evidence levels

Unit proves local rule; service integration proves real components together; mock consumer test proves registration/dispatch/ACK only; real broker test proves topology/binding/retry/dead-letter; BE/FE integration proves version/approval/publish workflow. Report phải ghi level, không gọi mock test là chứng minh broker production.

### 16.2 Acceptance report mẫu

```text
Revision: commit hoặc SHA-256 fingerprint của file set; fixture revision:
Capability/template/schema/renderer/font/environment versions:
Obligation ID | implementation file:line | positive test IDs | negative test IDs
             | evidence level | command/result | status | unresolved finding
Statuses: PASS / GAP / UNVERIFIED / OUT_OF_SCOPE (contract reason required)
Benchmark: per-capability sample size, correctness/leakage/rejection/success/latency
Boundary regression/lint results; known limits; Backend/Frontend evidence:
Decision: accepted scope + disabled scope + remaining work
```

PASS chỉ khi evidence của revision hiện tại đủ và code review khớp rule. UNVERIFIED không đồng nghĩa confirmed bug nhưng không được completed. Findings cùng root cause nối family/rule; sửa cả family, không thêm blacklist cho riêng witness. Test count chỉ báo coverage volume.

### 16.3 Baseline hiện biết, chưa phải acceptance

Review phiên làm việc 12/10/2026 đã chạy **88 scoped tests pass, Ruff pass**; exploratory probes vẫn cho G7/G8/G9 pass khi xóa all labels, đổi `3 cm` thành `3 m`, thêm `data-answer="5 cm"`. AUTO graph/table/tetrahedron bị `NOT_REQUIRED` trước unsupported check. Storage chỉ compare output hash và handler tự tăng source version. Đây là findings của working tree tại review, chưa có fingerprint đóng băng; phải reproduce trên revision mới trước đóng. Không gọi correctness “đảm bảo tuyệt đối”.

---

## 21. Work packages, milestones và release
| Mốc | Deliverables | Dependency/exit |
|---|---|---|
| M0 Contract closure | Decision table, identity/hash/version/event ADR, owner/rule coverage map | Không unresolved breaking decision trong scope chạy |
| M1 Current remediation | Close DEC/OUT/STO/JOB findings, family tests, acceptance slice | G1–G10 required obligations pass; upstream unchanged |
| M2 Renderer spike | Ít nhất hai approaches, cả bốn visual types, SGK rubric, output/security/resource ADR | Evidence versions/formats/tolerances; chưa rollout |
| M3 Graph slice | Typed AST/domain/spec, independent evaluation, exposure/layout | Graph end-to-end accepted |
| M4 Table slice | Typed intervals/signs/limits/cells, deterministic analysis | Table end-to-end accepted, answer exposure tests |
| M5 Solid slice | 3D model/projection/visibility, constraints/layout | Solid end-to-end accepted |
| M6 Review integration | Real broker, Backend version/CAS/dedupe, FE preview, G11/G12 | Races/stale/permissions/publish pass |
| M7 Benchmark/pilot | Dataset/report, metrics, flags, rollback | Accepted templates only; old artifacts readable |

Estimate lại sau M0/M2; 20–29 ngày trong tài liệu cũ không bao phủ scope graph/table/3D mới. Không mở capability vì primitive/enum được thêm. Triển khai từng slice hoàn chỉnh, không tạo bốn renderer rồi để validators chung chưa đủ.

Benchmark từng capability cần independent fixtures và adversarial set với sample size công bố. Tham khảo scope cũ tối thiểu 100 supported + 30 adversarial; datasets mới phải bao phủ forms và boundaries riêng, không chia cơ học một tổng chung. Gates đề xuất: required inventory recall 100%, accepted-data consistency 100%, leakage 0, invalid-fixture rejection 100%, supported render success ≥95%, teacher acceptance pilot ≥80%. Latency/resources chốt trên environment measured; không giảm correctness gate để đạt success rate.

Definition of Done: contracts/version agreement, full required obligation evidence, relevant upstream regression/lint, pinned render/golden previews, real storage/broker/review/publish integration, budgets/security, observable failures, pilot/rollback đã thử. Feature hoàn thành chỉ cho accepted supported scope; unsupported scope công bố rõ.

---

## 22. ADR cần chốt và nguồn tham khảo
| ADR | Quyết định cần ghi | Chặn milestone |
|---|---|---|
| ADR-01 | Registry IDs/legacy mapping, event/request schema migration | M0/integration |
| ADR-02 | Hash normalization, unit/numeric equivalence/tolerances | M0/domain acceptance |
| ADR-03 | Backend version reservation/CAS, idempotency/event identity | M0/M6 |
| ADR-04 | Đã chọn native SVG (Python) → SVG duy nhất; bỏ TikZ/LaTeX | M2 |
| ADR-05 | Per-capability exposure matrix, audience boundaries | M3–M5 |
| ADR-06 | Resource/global retry/deadline/isolation/storage commit | M1/M2/pilot |
| ADR-07 | Shared Problem Data upstream migration, nếu được triển khai | Future architecture riêng |

Renderer dựng hình không tự bảo đảm semantic correctness, visibility hoặc absence of answer leakage; các điều này do G7–G9 và oracle kiểm.

---

## 23. Đề nằm ngoài template, lỗi và AI sửa câu (2026-12-12)

**Luồng tạo hình khi tạo bài tập.** Câu `visual_role = data` (figure-first) chạy policy REQUIRED; các câu khác chạy AUTO.
AUTO chỉ tạo hình khi đề nhắc tới hình, hoặc khi đề là bài **dựng hình nhiều bước** (plane construction ≥ 2 bước:
tiếp tuyến, đường cao, giao điểm...). Hình này là `optional`: giáo viên giữ hoặc bỏ. Câu hình đơn giản
("tam giác vuông AB = 3, AC = 4, tính BC") vẫn chỉ có chữ. Giáo viên luôn có thể bấm "Tạo hình" (REQUIRED).

**Thứ tự thử khi dựng một đề hình phẳng.**
1. Template cố định (tam giác vuông, tam giác thường...).
2. Ngữ pháp dựng hình `plane_construction_v1`. Ngữ pháp này hiểu thêm các cách viết hay gặp: "Từ điểm M ở ngoài (O; R) vẽ
   hai tiếp tuyến MA, MB", "Cho (O; 5 cm)", "tam giác nhọn ABC", "Kẻ đường cao AH xuống BC, trung tuyến AM và đường
   tròn ngoại tiếp", "Biết AB = 6 cm, AC = 8 cm" (bổ sung số liệu cho hình nền), hình thang cân có cạnh bên.
   Mỗi bước phải dùng hết tên điểm và số liệu của câu đó; nếu không, cả đề là UNSUPPORTED (không vẽ thiếu).
3. **AI chuẩn hoá đề** (`construction_rewriter.py`, bật bằng `STEM_VISUAL_LLM_REWRITE_ENABLED`). LLM chỉ diễn đạt lại
   phần mô tả hình theo ngữ pháp ở bước 2; LLM không vẽ và không thấy lời giải. Bản viết lại chỉ được dùng khi qua
   **guard**: không thêm tên điểm hay số liệu, không bỏ tên điểm hay số liệu của câu mô tả hình, và bộ giải chấp nhận
   toàn bộ. Bản viết lại nằm trong `construction_text` (không serialize, không đổi snapshot hash). Câu hỏi gốc không đổi.
   G9 vẫn đối chiếu số liệu với đề gốc.
4. Template sơ đồ chung (đường tròn trơn, hình vuông...) chỉ được dùng khi không bỏ sót bước dựng hay điểm có tên.
   Một vòng tròn trơn cho đề có A, B, C là hình thiếu, nên kết quả là UNSUPPORTED.

**Lỗi.**
| Tình huống | Kết quả AI | Backend / giáo viên |
|---|---|---|
| Không dựng được (ngoài phạm vi) | UNSUPPORTED (decided) | Xuất bản dạng chữ; câu mang dữ liệu trong hình thì chặn |
| Dữ kiện mâu thuẫn, render hoặc verify lỗi | FAILED ở G3–G10 | Như trên: câu không mang dữ liệu trong hình vẫn xuất bản dạng chữ, không báo issue |
| Snapshot không tin cậy (binding, deadline) | FAILED ở G0/G1 | Chặn xuất bản (toàn vẹn dữ liệu) |
| Lỗi nội bộ của bộ giải | UNSUPPORTED (không retry hay dead-letter) | Như dòng 1 |
| LLM lỗi, timeout, hoặc guard từ chối | Bỏ qua bước 3, chạy như cũ | Không ảnh hưởng |

**AI sửa câu hỏi.** `QuestionEditProposal.needsVisual` bật khi giáo viên yêu cầu hình ("thêm/vẽ/kèm hình minh họa")
hoặc khi câu sau khi sửa dựa vào hình. Cờ này do LLM đặt, và một luật tất định làm lưới dự phòng. Backend lưu cờ
vào kết quả sửa và trả trong DTO. Frontend hiện thông báo trong bản đề xuất. Sau khi giáo viên "Áp dụng" và câu đã
lưu, frontend tự tạo hình cho phiên bản mới. Nếu việc này sẽ thay một hình đang có, hoặc câu cần xác nhận lại,
frontend mở hộp thoại xác nhận như khi bấm "Tạo hình".

## Appendix A. Existing triangle contract
Preserved from former section 15.11. Legacy section references below identify the source contract; shared current rules in sections 2-18 remain applicable. This appendix does not extend triangle support to other capabilities.

### A.1 Contract triển khai thống nhất: semantic graph, typed bindings và proof obligations

Mục này chốt các lựa chọn còn mở để implementation không tiếp tục thêm `if`/regex theo từng counterexample. Các ví dụ lỗi chỉ là witnesses của invariant bị thiếu. Sửa một invariant phải bao phủ toàn bộ lớp mutation của nó. Thiết kế dùng một template module và một semantic graph resolver; chưa cần plugin framework, constraint solver hoặc LLM.

#### A. Contract nguồn và phạm vi thay đổi

```text
Final GeneratedQuestion (upstream không đổi)
  → Visual Snapshot Adapter + integrity/completeness
  → Shared Template Parser + provenance
  → G3 Validated Semantic Graph
  → G4 Closed Requirement
  → Visual Spec Generator
  → G5 Resolved Spec Graph + validation
  → SPEC_GENERATED (G6–G10 triển khai riêng)
```

Allowed edits: `schemas/stem_visual.py`, services/protocols/tests STEM Visual, visual-only transport mapping khi integration triển khai và docs. Import upstream DTO để map final output là hợp lệ. Không thêm geometry fields vào `GeneratedMcq/TrueFalse/Essay`, không đổi `TeacherRequest`, assignment result/events, rubric, generation/review/verification/retry/RAG/batching. Thêm visual JobType không cấp quyền sửa các paths đó. Bỏ optional `TeacherRequest` khỏi visual core khi migrate callers nội bộ; metadata visual nếu cần dùng DTO visual riêng.

Snapshot giữ toàn bộ question/reference cuối và hash; parser chỉ nhận stem như mathematical source cho template này. Reference/choices/statements không được dùng để bổ sung givens hoặc sửa extraction. Claims chỉ audit theo snapshot, không render verdict. Input không hợp lệ hoặc ngoài grammar trả outcome; upstream artifacts vẫn nguyên vẹn.

#### B. Các quyết định contract cho vertical slice

| Quyết định | Giá trị đã chọn | Giới hạn |
|---|---|---|
| Template | `right_triangle_two_legs_hypotenuse_v1`, version 1 | Một tam giác, 2 given legs, 1 unknown hypotenuse length |
| Semantic graph | 3 points, 3 distinct unordered segments, 1 triangle; 2 given lengths + 1 given right angle | Kiểm tra tập/quan hệ, không chỉ count hoặc ID tồn tại |
| Spec representation | 3 points + 3 segments + 1 marker; embedded labels | Standalone label, line, circle, extra primitive bị reject; schema tổng quát có thể giữ các types đó nhưng template không nhận |
| Scale | Illustrative | Spec và requirement phải cùng scale; exact ngoài scope |
| Problem revision | Bằng question version cho vertical slice | Binding còn có snapshot hash/template version; visual-only retry không thay revision |
| Necessity chưa trusted | `None` cho cả necessity và is_required | REQUIRED policy vẫn required/true; terminal DTO visual phải giữ null, không default optional |
| Bindings | Typed object/constraint references, cardinality theo role | Không suy semantics bằng render ID prefix hoặc tự fallback cho test fixtures |
| Numbers/units | Positive finite decimal; mm/cm/dm/m; base unit meters | Decimal normalization thống nhất; no unit fallback; không parse answer/reference |
| Immutability | Frozen nested models cho candidate và validated DTOs | Repair bằng construction/copy revision mới; serialized publication revalidation vẫn bắt buộc |
| Repairs | Integer 0–2 sau initial attempt | Reject bool/negative/noninteger/>2 tại config boundary; record actual attempts |

Những thay đổi breaking chỉ ở visual DTO cần migration/version và Backend agreement trước queue rollout. Không giữ ambiguous legacy semantics trong validators chỉ để tests cũ pass. Legacy strings nếu cần được chuyển tại một adapter visual riêng, sau đó validate typed contract; core validator không hiểu cả hai dạng bằng precedence/fallback ngầm.

#### C. Data model và ownership rõ ràng

Tên DTO có thể thay đổi, nhưng semantic fields sau phải có contract rõ:

| DTO | Fields / semantics bắt buộc |
|---|---|
| `SnapshotBinding` | Job + sequence hoặc persisted question ID; question version; snapshot hash; template ID/version |
| `ProblemBinding` | SnapshotBinding + problem version + canonical problem hash |
| `ObjectRef` | `kind` (`point`, `segment`, `triangle`) + object ID; lookup trong object namespace |
| `ConstraintRef` | `kind` (`length`, `rightAngle`) + constraint ID; lookup trong constraint namespace |
| `ValidatedSemanticGraph` | Binding, typed maps, segment endpoint keys, triangle membership, given quantities, right-angle relation, unknown target/quantity và verified provenance |
| `ResolvedSpecGraph` | Render-point owner map, render-segment owner map, marker owner map, label roles và resolved references; chỉ tạo sau reference resolution thành công |
| `StageFinding` | Stable rule ID + gate + element/object/constraint IDs khi có + message/evidence reference; human text không dùng làm identity của rule |
| `AttemptRecord` | Index, spec fingerprint/revision nếu có, findings, disposition, elapsed duration; generation failure cũng có record |

Semantic graph IDs không chứa tọa độ; render IDs không có nghĩa toán học. Một binding chỉ tới exactly one namespace/kind. `does_not_exist`, wrong-kind, duplicated refs hoặc extra refs là failures dù element còn có một ref hợp lệ. Không cho anonymous binding tuple trộn object ID và constraint ID mà không phân biệt role.

Nếu chọn lưu fingerprint bằng canonical JSON cho local comparison, field phải được đặt tên đúng (`spec_fingerprint`); nếu tên `spec_hash`, dùng SHA-256 canonical bytes. Quy tắc canonical JSON: JSON-mode payload, sorted object keys, UTF-8, finite values, collection ordering đã công bố; findings canonicalize theo rule/owner IDs. Không bắt buộc semantic-equivalent layouts có cùng bytes, nhưng cùng payload phải cùng fingerprint.

#### D. G3 proof obligations: validated graph phải chứng minh toàn bộ template

G3 dựng maps từ candidate, reject duplicate IDs trước khi lookup. Resolve mọi refs đúng type; refs đảo tên AB/BA được normalize tại adapter/canonical identity boundary, không đổi endpoints theo suy đoán. Sau đó kiểm tra **set equality**:

```text
P = set(triangle vertices) = set(candidate point owners) = set(evidence vertices)
E = {{u,v} | u,v ∈ P, u ≠ v}     # 3 unordered endpoint keys
set(candidate segment keys) = E, với multiplicity đúng 1
r ∈ P                           # given right vertex từ stem
L = {{r,v} | v ∈ P \ {r}}       # 2 leg keys
H = P \ {r}                     # hypotenuse endpoint key
set(right-angle arm keys) = L, mỗi arm có multiplicity 1
set(given-length target keys) = L, mỗi target có multiplicity 1
unknown.target_key = H; unknown.quantity = "length"
```

Exactly one right angle source GIVEN; exactly two positive finite GIVEN lengths có verified spans. Với mỗi leg, quantity normalized phải khớp fact trong stem; không missing/extra/derived quantity. Unknown không có given/derived value. Triangle ID/display name có thể khác order, nhưng membership phải khớp evidence. Claims ID/content đối chiếu snapshot, không tham gia E/L/H.

Counts là consequence của equations này, không phải thay thế equations. Candidate 7 objects vẫn có thể thiếu cạnh nếu có hai segments cùng key. Constraints unique ID vẫn có thể duplicate target. Mọi field semantic (domain, quantity, source, version/binding) đều có allowlist/invariant; không chỉ kiểm tra fields từng gây bug.

Evidence phải có role/owner và spans trong original stem; G3 đối chiếu semantic facts với verified tokens. Không dùng equality với parser output làm detector duy nhất. Independent fixtures và mutation tests kiểm chứng cả parser/resolver. G3 không cần giải bài hoặc kiểm tra reference answer.

#### E. G5 proof obligations: rendering graph là biểu diễn 1–1 của validated graph

G5 dùng **một resolver** trước label/layout validation. Cấm tiếp tục dùng nhánh "endpoint hợp lệ hoặc ID hợp lệ hoặc binding hợp lệ". Quy trình:

1. Resolve exactly one point ObjectRef cho mỗi PointElement. Point owners tạo bijection với P; point label đúng display name; render ID bất kỳ nhưng unique.
2. Với mỗi SegmentElement, resolve endpoint render IDs qua point-owner map ra semantic endpoint key `k`. Resolve exactly one segment ObjectRef ra owner `s`. Bắt buộc `k == endpoints(s)`; không chấp nhận k thuộc E nhưng khác owner s. Segment owners và endpoint keys đều tạo bijection với E.
3. Marker resolve exactly one rightAngle ConstraintRef. Vertex owner đúng r; two arm render IDs distinct và owner keys đúng L. Không có marker thêm; không chỉ chứng minh hai vectors vuông nhau.
4. Label role được suy từ validated owner, không từ text. Given segment cần exactly one matching length ConstraintRef và label khớp quantity; unknown segment không có length ConstraintRef, label bắt buộc allowed placeholder. Point/marker không được nhận constraint ref ngoài role của chúng.
5. Validate closed label grammar và geometry trên ResolvedSpecGraph. Requirement/spec/problem/template bindings phải khớp; không gọi renderer nếu một proof obligation fail.

Ví dụ lý do set/count không đủ: spec có đủ 3 segments, nhưng element bound BC nối A–B. A–B thuộc E nên endpoint tồn tại; tuy nhiên owner/key disagreement và missing BC phải fail. Cùng resolver phải chặn mọi biến thể renamed element, đảo endpoints, thêm valid ref kèm invalid ref và duplicate role; không viết special-case riêng cho `s_BC`.

Label policy cố định:

| Owner / role | References | Allowed text |
|---|---|---|
| Point | Exactly one point ObjectRef | Display name từ validated point |
| Given leg segment | Exactly one segment ObjectRef + đúng một length ConstraintRef | Quantity + supported unit; toàn string parse được và normalized value đúng constraint |
| Unknown hypotenuse segment | Exactly one segment ObjectRef; không length ref | `?`, `<display segment> = ?` hoặc tên đảo tương đương; nonempty |
| Right-angle marker | Exactly one rightAngle ConstraintRef | Không text label |

Unknown labels là allowlist; không cần Unicode digit blacklist để quyết định correctness. Digit detection chỉ hỗ trợ finding message. Forbidden answer không được chuyển sang point label hoặc free-note role vì các roles đó đã đóng. G7 chịu font metrics/overlap/clipping; G5 chịu graph relations, anchors/bounds và numerical geometry.

#### F. Orchestration/trust và failures

G1 xác minh identity/hash trước khi tin content để quyết định need. Nếu hash đúng nhưng completeness/upstream status fail, có thể xác định figure dependency; nếu hash sai thì AUTO/OFF necessity null. Sau G1 accepted: OFF và explicit dependency, nonvisual AUTO, unsupported, invalid/ambiguous và supported phải đi qua decision table duy nhất:

| Condition | Outcome | Downstream |
|---|---|---|
| G1 integrity/eligibility fail | BLOCKED_BY_QUESTION, G1 finding, necessity theo trust rule | Không extraction |
| OFF + dependency | DISABLED, required | Không extraction |
| OFF + không dependency | NOT_REQUIRED, optional | Không extraction |
| AUTO + không dependency (kể cả bài hình học tự đủ) | NOT_REQUIRED, optional | Không template extraction |
| REQUIRED + không dependency, giáo viên yêu cầu hình | PENDING nếu template hỗ trợ; necessity required | Chạy pipeline và review |
| Visual requested/dependent + ngoài supported scope | UNSUPPORTED, necessity đã xác định | Không spec generation |
| Selected template invalid/ambiguous | FAILED với gate/rule sở hữu parsing (G3), necessity đã xác định | Không spec generation |
| Template supported và G3 pass | G4 → G5 | Không renderer trước G5 pass |

Dependency được nhận diện từ quan hệ ngôn ngữ với hình/sơ đồ/biểu đồ được cung cấp (ví dụ quan sát, căn cứ, dữ kiện trong hình hoặc hình được chỉ vị trí/số), không dựa riêng vào một cụm “dựa vào hình” hay chỉ vì đề nhắc đến đối tượng hình học. Trường hợp diễn đạt ngầm không đủ căn cứ để xác định vẫn cần review hoặc tín hiệu dependency có cấu trúc từ nguồn tạo đề; bộ quy tắc văn bản không chứng minh được mọi cách diễn đạt tương đương.

Assessor có thể detect invalid sớm nhưng orchestrator phải trả terminal outcome, không bỏ qua FAILED rồi parse lại chỉ để phát finding. Expected schema/reference/unit/identity errors chuyển tại stage boundary; unexpected programming exceptions giữ worker error boundary. Rule IDs có thể map sang detail codes hiện hữu, không cần rename chỉ để khớp ví dụ docs.

Repair chỉ nhận frozen data/requirement. Config validate trước execution; each attempt có record, generation-failed included. Initial attempt index 1; repairs = attempts thực tế trừ 1; no-progress khi fingerprint + canonical findings không đổi. `SPEC_REPAIR_STAGNATED` và `SPEC_REPAIR_NO_PROGRESS` cùng semantics, chọn một tên public và mapping compatibility trước release; không coi tên khác là correctness failure. Không sửa upstream dù repair exhausted.

#### G. Cách triển khai và nghiệm thu để dừng vòng vá lỗi

1. **Chốt visual DTO contract và fixture graph:** typed refs, owner cardinalities, revision/necessity rules, embedded-label representation. Viết acceptance expectations từ P/E/L/H, không từ output code.
2. **Implement semantic resolver một lần:** G3 canonical graph; G5 render graph resolution. Generator dùng cùng identity helpers, validator dùng independent proof assertions. Loại bỏ prefix/substring/fallback-for-tests paths sau migration.
3. **Replace validators theo proof obligations:** inventory → refs → bijection → facts/roles → geometry; mỗi phase có stable rule IDs và failure outcome. Không thêm predicate chỉ cho một string counterexample.
4. **Complete orchestration:** trust decision table, config validation, immutable revision handling, audit; không thêm upstream dependency.
5. **Run acceptance matrix và mutation families:** report coverage theo obligations, targeted tests, full regression, lint; update status chỉ sau tất cả required obligations có evidence.

Mutation families bắt buộc bổ sung vào SV01–SV24:

| Family | Coverage cần chứng minh |
|---|---|
| Reference integrity | Missing/extra/duplicate/wrong-kind/nonexistent refs trên từng allowed primitive; invalid ref không bị che bởi một valid ref |
| Graph bijection | Replace BC bằng AB giữ count; duplicate semantic point/segment owners với unique render IDs; endpoint/binding disagreement; rename IDs và reverse endpoints hợp lệ |
| Template semantics | Unknown quantity ngoài length; non-given right angle; repeated arms; given missing/extra targets; schema/domain/template/identity mismatch |
| Labels | Mỗi role nhận text của mọi role khác; point chứa answer; unknown blank/expression/Unicode/words; given sign/unit/extra token; legal placeholders pass |
| Trust/outcomes | AUTO/OFF hash failure null necessity; REQUIRED vẫn true; valid hash nhưng ineligible; nonvisual decision không gọi downstream |
| Budgets/audit | Config 0/1/2 pass, -1/3/bool/noninteger reject; changed spec + same findings được tiếp tục; actual counts và generation failure history đúng |

Review phải đánh giá toàn bộ obligations trong một pass; một lỗi mới được map về family/rule, không tự tạo scope mới. Hai tiêu chí dừng: mọi required obligation có positive và negative coverage, và không còn confirmed bypass thuộc template contract. Không thể chứng minh mọi natural-language input đúng; unsupported grammar phải fail closed và được công bố. Acceptance không bao gồm renderer, production providers hoặc publish gate chưa triển khai; các giai đoạn đó có checklist riêng.

Snapshot/upstream schemas và semantics được bảo toàn là acceptance invariant xuyên suốt. Nếu cần sửa generator/reviewer của Question Generation, mở task riêng được user yêu cầu; không dùng đó làm đường tắt để visual validator pass.

---

## Appendix B. Existing test obligation index
Preserved acceptance scenarios, not executed-test evidence. Their historical IDs remain stable. Apply current contracts where historical wording differs, especially reference boundary, renderer selection and Backend version ownership.

### B.1 Contracts và need assessment

| ID | Input / tình huống | Expected |
|---|---|---|
| C01 | Request cũ không có visual policy | Text contract tương thích theo version; feature không tự bật |
| C02 | CamelCase input/output | Serialize đúng APIModel; schema version tồn tại |
| C03 | Unknown spec field/type hoặc executable payload | Reject trước render |
| C04 | Required visual ngoài scope | `UNSUPPORTED`, lý do rõ; không output giả |
| C05 | Câu không phụ thuộc hình | `NOT_REQUIRED`, không gọi visual generator/renderer |
| C06 | Policy off nhưng câu viết “theo hình bên” | Flag missing/disabled visual; không `NOT_REQUIRED` |
| C07 | Optional versus required visual | Remove/publish policy khác nhau đúng contract |

### B.2 Problem Data, requirement và spec

| ID | Input / tình huống | Expected |
|---|---|---|
| P01 | Tam giác vuông 3–4, unknown BC | Data pass; labels chỉ 3 cm, 4 cm, tên điểm và optional `?` |
| P02 | Missing endpoint/target | G3 hoặc G5 fail; renderer không chạy |
| P03 | Duplicate ID | Reject, không ghi đè object |
| P04 | Length ≤ 0, NaN/Infinity | Reject |
| P05 | Collinear triangle, zero-length segment | Degenerate geometry fail |
| P06 | Constraints mâu thuẫn | `PROBLEM_INVALID`; không sửa facts trong layout repair |
| P07 | Unit khác nhau nhưng tương đương | Normalize đúng; 3 cm và 0.03 m không báo lệch |
| P08 | Unit khác nhau không tương đương | Consistency fail |
| P09 | Unknown được nhập thành given/label derived | Leakage/data gate fail |
| P10 | Thiếu right-angle marker hoặc cạnh bắt buộc | Required-element gate fail |
| P11 | Spec thêm độ dài/góc đề không cho | Semantic gate fail |
| P12 | Illustrative layout khác tỷ lệ given | Được phép nếu đúng requirement và không mâu thuẫn quan hệ |
| P13 | Exact mode sai transform hoặc tỷ lệ | Fail |
| P14 | Draft AB=3, reviewer đổi final stem AB=6 | Adapter chỉ đọc final snapshot AB=6; stale data/hash bị chặn |
| P15 | Reference chứa nhiều bước/givens trước đáp án | Mapping/hash giữ nguyên; visual không reject chỉ vì số đầu tiên khác đáp án. Reference correctness do upstream/teacher review |

### B.3 Renderer, output và leakage

| ID | Input / tình huống | Expected |
|---|---|---|
| R01 | Cùng spec + pinned renderer/environment | Semantic output/hash ổn định theo quy tắc determinism đã chốt |
| R02 | Spec invalid | Renderer chưa được gọi, không artifact output |
| R03 | Vietnamese, long/formula labels | Font đúng, không mất ký tự/clip; vượt giới hạn thì reject rõ |
| R04 | Overlapping labels, marker bị che | Layout fail hoặc deterministic repair rồi reverify |
| R05 | Horizontal/vertical lines, viewport boundary | Clip đúng và giữ mathematical type |
| R06 | Large/small values, negative layout coordinates | Bounds/precision đúng; không overflow |
| R07 | Render timeout hoặc vượt memory/output size | Typed failure; job dừng trong budget |
| R08 | Output MIME/bytes mismatch hoặc empty output | G6 fail |
| R09 | Spec đủ nhưng renderer bỏ label/marker | G7 phát hiện thiếu rendered element |
| R10 | `BC = 5 cm` trong visible label | G9 fail |
| R11 | Đáp án trong metadata/alt text/SVG attribute | G9 fail |
| R12 | Label `BC = ?` | Pass nếu đúng requirement |
| R13 | Script, external resource, unsafe markup | Reject/sanitize theo security contract; không network request |
| R14 | Render retry transient thành công | Dùng cùng spec; downstream verification chạy lại |

Golden fixtures cần kiểm tra cả geometry/label bindings và render preview. Pixel snapshots có tolerance/documented renderer environment; không thay semantic assertions bằng pixel similarity.

### B.4 Pipeline, transport, storage và review

| ID | Input / tình huống | Expected |
|---|---|---|
| W01 | Mixed assignment: text + visual-supported + unsupported | Thứ tự/count/score giữ nguyên; từng câu có outcome đúng |
| W02 | Text verification fail | Không render, visual blocked; question giữ để review |
| W03 | Một visual fail | Câu hỏi khác không mất; assignment result ghi failure rõ |
| W04 | Spec repair vượt max attempts | Terminal failed; không vòng lặp vô hạn |
| W05 | Regenerate visual | Question/reference/data hash không đổi |
| W06 | Duplicate job/redelivery | Không tạo hai versions hoặc events nghiệp vụ trùng |
| W07 | Upload output thành công nhưng manifest fail | Không completed ready; retry idempotent |
| W08 | Completed cũ đến sau sửa question | Backend không gắn vào current snapshot |
| W09 | Hai regenerate chạy đồng thời | Versions unique; active selection do Backend quyết định |
| W10 | Candidate mới failed, bản cũ approved | Bản cũ còn hiệu lực nếu snapshot không đổi |
| W11 | Publish trước approve visual | Bị chặn |
| W12 | Approve visual version A nhưng latest là B | Publish pin A nếu A còn hợp lệ; không tự chọn B |
| W13 | Teacher đổi facts sau approve | Approval stale; publish bị chặn đến reverify/review |
| W14 | Remove optional visual | Publish được nếu question/reference đã duyệt và không còn phụ thuộc hình |
| W15 | Remove required visual | Publish bị chặn cho đến khi bổ sung hình hoặc sửa đề/reverify |
| W16 | Unauthorized review/download | Backend/access layer từ chối |
| W17 | Feature flag off | Flow text không gọi visual providers; dependent question không silent pass |
| W18 | Cache hit khác renderer version/locale | Không reuse cache sai key |
| W19 | Retry kết hợp broker redelivery | Global budget có hiệu lực; không bùng số lần gọi |
| W20 | Cancel/stale job khi đang render | Không attach output vào current question; artifact/history xử lý đúng policy |
| W21 | Essay snapshot nested mutation / extra fields | Method/checkpoint DTO không bị sửa; nested unknown fields bị reject, upstream models không đổi |
| W22 | Inline snapshot và artifact ref cùng có hoặc cùng thiếu | Request reject trước provider calls; từng mode riêng hợp lệ |
| W23 | Final report bị sửa sau validation | Frozen report từ chối mutation hoặc publication boundary phát hiện; không completed với gate fail |
| W24 | Decision not-required/disabled/unsupported/blocked/stale | Có terminal decision event, Backend kết thúc pending; publish policy vẫn áp dụng |
| W25 | Artifact checksum đúng nhưng canonical snapshot hash sai | Loader/adapter phát hiện mismatch; không render |
| W26 | Candidate repair sau khi đã validate | Revision/hash mới, downstream gates chạy lại; final manifest chỉ chứa một report/gate |
| W27 | Review-ready thiếu audit persistence / output checksum lệch | G10 hoặc publication boundary chặn completed |

### B.5 Kiểm thử mở rộng tương lai

Circle/polygon/vector phải có tests riêng trước V1B. Negative semantic coordinates, invalid function, discontinuity, axis scaling và sampling accuracy là release gates của V1C; không tính chúng là V1A đã support.

---

## Appendix C. Historical error log
Historical baselines only. Existing statuses and section references are preserved for traceability; current acceptance must use section 16 and a new revision-bound report.

### C.1 Error log: nguyên nhân, dependencies và kiểm chứng sau sửa

Mọi lỗi xác nhận trong review/implementation phải ghi ở mục này trước khi đóng acceptance. Log là lịch sử điều tra, không thay thế checklist hoặc runtime observability. Không xóa entry sau sửa; sửa trạng thái và thêm evidence. Một root cause có thể có nhiều witnesses và nhiều affected contracts.

**Quy tắc ghi nhận:**

- Mỗi entry có ID `SVERR-*` ổn định, ngày/revision hoặc content fingerprint, symptom, minimal reproduction và actual/expected outcome. Nếu chưa có commit, ghi working-tree baseline; không gán evidence cũ cho code mới.
- Phân biệt **observed failure**, **root cause confirmed/inferred** và **potential downstream impact**. Không gọi một hệ quả giả định là lỗi runtime đã xảy ra.
- Gắn contract Cxx, rule/SV test IDs, stage owner, dependency và downstream gates cần rerun. Finding ngoài Question Generation boundary được theo dõi riêng, không tự sửa upstream.
- Khi sửa, ghi phạm vi thay đổi, related entries, test node IDs và kết quả; review toàn affected mutation family. Fixed chỉ khi reproduction cũ bị chặn và positive behavior còn đúng. Closed chỉ khi downstream scope đã kiểm chứng hoặc ghi rõ chưa triển khai.
- Nếu lỗi quay lại, giữ ID và thêm occurrence mới với revision; không xóa closed evidence cũ. Nếu witness mới cùng root cause, nối entry cũ; nếu nguyên nhân khác, tạo ID mới và related link.
- Không lưu full reference, secrets hoặc private payload trong log. Dùng fixture tối thiểu/artifact reference khi cần.

**Trạng thái:** Open (confirmed gap), Investigating (chưa xác định nguyên nhân), Fixed-awaiting-verification, Closed (có evidence), Historical-fixed (review trước đã chặn witness, chưa có acceptance report đầy đủ). Checklist đạt chỉ khi không còn Open/Investigating/Fix-awaiting-verification thuộc contract đó.

| ID / baseline | Symptom và actual → expected | Root cause / affected contract | Downstream impact và dependency | Trạng thái / verification |
|---|---|---|---|---|
| SVERR-001 / review 09/10/2026, 74 STEM tests | Segment BC có thêm bindings A/ABC vẫn pass → reject wrong-role refs | Confirmed: union allowlist chỉ kiểm tra existence, chưa kind/cardinality/owner; C07 | Potential: resolver chọn ref đầu sai loại, owner mapping/audit không đáng tin; phụ thuộc typed role rules, rerun C07/C08/C09 | Open theo baseline; cần negative từng primitive và refs dư/sai-kind, positive đúng role |
| SVERR-002 / cùng baseline | AUTO hash fail trả null necessity nhưng terminal decided DTO reject null → serialize được unknown | Confirmed: pipeline và event DTO contract lệch nullability; C12 | Potential: không phát terminal event, job vẫn pending hoặc bị default optional; phụ thuộc visual DTO migration, rerun C12/C13/C15 | Open; cần outcome → serialized event round-trip cho AUTO/OFF/REQUIRED |
| SVERR-003 / cùng baseline | OFF hash fail có necessity=None nhưng is_required=False → cả hai null | Confirmed: policy OFF bị dùng làm need decision trước trust; C12 | Potential: caller coi missing required visual là optional; liên quan SVERR-002, Backend publish gating chưa được kiểm chứng | Open; cần integrity failure và trusted explicit dependency fixtures |
| SVERR-004 / cùng baseline | Unknown label None pass → nonempty placeholder theo template đã chốt | Confirmed: placeholder check chỉ chạy khi có label; C09 | Potential: representation thiếu required unknown annotation; không khẳng định thiếu label làm đáp án sai; phụ thuộc requirement/label policy, rerun C06/C09 | Open; nếu đổi policy phải cập nhật template/fixtures trước acceptance |
| SVERR-005 / review trước, 69 STEM tests | BC bound nhưng endpoints A–B pass → G5 reject | Confirmed ở baseline cũ: endpoint membership thay owner equality, thiếu bijection; C08 | Potential: hình thiếu hypotenuse dù đủ counts; kéo theo label/marker inconsistency, rerun C07/C08/C09/C10 | Historical-fixed: review 74 tests đã reject witness; cần mutation-family evidence để Closed |
| SVERR-006 / review trước, 69 STEM tests | Unknown quantity area pass → G3 reject | Confirmed ở baseline cũ: chỉ kiểm tra target existence, chưa quantity scope; C04 | Potential: G4/spec thể hiện sai loại unknown; rerun C04/C06/C09 | Historical-fixed: code 74 tests đã có length check; cần full family evidence |
| SVERR-007 / review trước, 69 STEM tests | max_spec_repairs -1/3/True accepted → config boundary reject | Confirmed ở baseline cũ: thiếu validation constructor; C14 | Potential: bỏ initial attempt hoặc chạy vượt budget; rerun config boundaries/audit counts | Historical-fixed: constructor đã validate 0–2/exclude bool; cần acceptance evidence |
| SVERR-008 / review trước, 64 STEM tests | Point answer, Unicode/word unknown labels pass → label-role reject | Confirmed ở baseline cũ: blacklist digits thay closed roles; C09 | Potential: output lộ đáp án, G9 burden; không có renderer/runtime leakage evidence; rerun all cross-role labels | Historical-fixed: review 67 tests đã reject witnesses; blank-label gap nối SVERR-004 |

**Template entry mới / occurrence bổ sung:**

```text
ID / occurrence / date / revision:
Owner stage / Cxx / rule IDs / related SVERR IDs:
Observed symptom + minimal fixture/test node:
Expected vs actual:
Root cause: confirmed hoặc inferred, kèm evidence:
Trigger/preconditions:
Dependencies và potential downstream impact (đánh dấu chưa observed):
Fix scope (visual-only) / downstream gates phải rerun:
Verification: positive + negative family, runtime/test results, revision:
Status / remaining gaps / next investigation:
```

Trước mỗi remediation pass, cập nhật log và checklist cùng baseline. Sau pass, đối chiếu các dependencies: fix schema nhưng chưa fix serializer/caller không được coi là đóng lỗi xuyên process; fix G3 phải revalidate G4/G5 và downstream đã triển khai. G6–G12 chưa triển khai được ghi rõ là pending integration evidence, không giả lập pass và không bắt buộc sửa upstream để đóng local G1–G5.

#### Occurrence O02 — tái kiểm chứng working tree ngày 09/10/2026

Baseline: scoped Ruff pass; schemas + services STEM **74 passed in 0.28s**; full regression **842 passed, 5 skipped, 5 deselected, 1 warning in 55.35s**. Broker/provider tests deselected. Fingerprint SHA-256 của lần lượt path UTF-8 + NUL + raw bytes + NUL cho `spec_validator.py`, `pipeline.py`, `schemas/stem_visual.py` (paths đầy đủ theo repo): `c40123c37a0f103262efbf2c642e687bc8354e10f0b5f90b136ac4421b0b3911`. Chưa có commit cho các STEM files; fingerprint dùng để phân biệt evidence runtime với edits sau review.

| Related ID / contract | Reproduction và kết quả O02 | Root cause và ảnh hưởng | Trạng thái |
|---|---|---|---|
| SVERR-001 / C07 | Baseline spec hợp lệ; thay bindings s_BC thành `(BC,A,ABC)`; G5 vẫn is_valid=True | Union allowlist xác nhận existence nhưng không type/cardinality; possible owner selection ambiguity ở downstream, chưa observed trên renderer | Open, cùng nguyên nhân cũ |
| SVERR-002 / C12 | Construct cả VisualGenerationDecided và VisualGenerationFailed với necessity=None; cả hai ném ValidationError | Terminal DTO không nullable trong khi pipeline phát null; potential terminal publication failure/pending job, chưa chạy broker | Open |
| SVERR-003 / C12 | Hash mismatch: AUTO null/null, REQUIRED required/true, OFF null/false | OFF vẫn bị coi là is_required=False trước trust; caller/publish impact là potential, không upstream mutation | Open |
| SVERR-004 / C09 | Baseline spec hợp lệ; thay s_BC.label=None; G5 vẫn is_valid=True | Placeholder validation nằm trong if label; không enforce nonempty role §15.11.E | Open |
| SVERR-005 / C08 | s_BC endpoints chuyển B–C thành A–B giữ binding BC; G5 is_valid=False | Regression witness cũ đã bị chặn; chưa thay thế full reference-kind/bijection family review | Historical-fixed, không reopen |
| SVERR-007 / C14 | Repairs 0/1/2 accepted; -1/3/True rejected ValueError | Config boundary đúng witness; audit/recovery family vẫn cần evidence riêng | Historical-fixed, không reopen |

Checklist C01–C15 giữ nguyên trạng thái chưa xác minh/còn thiếu khi chưa có evidence đầy đủ; O02 không tự nâng cả R1–R6 thành Completed. Các dòng C07/C09/C12 vẫn Còn thiếu theo bảng trên. Boundary C01: git tracked diff chỉ thêm visual JobType; không thấy thay đổi tracked trong Question Generation, nhưng không tuyên bố full boundary tests đạt chỉ từ git diff.

Fix tiếp theo là một đợt visual contract remediation: typed role resolver/cardinality (C07), enforce nonempty label grammar (C09), thống nhất trust state và nullable terminal DTO/round-trip (C12). Rerun C08/C13/C15 do dependency; không sửa upstream question schema/reference/generator. Các probes O02 là exploratory runtime checks, chưa được tính thêm vào unit test count.
