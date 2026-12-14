# Câu hỏi có hình chứa dữ kiện trong đề AI

Tài liệu mô tả cách hệ thống tạo đề bằng AI quyết định câu nào có hình, sinh câu hỏi lấy hình làm nguồn dữ kiện, vẽ hình từ dữ kiện ẩn và kiểm tra kết quả.

## 1. Bài toán

Trước đây luồng vẽ hình (STEM visual v2) chỉ minh hoạ lại dữ kiện đã có trong đề. Ví dụ đề ghi "Cho hàm số y = x^3 - 3x + 1. Tìm cực trị", hình vẽ đồ thị chỉ là phần trang trí. Học sinh không cần nhìn hình vẫn làm được.

Đề thi THPT thật thường làm ngược lại: hình là nguồn dữ kiện. Đề ghi "Cho hàm số y = f(x) có đồ thị như hình bên. Hàm số có bao nhiêu điểm cực trị?". Học sinh phải đọc hình mới làm được.

Chức năng này đưa kiểu câu đó vào đề AI:

- Hệ thống tự quyết định câu nào có hình. Giáo viên không phải chọn.
- Mỗi đề có từ 10% đến 30% số câu có hình. Đề 10 câu có 1 đến 3 câu có hình.
- Với các câu này, dữ kiện nằm trong hình. Đề bài chỉ nhắc tới hình, không chép lại số liệu.

## 2. Khái niệm

| Tên | Ý nghĩa |
|---|---|
| `visual_role` | `none`: câu thường. `data`: hình chứa dữ kiện cần để giải. |
| `visual_family` | Nhóm mẫu vẽ dùng cho câu, ví dụ `function_graph`, `solid_geometry`. |
| `figure_source` | Dữ kiện ẩn của hình, viết bằng chữ, đủ để vẽ. Ví dụ "Cho parabol (P): y = x^2 - 4x + 3." Học sinh không thấy đoạn này, chỉ thấy hình vẽ từ nó. |
| `stem` | Đề bài học sinh thấy. Đề phải nhắc tới hình và không chứa số liệu của `figure_source`. |

Trên wire (JSON camelCase), hai trường mới là `visualRole` và `figureSource`.

## 3. Luồng tổng quát

```mermaid
flowchart TD
  matrix[Giáo viên tạo ma trận đề] --> blueprint[Blueprint: danh sách slot câu hỏi]
  blueprint --> affinity[Chấm mức cần hình theo yêu cầu cần đạt]
  affinity --> quota[Chọn 10-30% slot, gắn visual_role=data]
  quota --> figure[AI viết figure_source]
  figure --> parse{Mẫu vẽ đọc được?}
  parse -->|không| retry{Còn lượt thử?}
  parse -->|có| stem[AI viết stem nhắc tới hình]
  stem --> verify[Kiểm tra đáp án trên stem + dữ kiện ẩn]
  verify --> check{Passed, có nhắc hình, không lộ dữ kiện ở đề/phương án/lời giải?}
  check -->|không| retry
  retry -->|có| figure
  retry -->|không| text[Sinh câu thường, visual_role=none]
  check -->|có| save[Backend lưu snapshot có figureSource]
  text --> save
  save --> reserve[Đặt lịch vẽ hình, policy required cho câu data]
  reserve --> draw[AI vẽ hình từ figure_source]
  draw --> review[Giáo viên duyệt hình]
  review --> publish[Giao bài]
```

## 4. Quyết định câu nào có hình

Code: `AI_Services/app/services/assignment_generation/visual_affinity.py`, gọi từ `blueprint.build_blueprint`.

### 4.1. Đầu vào

Mỗi slot của blueprint có `topic`. Backend (`AssignmentMatrixPlanner.Build`) đặt `topic` bằng yêu cầu cần đạt mà giáo viên tích trong ma trận. Nếu không có yêu cầu cần đạt thì dùng tên mục kiến thức. Với KNTT, `topic` là các yêu cầu cần đạt đã tích. Với CTST và Cánh Diều, mỗi bài chỉ có một mục kiến thức trùng tên bài.

Chức năng chỉ chạy cho môn Toán: tên môn sau khi bỏ dấu phải chứa `toan` hoặc `math`. Không gắn hình cho lớp dưới 6.

### 4.2. Chấm mức cần hình cho từng slot

Mỗi `topic` được bỏ dấu rồi so với các luật (nên "tọa độ" và "toạ độ" cùng khớp).

**Mức bắt buộc (`required`)**: kiến thức gắn với việc đọc hình.

| Từ khoá | Nhóm mẫu vẽ |
|---|---|
| bảng biến thiên | `variation_table` |
| bảng xét dấu | `sign_table` |
| đồ thị | `function_graph` |

**Mức tuỳ chọn (`optional`)**: có hình thì tốt, không có vẫn làm được.

| Từ khoá | Nhóm mẫu vẽ |
|---|---|
| hình chóp, lăng trụ, tứ diện, hình hộp, hình lập phương | `solid_geometry` |
| miền nghiệm, bất phương trình bậc nhất hai ẩn | `linear_region` |
| Oxy, mặt phẳng tọa độ, tọa độ điểm/vectơ | `coordinate_plane` |
| trục số | `number_line` |
| nửa khoảng, tập hợp số, các khoảng | `number_line` |
| sơ đồ Venn | `venn_diagram` |
| parabol, hàm số bậc hai | `function_graph` |
| giải tam giác, hệ thức lượng, định lí sin/côsin | `general_triangle` |

Luật **bắt buộc** cho hình học phẳng lớp 8–10 (xét sau các luật trên, nhóm `plane_geometry`): tiếp tuyến, góc nội tiếp, tứ giác nội tiếp, đường tròn (trừ đường tròn lượng giác, phương trình đường tròn), hệ thức lượng/tỉ số lượng giác trong tam giác vuông, đồng dạng, Thales, Pythagore, đường trung bình, hình bình hành/chữ nhật/thoi/vuông/thang, trực tâm, đường cao. Bài Oxy/Oxyz, tọa độ và hình không gian bị loại khỏi nhóm này.

Nếu `topic` khớp một luật tuỳ chọn và có cụm kiểu "dựa vào / quan sát / nhìn vào / đọc / chỉ ra … hình / đồ thị / bảng", slot được nâng lên mức bắt buộc.

**Không cần hình (`none`)**: các trường hợp còn lại, ví dụ "quy tắc", "công thức", "giải phương trình", và bài Oxyz (chưa có mẫu vẽ không gian — không dùng Oxy 2D).

### 4.3. Hạn mức theo số câu

Với đề có N câu:

- Tối thiểu = ceil(10% × N)
- Tối đa = max(1, floor(30% × N))

| Số câu | Tối thiểu | Tối đa |
|---|---|---|
| 3 | 1 | 1 |
| 10 | 1 | 3 |
| 20 | 2 | 6 |
| 50 | 5 | 15 |

### 4.4. Chọn slot

1. Lấy các slot mức bắt buộc, tối đa bằng mức tối đa.
2. Nếu chưa đủ mức tối thiểu, lấy thêm slot mức tuỳ chọn cho đủ.
3. Trong mỗi nhóm, chọn lần lượt theo vòng giữa các topic, để hình không dồn vào một bài.
4. Slot được chọn có `visual_role = data`, `visual_family` tương ứng và `requires_visual = true`.

Hệ quả:

- Đề có bài về đồ thị hoặc bảng biến thiên: hình được dùng tới mức tối đa, đề 10 câu được 3 câu có hình.
- Đề chỉ có bài mức tuỳ chọn: chỉ đạt mức tối thiểu, đề 10 câu được 1 câu có hình.
- Đề không có bài nào khớp: không có hình.

### 4.5. Ví dụ theo lớp

- Lớp 12, Chương 1 "Ứng dụng đạo hàm" (cả ba bộ sách): các yêu cầu "Hiểu được đồ thị và bảng biến thiên…", "Dựa vào đồ thị chỉ ra…", các bài tiệm cận và khảo sát hàm số đều ở mức bắt buộc.
- Lớp 11: hàm số lượng giác và đồ thị, hàm số mũ và lôgarit (đồ thị), tiếp tuyến của đồ thị ở mức bắt buộc. Hình học không gian ở mức tuỳ chọn.
- Lớp 10:
  - Mức bắt buộc: hàm số và đồ thị, hàm số bậc hai (khi yêu cầu cần đạt có chữ "đồ thị").
  - Mức tuỳ chọn: bất phương trình bậc nhất hai ẩn, hệ thức lượng trong tam giác.
- Lớp 6–9: các bài "đồ thị hàm số" (lớp 8, 9) ở mức bắt buộc. Giải tam giác, hình hộp, lăng trụ, hình chóp ở mức tuỳ chọn.
- Lớp 1–5: không có câu hình chứa dữ kiện.

## 5. Nhóm mẫu vẽ (`FIGURE_FAMILIES`)

Mỗi nhóm gồm các domain `ProblemData` mà nhóm chấp nhận, và các câu ví dụ mà extractor đã đọc được. `pick_example(topic)` chọn câu khuôn: lượng giác → `y = 2sin(x) + 1`; mũ/lôgarit → `y = log(x, 2)`; tiệm cận/phân thức → `y = (2x + 1)/(x - 1)`; bậc ba → `y = x^3 - 3x + 1`; mặc định parabol.

| Nhóm | Domain chấp nhận | Câu ví dụ |
|---|---|---|
| `variation_table` | `math.variation_table` | Cho hàm số y = x^2 - 2x + 1 có bảng biến thiên. |
| `sign_table` | `math.sign_table`, `math.rational_sign` | Cho tam thức f(x) = x^2 - 5x + 6 có bảng xét dấu. |
| `function_graph` | `math.function_graph`, `math.extended_graph`, `math.piecewise_graph` | Parabol, bậc ba, phân thức, `2sin(x)+1`, `log(x, 2)`. |
| `solid_geometry` | `math.solid_geometry`, `math.spatial_relations`, `math.tetrahedron_section`, `math.arbitrary_section` | Cho hình chóp S.ABCD có đáy ABCD là hình vuông cạnh AB = 4 cm, SA vuông góc với đáy và SA = 3 cm. |
| `coordinate_plane` | `math.coordinate_plane`, `math.vector_coordinate`, `math.line_circle`, `math.conic`, `math.transformed_conic` | Trong mặt phẳng Oxy, cho các điểm A(1; 2), B(4; 6), C(5; 1). |
| `linear_region` | `math.linear_region`, `math.linear_system` | Cho miền nghiệm của bất phương trình x + 2y ≤ 4. |
| `number_line` | `math.number_line` | Biểu diễn tập hợp [-2; 3) trên trục số. |
| `venn_diagram` | `math.venn` | Sơ đồ Venn gồm 2 tập hợp A, B; tô vùng A∩B. |
| `venn_cardinality` | `math.venn_cardinality` | Sơ đồ Venn hai tập hợp: `|U|=42, |A|=23, |B|=19, |A∩B|=8`. |

Mẫu `number_line_v1` hiện nhận tối đa bốn khoảng/đoạn hữu hạn hoặc vô hạn, vẽ chấm đặc/rỗng theo dấu ngoặc và mũi tên cho đầu vô hạn. Với hai tập `A`, `B`, mẫu có thể vẽ thêm kết quả `A∩B`, `A∪B`, `A-B`, `B-A` hoặc phần bù `A^c`/`B^c`. Mẫu `venn_diagram_v1` nhận 2–3 tập `A`, `B`, `C` và tô vùng được chỉ định bằng giao, hợp, hiệu hoặc phần bù. Cả hai mẫu đòi hỏi dữ kiện dạng tường minh; biểu thức tùy ý ngoài phạm vi này sẽ không được nhận.

Mẫu `venn_cardinality_v1` nhận **hai tập** với đủ bốn số liệu `|U|`, `|A|`, `|B|`, `|A∩B|` nhất quán, hoặc cách diễn đạt số học sinh tương ứng. Hình chỉ ghi các số liệu đã cho ở hàng chú giải; không điền số từng vùng hay tô sẵn đáp án. Chưa hỗ trợ ba tập có lực lượng, dữ kiện thiếu/mâu thuẫn hoặc biểu thức lực lượng tổng quát.
| `general_triangle` | `math.geometry2d` | Cho tam giác ABC có AB = 5 cm, AC = 7 cm và góc A = 60 độ. |
| `plane_geometry` | `math.plane_construction`, `math.geometry2d` | Cho đường tròn (O; 5 cm) và điểm A nằm ngoài đường tròn sao cho OA = 13 cm. Kẻ các tiếp tuyến AB, AC với (O) (B, C là các tiếp điểm). Gọi H là giao điểm của OA và BC. |

### 5.1. Mẫu dựng hình phẳng (`plane_construction_v1`)

Mẫu này đọc đề hình lớp 9 theo câu chữ sách giáo khoa và dựng hình từng bước như GeoGebra (`templates/plane_construction.py`). Các câu được hỗ trợ gồm: tam giác (cạnh/góc, vuông, cân, đều, nội tiếp (O; R)); tứ giác đặc biệt (cả nội tiếp); đường tròn, nửa đường tròn, đường kính, dây; điểm nằm ngoài, điểm trên cung, trên đoạn, trên tia/tia đối; trung điểm; đường cao/trung tuyến/phân giác; hình chiếu; tiếp tuyến từ điểm ngoài và tại tiếp điểm; cát tuyến; đường qua một điểm song song/vuông góc; trực tâm, trọng tâm, tâm đường tròn ngoại/nội tiếp; giao điểm và nối điểm. Câu yêu cầu ("Chứng minh…", "Tính…") được bỏ qua khi dựng.

- Câu dựng nào không đọc được thì cả đề bị từ chối (`UNSUPPORTED_SENTENCE`), để không có bước nào bị bỏ sót trên hình.
- Khi đề không cho đủ số đo (ví dụ R chữ, điểm tuỳ ý trên cung), hình là bản phác hợp lý. Các điểm phụ thuộc vào lựa chọn tự do được đánh dấu và không đưa vào số đo chính xác.
- Khi viết câu figure-first, `figure_measurements` đưa số đo chính xác của phần hình xác định (độ dài, góc; tính theo R nếu đề dùng R) cho người viết đề và người duyệt, để đáp án câu khó tính đúng.
- Một hình cơ bản không có số liệu ("Cho tam giác ABC vuông tại A.") không được nhận. Phán quyết INVALID của mẫu cố định (thiếu đơn vị, dữ kiện mâu thuẫn) vẫn giữ nguyên, trừ khi đề có thêm ít nhất một bước dựng.
- Backend phải có `plane_construction_v1` trong `StemVisual:AcceptedTemplates`.

Pytest `test_family_examples_parse_to_their_template` đảm bảo mọi câu ví dụ đều được extractor đọc ra đúng domain của nhóm.

## 6. Sinh câu khi hình là nguồn dữ kiện

Code:

- `AI_Services/app/services/assignment_generation/figure_first.py`
- `pipeline.AssignmentGenerationPipeline._generate_figure_question`
- `generators._figure_block`

Các slot `visual_role = data` được sinh riêng từng câu, trước các slot thường (slot thường vẫn sinh theo lô). Mỗi câu có tối đa 2 lượt thử (`FIGURE_ATTEMPTS = 2`).

### 6.1. Bước 1: viết dữ kiện hình (`generate_figure_source`)

AI nhận các thông tin sau:

- chủ đề của slot;
- độ khó;
- câu ví dụ đã chọn theo topic, kèm lời dặn "giữ đúng dạng, đổi số";
- nếu lượt trước **parse fail**: nhắc chép đúng khuôn, chỉ đổi số;
- nếu lượt trước parse **được** nhưng đề/lời giải chưa đạt: **giữ nguyên** `figure_source`, chỉ viết lại stem;
- kiến thức tham khảo lấy từ ngân hàng tri thức.

AI trả về `FigureSourceDraft.figure_source`: một hoặc hai câu tiếng Việt, đủ để định nghĩa hình, không có câu hỏi, không có lời giải, không dùng `$` hay LaTeX.

### 6.2. Bước 2: kiểm tra mẫu vẽ đọc được (`figure_domain`)

Hệ thống tạo một snapshot tạm có `stem = figure_source`, rồi chạy đúng extractor và validator mà luồng vẽ dùng:

- `RuleBasedProblemExtractor.extract_problem_data`
- `DefaultProblemValidator.validate_problem`

Domain trả về phải nằm trong danh sách domain của nhóm. Nếu không, lượt này hỏng và hệ thống thử lại.

Bước này bảo đảm dữ kiện ẩn chắc chắn vẽ được trước khi tốn thêm một lần gọi AI để viết đề.

### 6.3. Bước 3: viết đề bài

Hệ thống gọi bộ sinh câu thường (MCQ, đúng/sai hoặc tự luận), nhưng prompt có thêm khối sau:

```text
Câu này đi kèm một hình vẽ. Học sinh chỉ nhìn thấy hình, không thấy đoạn dữ kiện sau:
Dữ kiện của hình: <figure_source>
- Đề bài phải yêu cầu học sinh đọc dữ kiện từ hình, ví dụ 'Cho hàm số y = f(x) có bảng biến thiên như hình bên' hoặc 'Quan sát hình vẽ bên'.
- Không chép công thức, hệ số, tọa độ, độ dài, khoảng hay bất phương trình của hình vào đề bài, các phương án, các mệnh đề hay lời giải.
- Lời giải viết theo cách đọc từ hình, ví dụ 'Từ đồ thị, parabol mở lên và có đỉnh tại x = 3', không viết lại công thức của hình.
- Lời giải và đáp án phải đúng theo dữ kiện của hình.
```

### 6.4. Bước 4: kiểm tra đáp án trên dữ kiện đầy đủ

Đề bài một mình không đủ để giải. Vì vậy, trước khi kiểm tra, hệ thống ghép tạm dữ kiện ẩn vào đề (`with_figure_data`):

```text
<stem>
Dữ kiện trong hình (học sinh chỉ thấy hình vẽ; lời giải phải đọc dữ kiện từ hình, không chép lại công thức hay số liệu này): <figure_source>
```

Bản ghép này dùng cho checker trong code. Prompt **review-and-fix** tách riêng: khối `Stem:` chỉ là đề học sinh; công thức nằm ở khối `Hidden figure data` kèm lệnh không chép vào stem/lựa chọn/lời giải. Nếu reviewer vẫn `is_correct=true` mà lời giải có công thức, hệ thống cắt công thức khỏi lời giải (`salvage_figure_question`) thay vì hủy cả câu.

`verify_mcq` có checker đọc `y = ax^2+bx+c` trong dữ kiện hình để chấm đỉnh và tính đơn điệu (câu parabol như "quan sát hình bên… đơn điệu" có thể `passed`).

- SymPy checker;
- LLM verifier;
- review-and-fix;
- sinh rubric cho câu tự luận.

Sau khi kiểm tra, `_attach_figure` cắt phần ghép khỏi `stem` (`split_figure_data`), rồi gắn `figure_source` và `visual_role = data` vào câu.

### 6.5. Bước 5: quyết định nhận câu (`accepts_figure_question`)

Câu chỉ được nhận khi đủ ba điều kiện:

1. **Đáp án đã được xác nhận:** `verification_status = passed`. Câu `needs_review` (ví dụ lý do `no compatible checker`, hay mọi câu đúng/sai khi chưa có checker) không được giữ làm câu có hình. Lý do: luồng vẽ hình chặn snapshot chưa `passed` ở bước G1 (`UPSTREAM_VERIFICATION_FAILED`). Nếu giữ câu như vậy, đề sẽ ghi "như hình bên" mà không có hình, và bài không giao được vì hình là bắt buộc. Điều kiện này cũng bao gồm lỗi hình thức, vì form gate đặt câu về `needs_review`.
2. **Có nhắc tới hình:** `references_provided_visual(stem)` trả về đúng, tức là đề có cụm kiểu "như hình bên", "quan sát hình", "đồ thị như hình".
3. **Không lộ dữ kiện ở bất kỳ phần nào học sinh có thể đọc** (`question_leaks_figure_data`): đề bài, các phương án (MCQ), các mệnh đề (đúng/sai), lời giải, và đáp án cuối (tự luận). Hệ thống tách các mảnh dữ kiện từ `figure_source` rồi tìm từng mảnh trong từng phần, sau khi bỏ khoảng trắng, `$`, `\`, `{}` và đưa về chữ thường. Các loại mảnh gồm:
   - phương trình hàm `y = …`, `f(x) = …`;
   - toạ độ điểm `A(1; 2)`;
   - độ dài `AB = 5`;
   - bất phương trình `x + 2y ≤ 4`;
   - khoảng, đoạn `[-2; 3)`.
   
   Mảnh phải dài ít nhất 3 ký tự và có chữ số. Nếu chỉ lời giải lộ công thức còn đề/phương án sạch và câu đã `passed`, hệ thống cắt mảnh đó khỏi lời giải rồi nhận câu hình. Lời giải "Từ đồ thị, parabol mở lên và có đỉnh tại x = 3…" thì đạt sẵn.

Rubric của câu tự luận (các checkpoint) không bị kiểm tra, vì đó là tài liệu chấm của giáo viên.

Hệ quả: câu đúng/sai và các dạng chưa có checker phù hợp hiếm khi trở thành câu có hình. Muốn tăng số câu có hình thì cần thêm checker cho các dạng đó, hoặc bật LLM verifier.

### 6.6. Quay về câu thường

Câu quay về câu thường khi rơi vào một trong các trường hợp sau:

- hết 2 lượt thử mà vẫn lộ dữ kiện ở đề/phương án, hoặc chưa `passed`;
- AI trả lỗi, kể cả khi OpenAI từ chối prompt;
- nhóm mẫu vẽ không tồn tại;
- `figure_source` không parse được.

Nếu đã có bản draft (parse được, đã viết đề): hệ thống **đưa dữ kiện hình vào stem**, gỡ `visual_role`, **không** nhét slot vào lô MCQ để sinh + verify lại. Chỉ khi chưa có draft nào (parse fail cả hai lượt, hoặc lỗi OpenAI) thì slot mới vào lô sinh câu thường. Số câu của đề không đổi.

## 7. Lưu trữ và hợp đồng dữ liệu

### 7.1. AI → Backend

`GeneratedMcq`, `GeneratedTrueFalse` và `GeneratedEssay` có thêm hai trường:

```json
{
  "stem": "Cho parabol (P) có đồ thị như hình bên. Tìm tọa độ đỉnh của (P).",
  "visualRole": "data",
  "figureSource": "Cho parabol (P): y = x^2 - 4x + 3."
}
```

Câu thường có `"visualRole": "none"` và `"figureSource": null`.

### 7.2. Backend kiểm tra và tạo snapshot

Code: `BackEnd/src/TuteClass.Application/Services/Assignments/Helpers/StemSnapshotProfile.cs`.

- `ValidateQuestions`:
  - `visualRole` chỉ nhận `data`, `none` hoặc không có.
  - Khi `visualRole = data` thì `figureSource` phải khác rỗng.
- `Build`:
  - Chỉ chép `figureSource` và `visualRole` vào snapshot khi câu thực sự mang dữ kiện hình (`CarriesFigureData`).
  - Câu thường giữ nguyên dạng snapshot cũ, nên `snapshotHash` của câu thường không đổi so với trước khi có chức năng này.
  - Với câu có hình, `figureSource` nằm trong phần được hash. Đổi dữ kiện hình là đổi hash.

### 7.3. Đặt lịch vẽ hình

Code: `StemVisualService.PrepareGenerationAsync`, hàm `InitialPolicy`.

| Trường hợp | Policy gửi sang AI |
|---|---|
| Cấu hình `StemVisual:Policy = off` | `off` |
| Câu có `visualRole = data` | `required` |
| Câu thường | `auto` |

Hình của câu `data` là bắt buộc: thiếu hình thì học sinh không làm được bài.

### 7.4. AI đọc snapshot

Code: `AI_Services/app/schemas/stem_visual.py`.

`FinalQuestionSnapshot` có thêm `figure_source`, `visual_role` và hai thuộc tính:

- `carries_figure_data`: đúng khi `visual_role == "data"` và `figure_source` khác rỗng.
- `visual_source`: trả về `figure_source` nếu câu mang dữ kiện hình, ngược lại trả về `stem`.

Hash của snapshot được kiểm tra trên toàn bộ dict nhận được, nên hai trường mới cũng được bảo vệ bởi hash.

## 8. Luồng vẽ hình đọc từ dữ kiện ẩn

Luồng vẽ không có pipeline mới. Các bước cũ chỉ đổi nguồn đọc từ `snapshot.stem` sang `snapshot.visual_source`.

| Bước | Code | Thay đổi |
|---|---|---|
| Đánh giá nhu cầu (G2) | `stem_visual/need_assessor.py` | Đọc `visual_source`. `has_figure_ref` đúng khi `carries_figure_data`, hoặc khi stem nhắc tới hình hay yêu cầu vẽ. Kết quả: câu `data` luôn có `necessity = required`. |
| Trích dữ kiện (G3) | `stem_visual/problem_extractor.py` | Chạy chuỗi template `parse_*` trên `visual_source`. |
| Kiểm tra dữ kiện (G3) | `stem_visual/problem_validator.py` | Mọi phép đối chiếu dữ kiện dùng `visual_source`. |
| Requirement, spec, render (G4–G6) | không đổi | Vẽ từ `ProblemData` như cũ. |
| Kiểm tra hình thực tế (G7–G9) | `stem_visual/verifier.py` | Kiểm tra ngữ nghĩa G8 đối chiếu với `visual_source`. |
| Lưu kết quả (G10) | không đổi | |

Ví dụ: snapshot có `stem = "Cho hàm số y = f(x) có đồ thị như hình bên. Hàm số có bao nhiêu điểm cực trị?"` và `figure_source = "Cho hàm số y = x^3 - 3x + 1."`. Extractor đọc `figure_source`, ra domain đồ thị, và hình được vẽ đúng hàm `x^3 - 3x + 1`. Stem không chứa số nào nhưng hình vẫn đúng.

Các gate G0–G12, cách xử lý lỗi và quy chuẩn hình vẽ SGK vẫn theo `STEM_VISUAL_MASTER_SPEC.md`.

## 9. Giáo viên sửa câu, duyệt và giao bài

- **Xem dữ kiện ẩn:** panel hình minh hoạ của câu (`StemVisualReviewPanel`, chỉ có ở màn hình giáo viên) hiện khung "Dữ kiện của hình (học sinh không thấy đoạn này)" khi `snapshot.visualRole = data`. Dữ liệu lấy từ `snapshot` trong `VisualReviewDto`, nên Backend không cần API mới. Giáo viên dùng khung này để đối chiếu hình đã vẽ và đáp án trước khi duyệt.
- **Sửa câu** (`StemVisualService.InvalidateEditAsync`):
  - `figureSource` và `visualRole` được giữ nguyên từ bản gốc, vì bản sửa được dựng từ JSON cũ.
  - Hai khoá này nằm trong `visualInputs`, nên thay đổi chúng làm hình hiện tại thành `Stale` và tạo phiên bản snapshot mới.
  - Sửa nội dung đề cũng làm hình `Stale` như trước.
- **Giao bài** (`ValidateAndPinPublicationAsync`): thao tác vẽ có `Policy = required`. Vì vậy không thể giao bài khi hình của câu `data` chưa được tạo hoặc chưa được duyệt, và không thể gỡ hình của câu này.

## 10. Kiểm thử

| Test | Nội dung |
|---|---|
| `AI_Services/tests/unit/test_figure_first.py` | Chấm mức theo yêu cầu cần đạt (gồm tọa/toạ, Oxyz, tam giác đồng dạng, lớp 5); hạn mức 10–30%; mọi câu ví dụ đọc được; `pick_example` lượng giác; checker parabol đơn điệu/đỉnh `passed` giữ hình; lộ lời giải thì cắt công thức và giữ hình; lộ đề thì câu thường từ draft, không gọi batch MCQ; prompt review không nhét công thức vào `Stem:`. |
| `BackEnd/tests/.../StemSnapshotProfileTests.cs` | `figureSource` vào snapshot và làm đổi hash; câu thường giữ hash cũ; từ chối `visualRole` lạ và `figureSource` rỗng. |

Chạy test:

```powershell
cd AI_Services; python -m pytest tests/unit/test_figure_first.py -q
cd BackEnd; dotnet test --filter "FullyQualifiedName~StemSnapshotProfileTests"
```

## 11. Bản đồ code

| Phần | File |
|---|---|
| Schema blueprint và câu sinh ra | `AI_Services/app/schemas/assignment_generation.py` (`VisualRole`, `FigureSourceDraft`, các trường trên `QuestionBlueprint` và `GeneratedQuestionBase`) |
| Chọn câu có hình | `AI_Services/app/services/assignment_generation/visual_affinity.py` |
| Gắn vào blueprint | `AI_Services/app/services/assignment_generation/blueprint.py` |
| Sinh dữ kiện hình và các kiểm tra | `AI_Services/app/services/assignment_generation/figure_first.py` |
| Prompt viết đề có hình | `AI_Services/app/services/assignment_generation/generators.py` (`_figure_block`) |
| Điều phối, ghép và cắt dữ kiện | `AI_Services/app/services/assignment_generation/pipeline.py` (`_generate_figure_question`, `_draft_with_figure_data`, `_attach_figure`, `_without_figure`) |
| Snapshot phía AI | `AI_Services/app/schemas/stem_visual.py`, `AI_Services/app/services/stem_visual/snapshot_adapter.py` |
| Luồng vẽ đọc dữ kiện ẩn | `stem_visual/need_assessor.py`, `problem_extractor.py`, `problem_validator.py`, `verifier.py` |
| Snapshot và kiểm tra phía Backend | `BackEnd/.../Helpers/StemSnapshotProfile.cs` |
| Policy vẽ, sửa câu, giao bài | `BackEnd/.../Assignments/StemVisualService.cs` |

## 12. Hạn chế hiện tại và hướng cải thiện

Các điểm dưới đây đã biết và chưa xử lý. Thứ tự gần đúng theo mức ảnh hưởng.

### 12.1. Nhóm khác `function_graph` vẫn một câu ví dụ

Đồ thị đã có nhiều khuôn theo topic. Bảng biến thiên, hình chóp, Oxy… vẫn một câu mẫu. Bài lệch khuôn vẫn dễ fail parse.

### 12.2. Toạ độ không gian Oxyz

Bài có `Oxyz` không còn bị gán Oxy 2D, nhưng cũng **không có hình** vì chưa có family `coordinate_space`.

Hướng sửa: thêm nhóm với domain `math.coordinate_space` khi Lâm nghiệm thu template Oxyz.

### 12.3. Bảng biến thiên và bảng xét dấu đang dùng hàm đơn giản

Ví dụ hiện tại là hàm bậc hai. Đề lớp 12 thường cho bảng biến thiên của hàm bậc ba, bậc bốn hoặc phân thức, và không cho công thức.

Hướng cải thiện template: cho phép `figure_source` mô tả trực tiếp các cột của bảng (các mốc x, dấu của y', giá trị y), thay vì phải có công thức hàm. Khi đó đề sẽ đúng dạng "Cho hàm số y = f(x) có bảng biến thiên như sau".

### 12.4. Kiểm tra lộ dữ kiện dựa trên mẫu chữ

`stem_leaks_figure_data` chỉ bắt các mảnh có dạng cố định: phương trình, toạ độ, độ dài, bất phương trình, khoảng. Nếu AI viết lại dữ kiện bằng lời, ví dụ "parabol có đỉnh tại điểm có hoành độ 2", thì không bị bắt.

Hướng sửa:

- so sánh `ProblemData` trích từ `stem` với `ProblemData` trích từ `figure_source`: nếu trích từ `stem` cũng ra đủ dữ kiện thì đề đã lộ;
- hoặc thêm một lần LLM kiểm tra "đề có giải được khi không nhìn hình không".

### 12.5. Hình bắt buộc vẽ hỏng thì giáo viên bị kẹt

Câu `data` có policy `required`. Câu đã `passed` nên qua được bước G1, nhưng nếu các bước sau (render, kiểm tra hình) thất bại thì bài vẫn không giao được cho tới khi có hình được duyệt. Hiện chưa có thao tác "chuyển câu này về câu thường" (đưa dữ kiện vào đề, đặt `visualRole = none`).

Hướng sửa: thêm thao tác đó ở Backend và Frontend, ghi `teacher_edit` như các lần sửa khác.

### 12.6. Ít câu có hình ở dạng chưa có checker

Parabol (đỉnh, đơn điệu) đã chấm được. Cực trị bậc ba, đúng/sai, đọc bảng biến thiên… vẫn `needs_review` rồi thành câu thường (giữ draft, không sinh lại lô).

### 12.7. Tốn thêm lượt gọi AI

Mỗi câu có hình cần ít nhất 2 lượt gọi (dữ kiện, rồi đề). Lượt 2 không viết lại `figure_source` nếu đã parse được. Reviewer không còn nhận công thức trong khối Stem. Câu fail hình không đi qua batch MCQ lần nữa.

Các câu này vẫn sinh riêng từng câu, không theo lô. Với đề 50 câu có 15 câu có hình, thời gian tạo đề vẫn tăng.

Hướng sửa: gộp bước viết dữ kiện của nhiều slot vào một lượt gọi, hoặc chạy song song các slot có hình.

## 13. Thêm một nhóm hình mới

1. Bảo đảm template mới đã có trong chuỗi `parse_*` của `RuleBasedProblemExtractor`, đã được `DefaultProblemValidator` chấp nhận, và có tên trong `StemVisual:AcceptedTemplates` ở cấu hình Backend.
2. Thêm một `FigureFamily` vào `FIGURE_FAMILIES`, gồm tên nhóm, các domain chấp nhận và các câu ví dụ đã đọc được.
3. Thêm luật từ khoá (dạng đã bỏ dấu) vào `_REQUIRED_RULES_ASCII` hoặc `_OPTIONAL_RULES_ASCII`.
4. Nếu dữ kiện có dạng số liệu mới (ví dụ góc, bán kính), thêm mẫu vào `_DATA_FRAGMENTS` để kiểm tra lộ dữ kiện bắt được.
5. Chạy `pytest tests/unit/test_figure_first.py`. Test câu ví dụ sẽ tự chạy cho nhóm mới.
