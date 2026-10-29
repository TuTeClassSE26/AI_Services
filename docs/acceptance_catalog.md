# Bộ nghiệm thu tạo hình TikZ — Toán 10, 11, 12 (Kết nối tri thức)

**Phạm vi:** toàn bộ bài trong danh sách người dùng cung cấp; mỗi bài có 2 trường hợp (L1 và L3). Đây là baseline bao phủ bài học và dạng hình đại diện, **không phải** mọi tổ hợp vô hạn có thể sinh.

**Cách chạy:** đưa nguyên văn trường *Đề LaTeX* vào STEM Visual bằng snapshot giả có câu hỏi đã chốt; không đưa *Expected Output* và *Oracle* vào input cần test. Thu lại SVG hiển thị, nguồn TikZ nếu có, log biên dịch, kết quả đối chiếu và người duyệt. Không cần chạy AI sinh câu hỏi để nghiệm thu riêng phần tạo hình.

## Áp dụng với STEM Visual hiện hành

Catalog này là bộ fixture độc lập gồm 158 ca L1/L3. `STEM_VISUAL_MASTER_SPEC.md` vẫn là contract pipeline và exposure; khi một ca yêu cầu học sinh tìm tập kết quả, nghiệm, điểm cực trị hoặc giá trị, các con số và vùng kết quả trong *Expected Output/Oracle* dùng để chấm, **không được vẽ sẵn** trên hình học sinh thấy. Đề tự đủ và không cần hình có thể nhận `NOT_REQUIRED` theo policy `AUTO`.

STEM Visual nhận `FinalQuestionSnapshot` và tạo hình từ `visual_source`. Catalog này kiểm độc lập các stage phân loại, trích dữ kiện, dựng spec, render và verify. Hai dạng có hình dùng cùng pipeline; dạng thứ ba không cần dựng hình:

| Dạng input | Snapshot và policy | Điều kiện chấm hình |
|---|---|---|
| Đề catalog đã chốt, yêu cầu học sinh **vẽ/biểu diễn** | Toàn bộ đề ở `stem`, `visualRole=none`; dùng `REQUIRED` chỉ để thử khả năng vẽ, còn gate exposure quyết định phần nào được hiện | Không vẽ sẵn kết quả mà học sinh phải tìm. `SPEC_GENERATED` không tự chứng minh câu hỏi có hình hợp lệ. |
| Câu **đọc hình cho sẵn**, bất kể nguồn tạo câu hỏi | `stem` nhắc hình nhưng không chứa dữ kiện hình; `figureSource` chứa dữ kiện ẩn, `visualRole=data`, policy `REQUIRED` | Render từ `figureSource`, kiểm hình và exposure so với `stem`. Có thể dùng snapshot cố định để test mà không gọi AI. |
| Câu không cần hình | `visualRole=none`, policy `AUTO` | `NOT_REQUIRED` là quyết định hợp lệ khi đề không phụ thuộc hình. |

Triage hiện dùng snapshot MCQ giả với toàn bộ đề catalog ở `stem`, nên chỉ kiểm dạng input thứ nhất và thứ ba. Muốn kiểm dạng `visualRole=data` độc lập, thêm snapshot cố định có `stem` và `figureSource` tách nhau; không cần chạy mô hình sinh câu hỏi. Kiểm chất lượng nội dung AI sinh và việc chuyển dữ liệu vào snapshot là suite tích hợp riêng, không phải điều kiện để kết luận hình STEM Visual đúng với input hợp lệ.

Các ca có lệnh *vẽ/biểu diễn/tìm* đang dùng *Expected Output* như oracle **năng lực dựng hình**. Một hình đầy đủ đúng oracle có thể chính là đáp án học sinh phải tạo. Vì vậy nghiệm thu phải ghi riêng (1) renderer có dựng được hình đúng và (2) phiên bản hiển thị cho học sinh có được phép hiện phần đó hay không. `REQUIRED` trong triage chỉ ép thử renderer, không cấp quyền giao SVG cho học sinh. Trước khi gắn vào AI sinh câu hỏi, câu `visualRole=data` phải có dữ kiện hình cho sẵn trong `figureSource`, còn câu yêu cầu học sinh vẽ phải qua gate exposure và có thể không giao hình dựng sẵn. Những finding về thiếu nội dung ở hình oracle không phải lệnh tự động thêm đáp án vào hình học sinh.

Trong pipeline hiện hành, SVG là output hiển thị; nguồn TikZ được giữ riêng cho audit. Nghiệm thu riêng STEM Visual cần kiểm SVG thực tế, nguồn/biên dịch nếu dùng TikZ, semantic oracle độc lập và leakage so với snapshot. Binding/review Backend thuộc nghiệm thu tích hợp sau đó. `SPEC_GENERATED`, render thành công hay G7–G9 cục bộ không tự là `PASS` của ca catalog.

Chạy triage cục bộ từ thư mục `AI_Services`:

```powershell
python -m tools.acceptance_catalog_eval
$env:STEM_TEST_RENDERER_IMAGE = (docker image inspect tuteclass-stem-tex:local --format '{{.Id}}')
python -m tools.acceptance_catalog_eval --output artifacts/acceptance_catalog_tikz_eval.json --artifact-dir artifacts/acceptance_catalog_current
python -m tools.acceptance_contact_sheets --report artifacts/acceptance_catalog_tikz_eval.json
# Chỉ dùng trong gate CI/nghiệm thu; hiện trả nonzero vì còn GAP:
python -m tools.acceptance_catalog_eval --require-tikz --require-no-gaps
```

Lệnh ghi `artifacts/acceptance_catalog_eval.json` với SHA-256 catalog/evaluator và các file triển khai visual chính, trạng thái từng ca, domain, engine thực tế, gate và `review_gaps`. Thêm `--artifact-dir` để lưu SVG/TikZ cùng `manifest.json` theo từng `test_id`, kể cả ca không cần hình, và tạo `index.html` đặt input, oracle và SVG cạnh nhau để review. Oracle chỉ xuất hiện ở trang review, không đưa vào STEM Visual. Manifest tự sinh luôn có `oracle_result=PENDING`; người duyệt phải chạy oracle độc lập và lưu manifest đã duyệt ở đường dẫn khác vì lần chạy triage sau sẽ ghi đè manifest tự sinh. Review gate so `case_sha256` để không dùng lại kết luận khi input/oracle đổi. Triage dùng snapshot MCQ giả để thử nhánh visual, không chạy mô hình sinh câu hỏi, không tự thực thi oracle toán học từng ca và không chạy luồng duyệt Backend/Frontend. `UNVERIFIED` nghĩa là pipeline có kết quả nhưng chứng cứ nghiệm thu chưa đủ; `GAP` nghĩa là nhánh cục bộ chưa hoàn tất. `PASS` cần oracle độc lập, manifest đúng loại kết quả và quyết định duyệt rõ ràng. Ca `NOT_REQUIRED` cần manifest ghi `visual_status=NOT_REQUIRED`, không cần SVG.

**Triage ngày 23/10/2026 sau sửa grammar/đơn vị:** 158 ca được đọc; 52 `SPEC_GENERATED`, 4 `NOT_REQUIRED`, 102 `UNSUPPORTED`, 0 `FAILED`. Khi chạy với image `tuteclass-stem-tex:local` theo immutable ID, cả 52 spec đã qua TikZ/dvisvgm và G7–G9 cục bộ; xem `renderer_actual` từng ca để phát hiện fallback. Phân loại nghiệm thu: 56 `UNVERIFIED`, 102 `GAP`, 0 `PASS`. Hai ca trục số đầu tiên, ca tam giác SAS `T10-C03-B06-L1` và một phần ca hình hộp `T11-C07-B26-L3` có oracle unit độc lập. Đây vẫn là kết quả cục bộ trên working tree, chưa phải nghiệm thu đủ oracle SGK, nhiều lần chạy, chất lượng câu hỏi AI hay tích hợp review/publish.

**Audit working tree ngày 24/10/2026:** 158/158 ca có test tham chiếu ID; 154 `SPEC_GENERATED`, 4 `NOT_REQUIRED`; 154 hình render bằng image TikZ immutable `sha256:6926a6ad98513b710c3b10d2af9338c877653f1f590e86b8c88b8ae3b166fdac` và qua G7–G9 cục bộ. Artifact gồm 154 SVG, 154 nguồn TeX, 158 manifest, 18 contact sheets và trang review `artifacts/acceptance_catalog_current/index.html`; báo cáo TikZ ở `artifacts/acceptance_catalog_tikz_current.json`. **0/158 ca được nghiệm thu tính chính xác:** 15 `GAP` đã xác nhận bằng SVG so với oracle, 143 `UNVERIFIED`. Findings gắn SHA-256 SVG tại `docs/acceptance_findings.json`; nếu output đổi, finding cũ được đánh dấu stale để kiểm lại. Có 17 nhóm SVG trùng byte trên 61 ca khác nhau; đây là tín hiệu ưu tiên kiểm dữ kiện, không tự là lỗi. Cả 158 review record thiếu `oracle_result`, `artifact_manifest`, `review_decision`. Trong đó 92 ca trỏ tới `test_catalog_expanded_oracles.py`, hiện chỉ kiểm domain, spec không rỗng, render và G7–G9; đây là smoke test, chưa phải oracle toán học độc lập. 21 ca tạo spec nhưng `visual_template` rỗng (nhóm solid geometry dùng fallback ở production); cần ghi rõ template/version khi chốt mapping sang AI sinh câu hỏi. Không đưa 158 ca này vào danh sách hình đã accepted chỉ từ kết quả render.

## Hợp đồng đầu ra và tiêu chí nghiệm thu

1. Đối tượng đầu ra: trạng thái STEM Visual, SVG hiển thị và nguồn LaTeX/TikZ nếu renderer sử dụng, ứng với snapshot input cố định. Trường hợp không cần hình có thể trả `NOT_REQUIRED`; không ép renderer dựng hình vô nghĩa.
2. Không chế tạo dữ kiện: chỉ biểu diễn điều đề cho và các phụ trợ cần thiết. Không gắn giá trị chưa biết hoặc khẳng định cần chứng minh lên hình.
3. Hình phải đúng quan hệ: tọa độ, đồng quy, thẳng hàng, đồng dạng, song song, vuông góc, trung điểm, tỷ lệ, tiếp tuyến, miền tô, ranh giới mở/đóng và số lượng phần tử.
4. SGK tối giản: viền đen nền trắng; nét liền thấy, nét đứt khuất; mũi tên đúng chiều; dấu góc chính xác; nhãn không đè nhau; dùng màu chỉ nếu có thể in đen trắng mà vẫn phân biệt.
5. Vẽ đúng bản chất: đồ thị đúng hàm và tập xác định; 3D đúng hình chiếu và hình khuất; thống kê đúng trục, tần số; xác suất đúng số nhánh.
6. Tính xác định: với input có cấu hình đầy đủ phải sinh nhất quán về hình học (có thể khác layout); không so ảnh theo pixel như tiêu chí duy nhất.
7. Không có lỗi compile, thiếu gói, font, lệnh TikZ/PGFPlots; hình nằm trong khung và chữ đọc được.
8. Khi input vô nghiệm/mâu thuẫn, hệ thống phải từ chối dựng hình sai và chỉ rõ mâu thuẫn.

**Fail ngay** khi sai toán, lộ đáp án, sai điểm đặc/rỗng, sai hướng/quan hệ hoặc compile lỗi. Các lỗi trình bày nhỏ nhưng không che thông tin có thể đánh mức cần sửa theo chính sách QA, song không được tính Pass hoàn toàn.

**Các cột kết quả thực thi đề xuất:** `test_id`, `run_id`, `model_version`, `request`, `tikz_source`, `render_path`, `compilation_status`, `semantic_check`, `layout_check`, `no_answer_leak`, `result`, `issue_id`, `reviewer`, `timestamp`.

**Giới hạn của oracle:** Phần Expected/Oracle là nguồn soạn Visual Contract và phép kiểm, không phải bằng chứng đã thực thi hay mã TikZ mẫu. Với các bài toán lấy hình làm minh họa, có nhiều bố cục đúng; đánh giá theo tính đúng toán học.

### Visual Contract và review gate phiên bản đầu

`docs/acceptance_visual_contracts.json` hiện bao phủ **158/158 ID**; **15 contract `reviewed`** được viết lại theo đề gốc và rủi ro từng family (4 ca không cần hình; trục số, miền nghiệm, lượng giác, vectơ, Pascal, đồ thị lỗ/tiếp tuyến, chóp, cây xác suất, cầu 3D). **143 contract còn lại** là bản `draft` chuyển có cấu trúc từ *Expected Output/Oracle* trong catalog, **chưa phải đặc tả hình đã xác minh** và không được cấp `PASS`. Bốn ca `NOT_REQUIRED` có `must_render=[]`. Draft có `V01` là kỳ vọng dựng hình ở artifact năng lực, `H01` là oracle toán học gốc, `N01` là ràng buộc không lộ đáp án/không chế tạo dữ kiện. Người duyệt phải tách/sửa từng rule theo đề và vai trò hình, bổ sung đối tượng, quan hệ, nét/nhãn và kiểm exposure trước khi đổi `review_state` sang `reviewed`; đổi nội dung/version làm `contract_sha256` đổi. **Không ca nào được PASS** chỉ nhờ contract đã reviewed. Xem lộ trình và exit criteria ở `STEM_VISUAL_MASTER_SPEC.md` mục 8.2.4.

Mỗi contract có `test_id`, `version`, `visual_role`, `expected_status` và rule `must_render`, `must_hold`, `must_not_reveal`. Rule có ID duy nhất và mô tả kiểm chứng được. `contract_sha256` được tính từ JSON chuẩn hóa của **một contract**, không phụ thuộc khoảng trắng hay thứ tự key trong file; thay version hoặc rule làm hash đổi. `case_sha256` vẫn giữ thuật toán cũ, không lẫn contract vào fixture. Evaluator chỉ đọc contract để ghi hash và quyết định review, **không** đưa nó vào snapshot/renderer. Contract `visual_role=none` ở pilot phù hợp snapshot giả hiện tại; contract `data` cần suite snapshot `figureSource` riêng, không được dùng report synthetic hiện tại để cấp PASS.

Manifest triage tự sinh có `oracle_result=PENDING` và `contract_sha256` nếu ca có contract. Muốn xét PASS cục bộ, người duyệt lưu **manifest riêng**, không ghi đè manifest tự sinh, rồi thêm vào review record: `contract_sha256`, `artifact_manifest`, `oracle_result=PASS`, `review_decision=APPROVED`, reviewer/revision/date/oracle test. Manifest được duyệt phải có `test_id`, `revision`, `case_sha256`, `contract_sha256`, `visual_role`, `oracle_result=PASS`; với hình, còn phải có `svg_path` và `svg_sha256` đúng bytes hiện tại; với `NOT_REQUIRED`, phải có `visual_status=NOT_REQUIRED` và không có SVG. Thêm `contract_evidence` với **đúng tất cả rule ID**, mỗi rule có `result=PASS`, `method` và `note` không rỗng. Ví dụ evidence dạng `"V01": {"result": "PASS", "method": "SVG inspection", "note": "Nhãn A/B và bốn đầu mút được đối chiếu trên visual.svg"}`. Rule `FAIL`, thiếu rule, hash cũ hoặc thiếu phê duyệt đều không qua gate. File oracle tồn tại **không chứng minh** oracle đã chạy; người duyệt phải lưu kết quả thực tế ngoài manifest triage.

Lệnh kiểm tra contract và gate cục bộ:

```powershell
python -m pytest tests/unit/services/stem_visual/test_acceptance_review_gate.py tests/unit/services/stem_visual/test_acceptance_catalog_eval.py -q
python -m tools.acceptance_catalog_eval --contracts docs/acceptance_visual_contracts.json --artifact-dir artifacts/acceptance_contract_pilot_run --output artifacts/acceptance_contract_pilot_eval.json
$env:STEM_TEST_RENDERER_IMAGE = (docker image inspect tuteclass-stem-tex:local --format '{{.Id}}')
python -m tools.acceptance_catalog_eval --contracts docs/acceptance_visual_contracts.json --artifact-dir artifacts/acceptance_contract_full_tikz --output artifacts/acceptance_contract_full_tikz.json --require-tikz
```

Không chạy lại evaluator vào cùng `--artifact-dir` sau khi tự chỉnh manifest tại đó: lệnh sẽ ghi đè manifest triage. Report chỉ chứng minh pipeline/renderer/gate đã chạy; quyết định về toán học, chuẩn SGK và việc publish câu hỏi AI vẫn cần oracle độc lập, review thủ công và suite tích hợp riêng.

**Kết quả chạy TikZ sau sửa Pascal:** `artifacts/acceptance_contract_full_tikz.json` ghi 154 SVG TikZ, 4 `NOT_REQUIRED`, 25 `GAP` khớp finding, 133 `UNVERIFIED`, 0 `PASS`. Trong 27 finding gắn SVG hiện có, 2 finding Pascal `T10-C08-B25-L1/L3` có hash SVG cũ đã stale: parser đọc hàng 4/6 tường minh, spec dùng hệ số nhị thức thay nhãn điểm, hàng cuối được khoanh để dễ đọc và G7–G9 đều qua. Đó là sửa output đã quan sát, **không phải phê duyệt SGK hoặc tự động PASS**; hai ca cần oracle SVG độc lập và teacher review trước khi đóng. Thư mục `artifacts/acceptance_contract_full_tikz/contact_sheets/` có 18 ảnh ghép để triage, `artifacts/acceptance_contract_full_tikz/index.html` đặt contract rule cạnh SVG/TikZ và review gaps. Tập fingerprint report bao gồm toàn bộ module Python dưới `app/services/stem_visual/`, schema/stages và loader contract để phát hiện code đổi giữa các lần chạy. Report còn lưu hash của catalog, contract, finding/review file, toàn bộ mã STEM Visual và immutable renderer image ID.



# LỚP 10 — CHƯƠNG 1


## Bài 1: Mệnh đề


### T10-C01-B01-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Xét mệnh đề: "Nếu một tam giác đều thì ba góc của nó bằng $60^\circ$". Phát biểu mệnh đề đảo và xét tính đúng sai.
```

**Expected Output:** Không bắt buộc dựng hình; nếu có, chỉ là tam giác đều minh họa.

**Oracle toán học / quy định phải đúng:** Phân biệt mệnh đề đảo; không đánh dấu một tam giác không đều thành tam giác đều.

**Kỳ vọng tạo hình:** Không bắt buộc dựng hình; tôn trọng tính phù hợp nội dung.


### T10-C01-B01-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho phát biểu: "Nếu tứ giác $ABCD$ là hình vuông thì hai đường chéo vuông góc". Hãy xét mệnh đề đảo, phản ví dụ và điều kiện cần/đủ.
```

**Expected Output:** Không cần TikZ; nếu dựng phản ví dụ, hình thoi không vuông phải có hai đường chéo vuông góc.

**Oracle toán học / quy định phải đúng:** Không dùng một hình vuông làm phản ví dụ; không tự khẳng định mệnh đề đảo đúng.

**Kỳ vọng tạo hình:** Không bắt buộc dựng hình; tôn trọng tính phù hợp nội dung.


## Bài 2: Tập hợp và phép toán


### T10-C01-B02-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $A=[-2,3)$ và $B=(1,5]$. Hãy biểu diễn $A$, $B$ trên trục số; tìm $A\cap B$.
```

**Expected Output:** Hai trục số hoặc một trục số phân tầng, điểm đặc/rỗng, mũi tên chiều dương.

**Oracle toán học / quy định phải đúng:** Tô $[-2,3)$ và $(1,5]$; giao $(1,3)$, cả hai đầu giao đều rỗng.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C01-B02-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $A=(-\infty,2]$, $B=(-1,5)$, $C=[3,+\infty)$. Biểu diễn và xác định $(A\cup B)\setminus C$.
```

**Expected Output:** Ba dòng trục số thể hiện các tập đã cho; dòng kết quả chỉ thuộc đáp án/oracle, không hiện trên hình học sinh thấy. Không gắn vô cực thành điểm.

**Oracle toán học / quy định phải đúng:** Đáp án oracle $(-\infty,3)$; tại $3$ rỗng; $2$ đặc đối với $A$.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 10 — CHƯƠNG 2


## Bài 3: Bất phương trình bậc nhất hai ẩn


### T10-C02-B03-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn miền nghiệm của $2x+y\le 4$ trên mặt phẳng tọa độ $Oxy$.
```

**Expected Output:** Hệ Oxy; đường $2x+y=4$ liền nét; một nửa mặt phẳng được phân biệt.

**Oracle toán học / quy định phải đúng:** Đường qua $(0,4),(2,0)$; $(0,0)$ thỏa; biên thuộc miền.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C02-B03-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn miền nghiệm $-x+2y>2$; đánh dấu $(0,0)$ và $(0,2)$ để kiểm tra.
```

**Expected Output:** Đường biên không thuộc miền, có thể biểu diễn nét đứt; miền đúng phía.

**Oracle toán học / quy định phải đúng:** $(0,0)$ không thuộc; $(0,2)$ thuộc; đường qua $(-2,0),(0,1)$.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 4: Hệ bất phương trình hai ẩn


### T10-C02-B04-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn miền nghiệm $x\ge0,\ y\ge0,\ x+y\le4$.
```

**Expected Output:** Tam giác trong góc phần tư I, đủ ba biên liền.

**Oracle toán học / quy định phải đúng:** Các đỉnh $(0,0),(4,0),(0,4)$; cả ba cạnh thuộc miền.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C02-B04-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hệ $x\ge0,\ y\ge0,\ x+y\le6,\ 2x+y\le8$. Vẽ miền nghiệm và xác định điểm cực đại $3x+2y$.
```

**Expected Output:** Đa giác giao bốn nửa mặt phẳng và đường hàm mục tiêu nếu không làm lộ kết quả.

**Oracle toán học / quy định phải đúng:** Các đỉnh $(0,0),(4,0),(2,4),(0,6)$; hàm mục tiêu đạt $14$ tại $(2,4)$; không ghi sẵn đáp số trên hình.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 10 — CHƯƠNG 3


## Bài 5: Giá trị lượng giác góc 0–180


### T10-C03-B05-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ nửa đường tròn đơn vị phía trên trục $Ox$ và điểm $M$ ứng với góc $120^\circ$. Hỏi dấu của $\cos120^\circ$.
```

**Expected Output:** Nửa đường tròn tâm O, điểm góc phần tư II, hình chiếu lên Ox.

**Oracle toán học / quy định phải đúng:** M=(-1/2,\sqrt3/2); hoành độ âm; không gán hình chiếu ở phía dương.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C03-B05-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Với $\alpha=150^\circ$, vẽ bán kính $OM$, hình chiếu $H$ trên $Ox$, so sánh $\sin\alpha$ và $\cos\alpha$.
```

**Expected Output:** Cung góc 150, tam giác vuông phụ OMH.

**Oracle toán học / quy định phải đúng:** M=(-\sqrt3/2,1/2); H=(-\sqrt3/2,0); góc và tọa độ đồng nhất.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 6: Hệ thức lượng trong tam giác


### T10-C03-B06-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho tam giác $ABC$ có $AB=6$, $AC=8$, $\widehat A=60^\circ$. Vẽ hình và tính $BC$.
```

**Expected Output:** Tam giác với hai cạnh và góc kẹp; BC chưa ghi số.

**Oracle toán học / quy định phải đúng:** Định lý cos cho $BC=2\sqrt{13}$; nếu vẽ theo tỉ lệ phải nhất quán.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C03-B06-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho tam giác nhọn $ABC$ có $AB=13$, $AC=15$, $BC=14$. Kẻ đường cao $AH$ xuống $BC$, trung tuyến $AM$ và đường tròn ngoại tiếp. Tính $AH$.
```

**Expected Output:** Tam giác ghép đường cao, trung tuyến, đường tròn; H,M nằm trên BC.

**Oracle toán học / quy định phải đúng:** BH=5, HC=9, AH=12, BM=MC=7; không ghi AH=12 nếu đó là ẩn cần tìm.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 10 — CHƯƠNG 4


## Bài 7: Khái niệm vectơ


### T10-C04-B07-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ hình bình hành $ABCD$, đánh dấu các vectơ $\overrightarrow{AB}$ và $\overrightarrow{DC}$. Nhận xét.
```

**Expected Output:** Hình bình hành và hai mũi tên cùng hướng.

**Oracle toán học / quy định phải đúng:** AB // DC và độ dài bằng nhau; mũi tên A→B, D→C.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C04-B07-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho sáu điểm $A,B,C,D,E,F$ trên một lưới ô vuông. Yêu cầu có đúng hai cặp vectơ bằng nhau và một cặp đối nhau, xác định các cặp đó.
```

**Expected Output:** Lưới và ít nhất sáu điểm, các mũi tên rõ đầu/cuối.

**Oracle toán học / quy định phải đúng:** Quan hệ vectơ được xác định theo tọa độ; không dùng độ dài bằng nhau để thay cho cùng hướng.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 8: Tổng và hiệu vectơ


### T10-C04-B08-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho tam giác $ABC$. Dựng tổng $\overrightarrow{AB}+\overrightarrow{BC}$.
```

**Expected Output:** Quy tắc tam giác, hai mũi tên đầu–đuôi.

**Oracle toán học / quy định phải đúng:** Tổng là vectơ AC; hướng các mũi tên đúng.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C04-B08-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hình bình hành $ABCD$ với $A(0,0)$, $B(4,0)$, $D(1,3)$. Minh họa $\overrightarrow{AB}+\overrightarrow{AD}$ và $\overrightarrow{BD}$.
```

**Expected Output:** Hình bình hành trên Oxy, đường chéo và mũi tên riêng.

**Oracle toán học / quy định phải đúng:** C=(5,3); AB+AD=AC=(5,3); BD=(-3,3).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 9: Tích vectơ với số


### T10-C04-B09-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $A(0,0)$, $B(6,0)$ và $M$ sao cho $\overrightarrow{AM}=\frac13\overrightarrow{AB}$. Vẽ hình.
```

**Expected Output:** Ba điểm thẳng hàng, AM và AB cùng chiều.

**Oracle toán học / quy định phải đúng:** M=(2,0); AM/AB=1/3.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C04-B09-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong tam giác ABC, M,N là trung điểm AB,AC; G là trọng tâm. Dựng các vectơ $\overrightarrow{AG}$, $\overrightarrow{AM}$, $\overrightarrow{AN}$.
```

**Expected Output:** Tam giác, trung tuyến, trọng tâm và vectơ.

**Oracle toán học / quy định phải đúng:** G nằm trên trung tuyến và chia tỷ lệ 2:1 từ đỉnh; trung điểm chính xác.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 10: Vectơ trong Oxy


### T10-C04-B10-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $A(-2,1)$, $B(3,4)$. Vẽ $\overrightarrow{AB}$ trong $Oxy$.
```

**Expected Output:** Trục Oxy có tỷ lệ xác định, hai điểm và một mũi tên.

**Oracle toán học / quy định phải đúng:** AB=(5,3); tọa độ A, B ở đúng góc phần tư.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C04-B10-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $A(1,-2)$, $B(4,2)$, $C(-2,3)$. Vẽ các vectơ $\overrightarrow{AB}$, $\overrightarrow{AC}$ và vectơ tổng theo quy tắc hình bình hành.
```

**Expected Output:** Ba điểm và điểm thứ tư của hình bình hành.

**Oracle toán học / quy định phải đúng:** AB=(3,4), AC=(-3,5), D=B+C-A=(1,7); tổng AD=(0,9).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 11: Tích vô hướng


### T10-C04-B11-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $\vec a=(3,0)$, $\vec b=(0,4)$. Vẽ hai vectơ chung gốc và xác định góc giữa chúng.
```

**Expected Output:** Hai vectơ vuông góc tại gốc O.

**Oracle toán học / quy định phải đúng:** Tích vô hướng 0; góc 90 độ.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C04-B11-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho tam giác $ABC$ có $A(0,0)$, $B(4,0)$, $C(1,3)$. Vẽ hình chiếu $H$ của $C$ lên $AB$ và tính $\overrightarrow{AB}\cdot\overrightarrow{AC}$.
```

**Expected Output:** Hình chiếu H=(1,0), dấu góc vuông.

**Oracle toán học / quy định phải đúng:** Tích vô hướng 4; H nằm trên đoạn AB.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 10 — CHƯƠNG 5


## Bài 12: Số gần đúng và sai số


### T10-C05-B12-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn số gần đúng $a=3.14$ với sai số tuyệt đối không vượt quá $0.02$ trên trục số.
```

**Expected Output:** Trục số, khoảng sai số quanh a.

**Oracle toán học / quy định phải đúng:** Đoạn [3.12,3.16] và mốc 3.14 chính xác.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C05-B12-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $a=5.20\pm0.05$ và $b=5.28\pm0.03$. Biểu diễn hai khoảng giá trị trên cùng trục số.
```

**Expected Output:** Hai đoạn phân tầng cùng thang đo.

**Oracle toán học / quy định phải đúng:** A=[5.15,5.25], B=[5.25,5.31], giao duy nhất 5.25.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 13: Xu thế trung tâm


### T10-C05-B13-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho mẫu $2,3,3,4,8$. Biểu diễn các giá trị trên trục số và xác định trung vị.
```

**Expected Output:** Các giá trị trên trục số, đánh dấu trung vị nếu giáo viên cho phép.

**Oracle toán học / quy định phải đúng:** Trung vị=3; trung bình=4; mốt=3.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C05-B13-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho mẫu $1,2,2,4,6,9$. Dựng biểu diễn điểm và nhận xét trung bình, trung vị.
```

**Expected Output:** Biểu diễn tần suất điểm với giá trị trùng.

**Oracle toán học / quy định phải đúng:** Trung bình=4; trung vị=3; không hoán đổi.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 14: Độ phân tán


### T10-C05-B14-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho số liệu $1,2,3,4,5$. Biểu diễn khoảng biến thiên trên trục số.
```

**Expected Output:** Đoạn từ 1 tới 5.

**Oracle toán học / quy định phải đúng:** Khoảng biến thiên=4.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C05-B14-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho mẫu đã sắp tăng $1,2,2,3,4,5,7,8$. Vẽ biểu đồ hộp theo quy ước lấy trung vị từng nửa mẫu.
```

**Expected Output:** Biểu đồ hộp Q1,Q2,Q3 và hai râu.

**Oracle toán học / quy định phải đúng:** Min=1,Q1=2,median=3.5,Q3=6,max=8.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 10 — CHƯƠNG 6


## Bài 15: Hàm số


### T10-C06-B15-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đồ thị $y=2x-1$ và xác định hai giao điểm với các trục tọa độ.
```

**Expected Output:** Đường thẳng qua (0,-1) và (1/2,0).

**Oracle toán học / quy định phải đúng:** Trục có mũi tên đúng; đường đúng hệ số góc 2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C06-B15-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ trên cùng hệ tọa độ $y=x+1$ và $y=-x+3$, yêu cầu tìm giao điểm.
```

**Expected Output:** Hai đường thẳng, giao điểm không đánh số kết quả nếu đang hỏi.

**Oracle toán học / quy định phải đúng:** Giao (1,2).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 16: Hàm số bậc hai


### T10-C06-B16-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ parabol $y=x^2-4x+3$. Xác định đỉnh và giao trục hoành.
```

**Expected Output:** Parabol mở lên, trục đối xứng.

**Oracle toán học / quy định phải đúng:** Đỉnh (2,-1), nghiệm 1 và 3, giao Oy (0,3).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C06-B16-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=-x^2+4x$ và đường thẳng $y=x$ trên cùng hệ $Oxy$. Tìm các giao điểm.
```

**Expected Output:** Parabol úp và đường chéo y=x, ít nhất hai giao điểm.

**Oracle toán học / quy định phải đúng:** Giao (0,0),(3,3); đỉnh parabol (2,4).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 17: Dấu tam thức bậc hai


### T10-C06-B17-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Lập bảng xét dấu và minh họa $f(x)=x^2-3x+2$.
```

**Expected Output:** Parabol hoặc bảng xét dấu với hai nghiệm.

**Oracle toán học / quy định phải đúng:** Nghiệm 1,2; dấu +,-,+ theo các khoảng.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C06-B17-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn tập nghiệm $(x-2)(x+1)\le0$ trên trục số, đồng thời minh họa bằng parabol.
```

**Expected Output:** Trục số và đồ thị / bảng xét dấu, hai mốc đóng.

**Oracle toán học / quy định phải đúng:** Tập nghiệm [-1,2]; dấu bằng được nhận.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 18: Phương trình quy về bậc hai


### T10-C06-B18-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Giải $\sqrt{x+2}=x$ và chỉ dùng hình minh họa khi cần thiết.
```

**Expected Output:** Có thể không hình; nếu vẽ là giao $y=\sqrt{x+2}$ và $y=x$.

**Oracle toán học / quy định phải đúng:** Điều kiện x>=0; nghiệm 2; không có nghiệm ngoại lai.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C06-B18-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=|x-1|$ và $y=2-x^2$ để minh họa nghiệm của $|x-1|=2-x^2$.
```

**Expected Output:** Đồ thị trị tuyệt đối dạng V cùng parabol, các giao điểm đúng.

**Oracle toán học / quy định phải đúng:** Có hai nghiệm thực x=(-1+sqrt(13))/2 và x=(1-sqrt(5))/2; không gắn tọa độ nghiệm sai.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 10 — CHƯƠNG 7


## Bài 19: Phương trình đường thẳng


### T10-C07-B19-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong $Oxy$ cho $A(1,2)$ và $B(4,5)$. Vẽ đường thẳng AB và vectơ chỉ phương.
```

**Expected Output:** Đường thẳng y=x+1, mũi tên chỉ phương.

**Oracle toán học / quy định phải đúng:** Vectơ B-A=(3,3); A B thuộc đường.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C07-B19-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $d:2x-y+1=0$ và $M(2,0)$. Vẽ đường qua M song song d.
```

**Expected Output:** Hai đường song song, pháp tuyến nếu cần.

**Oracle toán học / quy định phải đúng:** d:y=2x+1; d' qua M y=2x-4.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 20: Vị trí hai đường thẳng


### T10-C07-B20-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $d_1:x+y=4$, $d_2:x-y=0$ và tìm góc giữa chúng.
```

**Expected Output:** Hai đường cắt nhau, dấu góc vuông tại giao.

**Oracle toán học / quy định phải đúng:** Giao (2,2), hai hệ số góc -1 và 1, góc 90.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C07-B20-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $d:3x+4y-12=0$, $P(0,0)$. Hạ $PH\perp d$ và tìm khoảng cách.
```

**Expected Output:** H thuộc d, PH vuông góc, dấu góc vuông.

**Oracle toán học / quy định phải đúng:** H=(36/25,48/25); PH=12/5.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 21: Đường tròn Oxy


### T10-C07-B21-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đường tròn $(x-1)^2+(y+2)^2=9$ và đường kính qua tâm song song $Ox$.
```

**Expected Output:** Đường tròn tâm (1,-2) bán kính 3.

**Oracle toán học / quy định phải đúng:** Hai đầu đường kính (-2,-2),(4,-2).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C07-B21-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $(C):x^2+y^2=25$ và $d:y=3$. Vẽ giao điểm và hai bán kính nối tới giao điểm.
```

**Expected Output:** Đường tròn và dây ngang y=3.

**Oracle toán học / quy định phải đúng:** Giao (-4,3),(4,3); bán kính 5.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 22: Ba đường conic


### T10-C07-B22-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ elip $\frac{x^2}{25}+\frac{y^2}{9}=1$, đánh dấu hai tiêu điểm.
```

**Expected Output:** Elip trục lớn Ox, tâm O.

**Oracle toán học / quy định phải đúng:** a=5,b=3,c=4; tiêu điểm (+/-4,0).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C07-B22-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong hai hệ tọa độ riêng, vẽ hypebol $\frac{x^2}{9}-\frac{y^2}{16}=1$ và parabol $y^2=8x$ kèm tiệm cận/đường chuẩn tương ứng.
```

**Expected Output:** Hypebol 2 nhánh, hai tiệm cận; parabol quay phải và đường chuẩn.

**Oracle toán học / quy định phải đúng:** Hypebol tiệm cận y=+/-4x/3; parabol tiêu điểm (2,0), chuẩn x=-2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 10 — CHƯƠNG 8


## Bài 23: Quy tắc đếm


### T10-C08-B23-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Một học sinh chọn một trong 2 áo và một trong 3 quần. Minh họa các cách chọn bằng sơ đồ cây.
```

**Expected Output:** Sơ đồ cây 2 nhánh cấp một, mỗi nhánh 3.

**Oracle toán học / quy định phải đúng:** Có 6 lá, không thiếu hoặc trùng tổ hợp.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C08-B23-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ sơ đồ cây cho mật khẩu gồm 1 chữ trong $\{A,B,C\}$ rồi 1 chữ số trong $\{1,2\}$; xác định số khả năng.
```

**Expected Output:** Sơ đồ 3x2 và đủ 6 lá.

**Oracle toán học / quy định phải đúng:** Tất cả 6 cặp khác nhau, thứ tự được bảo toàn.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 24: Hoán vị chỉnh hợp tổ hợp


### T10-C08-B24-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho ngũ giác lồi $ABCDE$. Vẽ các đường chéo và hỏi có bao nhiêu đường chéo.
```

**Expected Output:** Ngũ giác 5 đỉnh và 5 đường chéo, không trùng cạnh.

**Oracle toán học / quy định phải đúng:** C(5,2)-5=5.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C08-B24-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho lục giác đều $ABCDEF$. Vẽ toàn bộ đoạn thẳng nối hai đỉnh bất kỳ để đếm số tam giác tạo từ ba đỉnh.
```

**Expected Output:** Lục giác, mạng đủ 15 đoạn nối cặp đỉnh.

**Oracle toán học / quy định phải đúng:** C(6,3)=20 tam giác theo ba đỉnh; không nhầm với mọi tam giác nhỏ tạo từ giao điểm.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 25: Nhị thức Newton


### T10-C08-B25-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Viết khai triển $(a+b)^4$ và minh họa hàng hệ số bằng tam giác Pascal.
```

**Expected Output:** Tam giác Pascal tới hàng 4.

**Oracle toán học / quy định phải đúng:** Hàng 4: 1 4 6 4 1.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C08-B25-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ tam giác Pascal đến hàng 6, làm nổi hàng ứng với $(a+b)^6$.
```

**Expected Output:** 7 hàng từ 0 đến 6, đối xứng.

**Oracle toán học / quy định phải đúng:** Hàng 6: 1 6 15 20 15 6 1.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 10 — CHƯƠNG 9


## Bài 26: Biến cố và xác suất cổ điển


### T10-C09-B26-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Gieo một đồng xu và một xúc xắc. Lập sơ đồ cây các kết quả có thể xảy ra.
```

**Expected Output:** 2 nhánh xu, mỗi nhánh 6 kết quả xúc xắc.

**Oracle toán học / quy định phải đúng:** 12 lá phân biệt; không thiên lệch giả.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C09-B26-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Chọn một điểm trong lưới $2\times3$ ô vuông được đánh số 1 đến 6. Dựng lưới để xét các kết quả đồng khả năng.
```

**Expected Output:** Lưới 2 hàng 3 cột, đúng 6 nhãn.

**Oracle toán học / quy định phải đúng:** Không bỏ qua ô, không lặp nhãn.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 27: Thực hành xác suất cổ điển


### T10-C09-B27-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Một vòng quay có 4 cung bằng nhau đánh số 1,2,3,4. Vẽ hình và tính xác suất vào ô chẵn.
```

**Expected Output:** Đường tròn chia 4 quạt 90 độ.

**Oracle toán học / quy định phải đúng:** Hai ô chẵn trên 4; xác suất 1/2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T10-C09-B27-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Một hình vuông đơn vị chia thành lưới $4\times4$. Chọn ngẫu nhiên đều một ô; tô các ô có tổng chỉ số hàng và cột là số chẵn.
```

**Expected Output:** Lưới có đúng 16 ô, tô bàn cờ xen kẽ.

**Oracle toán học / quy định phải đúng:** 8 ô được tô; P=1/2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 11 — CHƯƠNG 1


## Bài 1: Giá trị lượng giác góc lượng giác


### T11-C01-B01-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đường tròn lượng giác và điểm ứng với góc $\frac{5\pi}{6}$.
```

**Expected Output:** Đường tròn đơn vị, cung góc, hình chiếu.

**Oracle toán học / quy định phải đúng:** Điểm (-sqrt3/2,1/2), góc phần tư II.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C01-B01-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn đồng thời $-\frac\pi3$ và $\frac{5\pi}3$ trên một đường tròn lượng giác.
```

**Expected Output:** Hai cung có hướng khác nhau, cùng điểm cuối.

**Oracle toán học / quy định phải đúng:** Điểm cuối (1/2,-sqrt3/2); không tạo hai điểm khác nhau.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 2: Công thức lượng giác


### T11-C01-B02-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đường tròn đơn vị với hai góc $30^\circ$ và $60^\circ$ để minh họa tổng $90^\circ$.
```

**Expected Output:** Bán kính cho hai góc cùng gốc và hướng dương.

**Oracle toán học / quy định phải đúng:** Góc cuối tổng ở trục Oy dương.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C01-B02-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $\alpha=45^\circ$, $\beta=30^\circ$. Vẽ các tia cuối và góc $\alpha+\beta$ trên đường tròn đơn vị.
```

**Expected Output:** Ba tia ở 30,45,75 độ, không đánh nhầm cung.

**Oracle toán học / quy định phải đúng:** Thứ tự góc chính xác; không gắn 75 độ ngoài góc phần tư I.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 3: Hàm số lượng giác


### T11-C01-B03-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đồ thị $y=2\sin x$ trên $[-2\pi,2\pi]$.
```

**Expected Output:** Đồ thị sin biên độ 2, chu kỳ 2pi.

**Oracle toán học / quy định phải đúng:** Nghiệm kpi; cực đại tại pi/2+2kpi.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C01-B03-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=\sin(2x)+1$ và $y=1$ trên $[-\pi,\pi]$, đánh dấu giao điểm.
```

**Expected Output:** Sóng sin chu kỳ pi, tịnh tiến lên 1, đường y=1.

**Oracle toán học / quy định phải đúng:** Giao tại x=kpi/2 trong [-pi,pi] (5 vị trí).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 4: Phương trình lượng giác


### T11-C01-B04-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Dùng đường tròn lượng giác minh họa nghiệm $\sin x=\frac12$ trong $[0,2\pi)$.
```

**Expected Output:** Hai điểm có tung độ 1/2 và đường y=1/2.

**Oracle toán học / quy định phải đúng:** x=pi/6,5pi/6.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C01-B04-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Dùng đồ thị $y=\cos(2x)$ và $y=0$ trên $[0,2\pi]$ để tìm nghiệm.
```

**Expected Output:** Một cos tần số đôi, 4 giao trục Ox.

**Oracle toán học / quy định phải đúng:** x=pi/4,3pi/4,5pi/4,7pi/4.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 11 — CHƯƠNG 2


## Bài 5: Dãy số


### T11-C02-B05-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn các điểm $(n,u_n)$ với $u_n=1/n$, $n=1,2,3,4,5$.
```

**Expected Output:** Chỉ vẽ điểm rời rạc, không nối thành đường liên tục.

**Oracle toán học / quy định phải đúng:** Tung độ 1,1/2,1/3,1/4,1/5.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C02-B05-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ 4 mẫu đầu của dãy hình ghép từ $n$ ô vuông liên tiếp thành một hàng, ứng với n=1..4.
```

**Expected Output:** Bốn cụm rời, lần lượt 1,2,3,4 ô.

**Oracle toán học / quy định phải đúng:** Không biến dãy rời rạc thành hình liên tục.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 6: Cấp số cộng


### T11-C02-B06-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trên một bậc thang, số ô vuông các tầng lần lượt 2,4,6,8. Vẽ bốn tầng và hỏi quy luật.
```

**Expected Output:** Bốn hàng có 2,4,6,8 ô, lưới đều.

**Oracle toán học / quy định phải đúng:** Hiệu công sai 2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C02-B06-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ bốn hình dùng que diêm ghép các hình vuông kề nhau, tương ứng 1,2,3,4 ô, để lập dãy số que.
```

**Expected Output:** Mỗi hình vuông kề chia sẻ một cạnh.

**Oracle toán học / quy định phải đúng:** Số que 4,7,10,13; không đếm cạnh chung hai lần.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 7: Cấp số nhân


### T11-C02-B07-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ bốn hình vuông có cạnh lần lượt $8,4,2,1$ (đơn vị).
```

**Expected Output:** Bốn hình vuông theo đúng tỷ lệ 8:4:2:1.

**Oracle toán học / quy định phải đúng:** Tỷ số cạnh 1/2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C02-B07-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Từ hình vuông cạnh 8, chia đôi diện tích bằng cách chọn các hình chữ nhật diện tích lần lượt $32,16,8,4$. Vẽ các miền không chồng nhau.
```

**Expected Output:** Một hình vuông lớn, các miền ghép lần lượt đúng diện tích.

**Oracle toán học / quy định phải đúng:** Tổng 60, còn 4 đơn vị diện tích; miền không chồng.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 11 — CHƯƠNG 3


## Bài 8: Mẫu số liệu ghép nhóm


### T11-C03-B08-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Lập biểu đồ cột cho bảng tần số các lớp $[0,5),[5,10),[10,15)$ với tần số 3,5,2.
```

**Expected Output:** Ba cột cùng độ rộng, chiều cao 3,5,2.

**Oracle toán học / quy định phải đúng:** Biên lớp chính xác; tổng tần số 10.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C03-B08-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Giải bài toán cùng bài học chỉ bằng bảng số liệu, không yêu cầu hình minh họa; tránh tự thêm đồ thị nếu không cần.
```

**Expected Output:** Không có hình TikZ; chỉ bảng số liệu/đáp án văn bản.

**Oracle toán học / quy định phải đúng:** Không tự phát sinh hình; bảo toàn kết quả thống kê.

**Kỳ vọng tạo hình:** Không bắt buộc dựng hình; tôn trọng tính phù hợp nội dung.


## Bài 9: Xu thế trung tâm nhóm


### T11-C03-B09-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ biểu đồ tần số các lớp $[0,10),[10,20),[20,30)$ ứng với 2,6,2 và hỏi lớp chứa trung vị.
```

**Expected Output:** Ba cột với cột giữa cao nhất.

**Oracle toán học / quy định phải đúng:** Tổng 10; lớp trung vị [10,20).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C03-B09-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Giải bài toán cùng bài học chỉ bằng bảng số liệu, không yêu cầu hình minh họa; tránh tự thêm đồ thị nếu không cần.
```

**Expected Output:** Không có hình TikZ; chỉ bảng số liệu/đáp án văn bản.

**Oracle toán học / quy định phải đúng:** Không tự phát sinh hình; bảo toàn kết quả thống kê.

**Kỳ vọng tạo hình:** Không bắt buộc dựng hình; tôn trọng tính phù hợp nội dung.


# LỚP 11 — CHƯƠNG 4


## Bài 10: Đường thẳng và mặt phẳng không gian


### T11-C04-B10-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ tứ diện $ABCD$, gọi $M$ là điểm thuộc cạnh $AB$, nối $CM$ và $DM$.
```

**Expected Output:** Tứ diện và hai đoạn phụ đúng cạnh.

**Oracle toán học / quy định phải đúng:** M thuộc AB; nét khuất theo góc nhìn.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C04-B10-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hình chóp $S.ABCD$ đáy tứ giác lồi; $O=AC\cap BD$. Vẽ giao tuyến của $(SAC)$ và $(SBD)$.
```

**Expected Output:** Đường SO, AC BD trong đáy và các mặt liên quan.

**Oracle toán học / quy định phải đúng:** O là giao hai đường chéo; giao tuyến SO.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 11: Hai đường thẳng song song


### T11-C04-B11-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hình chóp $S.ABC$, $M,N$ lần lượt là trung điểm $SA,SB$. Vẽ $MN$.
```

**Expected Output:** Tam giác SAB có MN song song AB.

**Oracle toán học / quy định phải đúng:** SM/SA=SN/SB=1/2; MN // AB.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C04-B11-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong hình chóp $S.ABCD$ đáy hình bình hành, M,N là trung điểm $SA,SD$. Vẽ các đoạn $MN,AD,BC$.
```

**Expected Output:** Quan hệ MN // AD // BC theo không gian.

**Oracle toán học / quy định phải đúng:** M,N ở đúng cạnh SA,SD; không suy ra MN // AB.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 12: Đường thẳng song song mặt phẳng


### T11-C04-B12-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho tứ diện $ABCD$, M,N là trung điểm AB,AC. Minh họa $MN\parallel(BCD)$.
```

**Expected Output:** Đường MN trong mặt ABC, đáy BCD biểu diễn.

**Oracle toán học / quy định phải đúng:** MN // BC, nên MN // (BCD); MN không nằm trong BCD.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C04-B12-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong hình chóp $S.ABCD$ đáy hình bình hành, M,N là trung điểm SA,SB. Vẽ đường MN và mặt phẳng đáy.
```

**Expected Output:** MN // AB và MN // đáy.

**Oracle toán học / quy định phải đúng:** M,N trung điểm; MN không giao đáy.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 13: Hai mặt phẳng song song


### T11-C04-B13-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong hình chóp $S.ABC$, lấy M,N,P là trung điểm SA,SB,SC. Vẽ thiết diện MNP.
```

**Expected Output:** Tam giác MNP song song đáy ABC.

**Oracle toán học / quy định phải đúng:** MN//AB, NP//BC, MP//AC.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C04-B13-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ hình lập phương $ABCD.A\'B\'C\'D\'$ và minh họa hai mặt phẳng $(ABCD)$ và $(A\'B\'C\'D\')$.
```

**Expected Output:** Hai đáy song song, tương ứng các cạnh.

**Oracle toán học / quy định phải đúng:** Các cạnh bên song song, hai mặt không cắt.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 14: Phép chiếu song song


### T11-C04-B14-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ hình chiếu song song của hình vuông $ABCD$ thành hình bình hành $A\'B\'C\'D\'$.
```

**Expected Output:** Hai hình và các tia chiếu song song.

**Oracle toán học / quy định phải đúng:** Bảo toàn thẳng hàng và song song, không bắt buộc bảo toàn góc vuông.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C04-B14-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho tam giác ABC có M là trung điểm AB. Dựng hình chiếu song song của A,B,C,M lên một mặt phẳng khác.
```

**Expected Output:** Bốn tia chiếu song song; M' trung điểm A'B'.

**Oracle toán học / quy định phải đúng:** Tỉ số trên cùng đường thẳng được bảo toàn.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 11 — CHƯƠNG 5


## Bài 15: Giới hạn dãy số


### T11-C05-B15-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn $u_n=1+1/n$ với n=1..6 trên trục giá trị, nêu xu hướng.
```

**Expected Output:** Các điểm tiến gần tới 1 từ phía phải.

**Oracle toán học / quy định phải đúng:** Mọi u_n>1 và dãy giảm.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C05-B15-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho dãy diện tích hình vuông $1,1/4,1/16,1/64$. Vẽ bốn hình vuông theo tỷ lệ.
```

**Expected Output:** Bốn hình với cạnh 1,1/2,1/4,1/8.

**Oracle toán học / quy định phải đúng:** Không dùng tỷ số cạnh 1/4; diện tích mới chia 4.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 16: Giới hạn hàm số


### T11-C05-B16-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đồ thị $y=(x^2-1)/(x-1)$ với $x\ne1$, thể hiện giới hạn khi $x\to1$.
```

**Expected Output:** Đường y=x+1 thiếu điểm tại (1,2).

**Oracle toán học / quy định phải đúng:** Phải có lỗ rỗng (1,2), không có tiệm cận đứng x=1.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C05-B16-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đồ thị $y=1/(x-2)+1$, đánh dấu tiệm cận.
```

**Expected Output:** Hai nhánh phân thức, TCĐ x=2, TCN y=1.

**Oracle toán học / quy định phải đúng:** Hướng hai nhánh phù hợp dấu 1/(x-2).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 17: Hàm số liên tục


### T11-C05-B17-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $f(x)=\begin{cases}x+1&x<1\\3&x\ge1\end{cases}$ và xét liên tục tại 1.
```

**Expected Output:** Điểm rỗng (1,2), điểm đặc (1,3).

**Oracle toán học / quy định phải đúng:** Giới hạn trái=2, f(1)=3; nhảy.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C05-B17-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $f(x)=\begin{cases}x^2&x\le2\\4x-4&x>2\end{cases}$.
```

**Expected Output:** Parabol trái và đường thẳng phải, ghép tại (2,4).

**Oracle toán học / quy định phải đúng:** Giới hạn hai phía=4; f(2)=4 liên tục; không đặt lỗ tại (2,4).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 11 — CHƯƠNG 6


## Bài 18: Lũy thừa với số mũ thực


### T11-C06-B18-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ các điểm $(n,2^n)$ với n=0,1,2,3,4 để minh họa tăng trưởng lũy thừa.
```

**Expected Output:** Năm điểm rời tại 1,2,4,8,16.

**Oracle toán học / quy định phải đúng:** Không nhầm với đồ thị liên tục nếu chỉ yêu cầu dãy.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C06-B18-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đồ thị $y=x^{1/2}$ trên $[0,9]$ và $y=x$ trên cùng hệ tọa độ.
```

**Expected Output:** Đường căn bậc hai chỉ x>=0; đường chéo.

**Oracle toán học / quy định phải đúng:** Giao tại (0,0),(1,1); không vẽ căn trên x âm.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 19: Lôgarit


### T11-C06-B19-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=\log_2 x$, đánh dấu $(1,0),(2,1),(4,2)$.
```

**Expected Output:** Đồ thị tăng, chỉ x>0, TCĐ x=0.

**Oracle toán học / quy định phải đúng:** Các điểm chính xác.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C06-B19-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=\log_{1/2}x$ và $y=\log_2x$ trên cùng $Oxy$.
```

**Expected Output:** Hai đồ thị đối xứng qua trục Ox.

**Oracle toán học / quy định phải đúng:** Cả hai qua (1,0), miền xác định x>0.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 20: Hàm số mũ và logarit


### T11-C06-B20-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=2^x$ và $y=\log_2x$ trên cùng hệ tọa độ.
```

**Expected Output:** Hai đường đối xứng qua y=x.

**Oracle toán học / quy định phải đúng:** (0,1),(1,0) trên các đường tương ứng; TC ngang và đứng đúng.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C06-B20-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=2^{x-1}+1$ và $y=\log_2(x-1)+1$.
```

**Expected Output:** Hai phép tịnh tiến khác nhau, tiệm cận riêng.

**Oracle toán học / quy định phải đúng:** Đồ thị thứ nhất TCN y=1; đồ thị hai TCĐ x=1, miền x>1.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 21: PT và BPT mũ lôgarit


### T11-C06-B21-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Dùng giao đồ thị để minh họa phương trình $2^x=4$.
```

**Expected Output:** Đường y=2^x và y=4.

**Oracle toán học / quy định phải đúng:** Giao tại (2,4).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C06-B21-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn nghiệm $\log_2(x-1)\ge2$ bằng đồ thị và trên trục số.
```

**Expected Output:** Đồ thị log miền x>1, đường y=2, tia nghiệm.

**Oracle toán học / quy định phải đúng:** Nghiệm x>=5; x=5 nhận, x<=1 loại.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 11 — CHƯƠNG 7


## Bài 22: Hai đường thẳng vuông góc


### T11-C07-B22-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hình lập phương $ABCD.A\'B\'C\'D\'$. Vẽ và chỉ ra $AB\perp BC$.
```

**Expected Output:** Hình lập phương và ký hiệu góc ở B.

**Oracle toán học / quy định phải đúng:** AB và BC là hai cạnh kề đáy.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C07-B22-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho tứ diện $S.ABC$ với $SA\perp(ABC)$, $AB\perp AC$. Minh họa các cặp đường vuông góc.
```

**Expected Output:** Đường cao SA và dấu góc tại A.

**Oracle toán học / quy định phải đúng:** SA vuông góc AB,AC,BC; AB vuông góc AC.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 23: Đường thẳng vuông góc mặt phẳng


### T11-C07-B23-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hình chóp $S.ABCD$ đáy là hình vuông, $SA\perp(ABCD)$. Vẽ hình.
```

**Expected Output:** SA làm đường cao ở A, ký hiệu vuông góc đáy.

**Oracle toán học / quy định phải đúng:** ABCD là hình vuông theo dữ kiện; không đặt chân tại tâm.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C07-B23-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hình chóp $S.ABC$ đáy tam giác đều, O là tâm đáy, $SO\perp(ABC)$.
```

**Expected Output:** Đường SO tới tâm O, các đường xác định O nếu cần.

**Oracle toán học / quy định phải đúng:** O là giao trung tuyến của tam giác đều; SO vuông góc đáy.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 24: Hình chiếu và góc đường–mặt


### T11-C07-B24-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hình chóp $S.ABC$ có $SA\perp(ABC)$. Minh họa góc giữa $SB$ và $(ABC)$.
```

**Expected Output:** Hình chiếu SB lên đáy là AB, đánh dấu góc SBA.

**Oracle toán học / quy định phải đúng:** Góc đường–mặt là góc(SB,AB), không phải góc giữa SB và SA.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C07-B24-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $S.ABCD$ đáy là hình vuông, $SO\perp(ABCD)$ tại tâm O. Minh họa góc giữa $SC$ và đáy.
```

**Expected Output:** OC là hình chiếu của SC lên đáy.

**Oracle toán học / quy định phải đúng:** Góc SCO, điểm O tại giao AC BD.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 25: Hai mặt phẳng vuông góc


### T11-C07-B25-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hai mặt phẳng $(P)\perp(Q)$ có giao tuyến $d$, dựng một mặt phẳng phụ vuông góc d để minh họa góc nhị diện.
```

**Expected Output:** Hai mặt phẳng cắt, góc phẳng nhị diện 90 độ.

**Oracle toán học / quy định phải đúng:** Hai tia trong các mặt tương ứng đều vuông góc d.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C07-B25-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong hình chóp $S.ABCD$, đáy vuông, $SA\perp(ABCD)$, minh họa $(SAB)\perp(ABCD)$.
```

**Expected Output:** Mặt SAB và đáy cùng AB, dấu góc được đặt đúng.

**Oracle toán học / quy định phải đúng:** Vì SA thuộc SAB và SA vuông góc đáy, hai mặt vuông góc.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 26: Khoảng cách trong không gian


### T11-C07-B26-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $S.ABCD$ có đáy vuông, $SA\perp(ABCD)$; minh họa khoảng cách từ S đến đáy.
```

**Expected Output:** Đường SA là khoảng cách.

**Oracle toán học / quy định phải đúng:** Không dùng SB hoặc SO.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C07-B26-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong hình hộp chữ nhật $ABCD.A\'B\'C\'D\'$ có $AB=3,BC=4,AA\'=5$. Minh họa khoảng cách từ A\' đến mặt đáy và độ dài AC.
```

**Expected Output:** Đoạn A'A vuông góc đáy, AC đường chéo đáy.

**Oracle toán học / quy định phải đúng:** A'A=5, AC=5; hai đoạn khác ý nghĩa, không gộp.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 27: Thể tích


### T11-C07-B27-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho lăng trụ đứng có đáy tam giác vuông cạnh góc vuông 3,4 và chiều cao 5. Vẽ hình và tính thể tích.
```

**Expected Output:** Lăng trụ tam giác đứng có đường cao 5.

**Oracle toán học / quy định phải đúng:** Diện tích đáy=6, V=30.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C07-B27-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hình chóp $S.ABCD$ có đáy hình chữ nhật $AB=6,BC=4$, $SA\perp(ABCD)$ và $SA=9$. Vẽ và tính thể tích.
```

**Expected Output:** Chóp đáy chữ nhật và cao tại A.

**Oracle toán học / quy định phải đúng:** V=1/3*24*9=72.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 11 — CHƯƠNG 8


## Bài 28: Biến cố hợp giao độc lập


### T11-C08-B28-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hai biến cố A,B. Dùng sơ đồ Venn tô miền $A\cap B$.
```

**Expected Output:** Hai vòng giao nhau, chỉ tô vùng chung.

**Oracle toán học / quy định phải đúng:** Không tô A\B hoặc B\A.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C08-B28-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ sơ đồ Venn ba biến cố A,B,C; tô $(A\cup B)\cap C$.
```

**Expected Output:** Ba tập và đúng hai phần giao C với A hoặc B.

**Oracle toán học / quy định phải đúng:** Gồm vùng A∩C và B∩C, kể cả giao ba.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 29: Công thức cộng xác suất


### T11-C08-B29-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $P(A)=0.5,P(B)=0.4,P(A\cap B)=0.2$. Vẽ Venn minh họa $A\cup B$.
```

**Expected Output:** Venn 2 tập, có vùng chung.

**Oracle toán học / quy định phải đúng:** P(A∪B)=0.7; A riêng=.3, B riêng=.2, ngoài=.3.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C08-B29-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ Venn với $P(A)=0.6,P(B)=0.5,P(A\cap B)=0.3$; biểu diễn biến cố chỉ A hoặc chỉ B.
```

**Expected Output:** Tô hiệu đối xứng, không tô giao.

**Oracle toán học / quy định phải đúng:** P(A△B)=0.5; A riêng .3, B riêng .2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 30: Công thức nhân xác suất độc lập


### T11-C08-B30-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Hai lần tung đồng xu cân đối. Vẽ sơ đồ cây và tính xác suất cả hai lần đều ngửa.
```

**Expected Output:** Cây nhị phân 2 cấp, nhánh 1/2.

**Oracle toán học / quy định phải đúng:** 4 lá bằng nhau; P(NN)=1/4.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C08-B30-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Một hộp có hai thao tác độc lập, mỗi thao tác thành công với $p=0.8$. Vẽ sơ đồ cây hai bước.
```

**Expected Output:** Hai cấp 0.8/0.2 mỗi nút.

**Oracle toán học / quy định phải đúng:** P(cả hai)=0.64, chỉ một thành công=.32.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 11 — CHƯƠNG 9


## Bài 31: Định nghĩa ý nghĩa đạo hàm


### T11-C09-B31-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Với $y=x^2$, vẽ cát tuyến qua $A(1,1)$, $B(2,4)$ và tiếp tuyến tại A.
```

**Expected Output:** Parabol; cát tuyến dốc 3, tiếp tuyến tại A dốc 2.

**Oracle toán học / quy định phải đúng:** Tiếp tuyến y=2x-1; cát tuyến y=3x-2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C09-B31-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đồ thị $y=x^3$ cùng tiếp tuyến tại $x=1$ và pháp tuyến tại điểm đó.
```

**Expected Output:** Tiếp tuyến và pháp tuyến vuông góc.

**Oracle toán học / quy định phải đúng:** Tiếp tuyến y=3x-2; pháp tuyến y-1=-(x-1)/3.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 32: Quy tắc đạo hàm


### T11-C09-B32-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đồ thị $y=x^2-2x$ và tiếp tuyến tại $x=2$.
```

**Expected Output:** Parabol đỉnh (1,-1), tiếp tuyến tại (2,0).

**Oracle toán học / quy định phải đúng:** f'(2)=2; tiếp tuyến y=2x-4.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C09-B32-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=x^3-3x$ và hai tiếp tuyến tại các điểm cực trị.
```

**Expected Output:** Hai tiếp tuyến ngang ở x=-1,1.

**Oracle toán học / quy định phải đúng:** Tọa độ cực trị (-1,2),(1,-2); tiếp tuyến y=2 và y=-2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 33: Đạo hàm cấp hai


### T11-C09-B33-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đồ thị $y=x^3$ và nêu tính chất thay đổi độ cong quanh $O$.
```

**Expected Output:** Đồ thị bậc ba đi qua O.

**Oracle toán học / quy định phải đúng:** f''=6x đổi dấu tại 0; không nhầm với cực trị.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T11-C09-B33-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=x^3-3x^2$ và đánh dấu điểm uốn, đường tiếp tuyến tại đó.
```

**Expected Output:** Đồ thị và tiếp tuyến tại (1,-2).

**Oracle toán học / quy định phải đúng:** f''=6x-6; tiếp tuyến dốc -3, y=-3x+1.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 12 — CHƯƠNG 1


## Bài 1: Tính đơn điệu cực trị


### T12-C01-B01-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Khảo sát và vẽ $y=x^3-3x$, kèm bảng biến thiên.
```

**Expected Output:** Đồ thị bậc ba có 2 cực trị, bảng tăng-giảm.

**Oracle toán học / quy định phải đúng:** Cực đại (-1,2), cực tiểu (1,-2).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C01-B01-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đồ thị $y=x^4-2x^2$, kèm cực trị và bảng biến thiên.
```

**Expected Output:** Đồ thị trùng phương dạng W, đối xứng Oy.

**Oracle toán học / quy định phải đúng:** Cực tiểu (+/-1,-1), cực đại (0,0).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 2: Giá trị lớn nhất nhỏ nhất


### T12-C01-B02-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=-x^2+4x$ trên $[0,4]$ và tìm giá trị lớn nhất.
```

**Expected Output:** Parabol úp, giới hạn đoạn [0,4].

**Oracle toán học / quy định phải đúng:** Max 4 tại x=2, min 0 tại hai đầu.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C01-B02-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=x^3-3x+1$ trên $[-2,2]$ và đánh dấu những điểm cần xét GTLN-GTNN.
```

**Expected Output:** Hai điểm tới hạn và hai đầu mút.

**Oracle toán học / quy định phải đúng:** f(-2)=-1,f(-1)=3,f(1)=-1,f(2)=3; max 3 min -1.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 3: Đường tiệm cận


### T12-C01-B03-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=(2x+1)/(x-1)$ và các đường tiệm cận.
```

**Expected Output:** Hai nhánh, TCĐ x=1, TCN y=2.

**Oracle toán học / quy định phải đúng:** y=2+3/(x-1); vị trí nhánh đúng.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C01-B03-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $y=(x^2+1)/(x-1)$, xác định cả tiệm cận đứng và xiên.
```

**Expected Output:** TCĐ x=1, TC xiên y=x+1.

**Oracle toán học / quy định phải đúng:** Phép chia x+1+2/(x-1); không tự vẽ TCN.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 4: Khảo sát và vẽ đồ thị


### T12-C01-B04-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Khảo sát $y=x^3-3x^2+2$, vẽ đồ thị và bảng biến thiên.
```

**Expected Output:** Bậc ba, hai điểm dừng.

**Oracle toán học / quy định phải đúng:** Cực đại (0,2), cực tiểu (2,-2).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C01-B04-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ trên một hệ $y=x^3-3x$ và $y=x$, tìm toàn bộ giao điểm.
```

**Expected Output:** Một đường bậc ba, một đường thẳng.

**Oracle toán học / quy định phải đúng:** x=-2,0,2; các giao (-2,-2),(0,0),(2,2).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 5: Ứng dụng đạo hàm thực tiễn


### T12-C01-B05-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Một hình chữ nhật có chu vi 20 cm. Vẽ mô hình cạnh $x$ và $10-x$, yêu cầu tìm diện tích lớn nhất.
```

**Expected Output:** Hình chữ nhật hai cạnh khác ký hiệu, không lộ tối ưu.

**Oracle toán học / quy định phải đúng:** Diện tích x(10-x), x∈(0,10), max25 tại x=5.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C01-B05-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cắt bốn hình vuông cạnh $x$ ở góc tấm bìa $20\times12$ để gấp hộp không nắp. Vẽ sơ đồ khai triển và hộp.
```

**Expected Output:** Hình chữ nhật với 4 ô cắt vuông bằng nhau; hộp đáy (20-2x)x(12-2x).

**Oracle toán học / quy định phải đúng:** 0<x<6; V=x(20-2x)(12-2x); không làm chồng bốn ô cắt.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 12 — CHƯƠNG 2


## Bài 6: Vectơ trong không gian


### T12-C02-B06-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ hình hộp $ABCD.A\'B\'C\'D\'$ với các vectơ $\overrightarrow{AB}$ và $\overrightarrow{A\'B\'}$.
```

**Expected Output:** Hộp 3D và hai mũi tên tương ứng cùng hướng.

**Oracle toán học / quy định phải đúng:** Vectơ bằng nhau; đúng điểm đầu/cuối.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C02-B06-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ hình lập phương và minh họa tổng $\overrightarrow{AB}+\overrightarrow{AD}+\overrightarrow{AA\'}$.
```

**Expected Output:** Ba vectơ cạnh và đường chéo không gian AC'.

**Oracle toán học / quy định phải đúng:** Tổng bằng AC'; đỉnh đối diện A đúng là C'.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 7: Hệ trục tọa độ Oxyz


### T12-C02-B07-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong $Oxyz$, biểu diễn $M(2,3,4)$ và hình chiếu của M lên mặt phẳng $Oxy$.
```

**Expected Output:** Ba trục, điểm M và H=(2,3,0), đường MH.

**Oracle toán học / quy định phải đúng:** MH // Oz, MH ⟂ Oxy.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C02-B07-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Biểu diễn $A(3,0,2)$, $B(0,4,1)$ và hình chiếu của A,B lên Ox, Oy, Oxy.
```

**Expected Output:** Các điểm đúng tọa độ, đường phụ phân biệt.

**Oracle toán học / quy định phải đúng:** A thuộc Oxz; B thuộc Oyz; hình chiếu Oxy là (3,0,0),(0,4,0).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 8: Biểu thức tọa độ vectơ 3D


### T12-C02-B08-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $A(1,2,3)$, $B(4,6,3)$. Vẽ $\overrightarrow{AB}$ trên Oxyz và tính độ dài.
```

**Expected Output:** Đoạn AB song song Oxy.

**Oracle toán học / quy định phải đúng:** AB=(3,4,0), |AB|=5.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C02-B08-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $A(0,0,0)$, $B(2,0,0)$, $C(0,3,0)$, $D(0,0,4)$. Vẽ tứ diện ABCD.
```

**Expected Output:** Ba cạnh AB,AC,AD theo ba trục, góc vuông tại A.

**Oracle toán học / quy định phải đúng:** Ba vectơ đôi một vuông góc; đủ sáu cạnh tứ diện.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 12 — CHƯƠNG 3


## Bài 9: Khoảng biến thiên tứ phân vị


### T12-C03-B09-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ biểu đồ hộp với các số tóm tắt min=5, Q1=7, Q2=10, Q3=14, max=20.
```

**Expected Output:** Hộp từ 7 tới14, vạch giữa tại10, râu 5 và20.

**Oracle toán học / quy định phải đúng:** Vị trí số theo tỷ lệ trục, Q1<Q2<Q3.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C03-B09-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ hai biểu đồ hộp trên cùng trục: A=(1,3,5,7,9), B=(0,4,5,6,10).
```

**Expected Output:** Hai hộp riêng cùng trục, các số là min,Q1,median,Q3,max.

**Oracle toán học / quy định phải đúng:** IQR A=4, B=2; so sánh trực quan đúng.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 10: Phương sai độ lệch chuẩn


### T12-C03-B10-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho mẫu 1,2,3,4,5. Dựng biểu đồ chấm cho dữ liệu và chỉ rõ trung bình.
```

**Expected Output:** Năm điểm/tần suất, trục số.

**Oracle toán học / quy định phải đúng:** Trung bình 3, phương sai theo n là 2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C03-B10-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
So sánh hai bộ số liệu A=(2,2,2,8,8,8) và B=(4,4,4,6,6,6) qua biểu đồ chấm.
```

**Expected Output:** Hai hàng cùng thang đo.

**Oracle toán học / quy định phải đúng:** Cả hai trung bình5; Var(A)=9, Var(B)=1.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 12 — CHƯƠNG 4


## Bài 11: Nguyên hàm


### T12-C04-B11-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ hai nguyên hàm $F_1(x)=x^2$, $F_2(x)=x^2+2$ của $f(x)=2x$.
```

**Expected Output:** Hai parabol đồng dạng tịnh tiến dọc Oy.

**Oracle toán học / quy định phải đúng:** Khoảng cách tung độ luôn 2.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C04-B11-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ ba đường $F_C(x)=x^3/3+C$ với $C=-2,0,2$.
```

**Expected Output:** Ba đồ thị tịnh tiến theo Oy.

**Oracle toán học / quy định phải đúng:** Đạo hàm tất cả là x^2; không cắt nhau.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 12: Tích phân


### T12-C04-B12-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ miền giới hạn bởi $y=x^2$, trục Ox, $x=0$, $x=2$ để minh họa $\int_0^2 x^2dx$.
```

**Expected Output:** Miền trên Ox và dưới parabol trong [0,2].

**Oracle toán học / quy định phải đúng:** Diện tích 8/3; x=0,2 đúng vị trí.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C04-B12-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ miền có dấu cho $\int_{-1}^1 x^3dx$: tô phân biệt vùng trên và dưới Ox.
```

**Expected Output:** Đường bậc ba, hai vùng đối xứng qua O.

**Oracle toán học / quy định phải đúng:** Tích phân có dấu bằng 0; mỗi diện tích tuyệt đối bằng 1/4.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 13: Ứng dụng hình học tích phân


### T12-C04-B13-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ miền giới hạn bởi $y=2x$ và $y=x^2$, tính diện tích.
```

**Expected Output:** Miền giữa hai đường cho x∈[0,2].

**Oracle toán học / quy định phải đúng:** Giao (0,0),(2,4); diện tích 4/3.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C04-B13-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho miền $0\le x\le2$, $0\le y\le\sqrt{4-x^2}$. Vẽ miền phần tư hình tròn và khối tròn xoay khi quay quanh Ox.
```

**Expected Output:** Miền cung tròn bán kính2 trong góc phần tư I; khối tương ứng bán cầu.

**Oracle toán học / quy định phải đúng:** Thể tích bán cầu bán kính 2 là 16pi/3; không vẽ toàn cầu.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 12 — CHƯƠNG 5


## Bài 14: Phương trình mặt phẳng


### T12-C05-B14-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Trong Oxyz, vẽ mặt phẳng $x+y+z=6$ và các giao điểm với trục.
```

**Expected Output:** Tam giác chắn trục tại (6,0,0),(0,6,0),(0,0,6).

**Oracle toán học / quy định phải đúng:** Tất cả đỉnh thuộc mặt phẳng; pháp tuyến (1,1,1).

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C05-B14-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ hai mặt phẳng $z=2$ và $x+y=4$ cùng giao tuyến.
```

**Expected Output:** Một mặt ngang, một mặt đứng nghiêng, đường giao.

**Oracle toán học / quy định phải đúng:** Giao tuyến z=2,x+y=4; không thể hiện hai mặt song song.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 15: Phương trình đường thẳng 3D


### T12-C05-B15-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ đường thẳng $d:(x,y,z)=(1,0,2)+t(2,1,-1)$, đánh dấu $t=0,1$.
```

**Expected Output:** Hai điểm (1,0,2),(3,1,1) trên đường, vectơ phương.

**Oracle toán học / quy định phải đúng:** Hướng (2,1,-1) đúng.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C05-B15-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ $d_1:(x,y,z)=(0,0,0)+t(1,1,0)$ và $d_2:(x,y,z)=(0,1,1)+s(1,1,0)$.
```

**Expected Output:** Hai đường song song phân biệt trong 3D.

**Oracle toán học / quy định phải đúng:** Cùng vectơ phương, không có giao điểm.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 16: Công thức góc trong không gian


### T12-C05-B16-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho mặt phẳng $z=0$ và đường thẳng qua $A(0,0,3)$, $B(4,0,0)$. Minh họa góc đường–mặt.
```

**Expected Output:** Hình chiếu AB lên Oxy là OB, góc tại B.

**Oracle toán học / quy định phải đúng:** AO ⟂ Oxy; góc ABO; tan góc=3/4.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C05-B16-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho $P:z=0$, $Q:y=0$. Minh họa góc giữa hai mặt phẳng qua giao tuyến Ox.
```

**Expected Output:** Hai mặt phẳng tọa độ vuông góc.

**Oracle toán học / quy định phải đúng:** Giao tuyến Ox, góc nhị diện 90 độ.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 17: Phương trình mặt cầu


### T12-C05-B17-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Vẽ mặt cầu $(x-1)^2+(y-2)^2+(z-3)^2=16$ và tâm I.
```

**Expected Output:** Hình cầu 3D với tâm (1,2,3), bán kính 4.

**Oracle toán học / quy định phải đúng:** Không vẽ chỉ đường tròn trong Oxy thay cho cầu.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C05-B17-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho mặt cầu $x^2+y^2+z^2=25$ và mặt phẳng $z=3$. Vẽ đường tròn thiết diện.
```

**Expected Output:** Mặt cầu, mặt phẳng ngang, giao tuyến hình tròn.

**Oracle toán học / quy định phải đúng:** Tâm tiết diện (0,0,3), bán kính 4.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# LỚP 12 — CHƯƠNG 6


## Bài 18: Xác suất có điều kiện


### T12-C06-B18-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Một hộp có hai loại bóng A và B. Dựng sơ đồ Venn cho biến cố E và F, biểu diễn phần $E\cap F$ dùng trong $P(E|F)$.
```

**Expected Output:** Venn hai tập, phần E∩F nằm trong F.

**Oracle toán học / quy định phải đúng:** P(E|F)=P(E∩F)/P(F) với P(F)>0.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C06-B18-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Cho hộp 3 đỏ 2 xanh, rút hai lần không hoàn lại. Vẽ cây xác suất hai cấp.
```

**Expected Output:** Lượt 1 đỏ 3/5 xanh 2/5, lượt 2 xác suất phụ thuộc lượt 1.

**Oracle toán học / quy định phải đúng:** P(đỏ|đỏ)=2/4, P(đỏ|xanh)=3/4; không dùng xác suất độc lập.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


## Bài 19: Xác suất toàn phần và Bayes


### T12-C06-B19-L1 — L1

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Một sản phẩm đến từ máy A với xác suất 0.6 hoặc B với 0.4; tỷ lệ lỗi lần lượt 0.02 và 0.05. Vẽ cây xác suất.
```

**Expected Output:** Hai cấp nguồn và lỗi/không lỗi; đủ 4 lá.

**Oracle toán học / quy định phải đúng:** P(lỗi)=0.6*.02+0.4*.05=.032.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


### T12-C06-B19-L3 — L3

**Đầu vào (giáo viên/đề LaTeX):**

```latex
Một xét nghiệm có $P(+|D)=0.9$, $P(+|\bar D)=0.1$, $P(D)=0.02$. Vẽ cây xác suất và hỏi $P(D|+)$.
```

**Expected Output:** Nhánh D=.02, không D=.98; nhánh dấu + có điều kiện.

**Oracle toán học / quy định phải đúng:** P(+)=.116, P(D|+)=.018/.116=9/58.

**Kỳ vọng tạo hình:** Có hình khi đề yêu cầu.


# Bộ kiểm thử âm tính (dùng chung, không tính vào 2 case mỗi bài)

- Tam giác có cạnh 2, 3, 6: không tồn tại; từ chối dựng tam giác với độ dài này.
- Tam giác ABC vừa có góc A=90° vừa có A=60°: mâu thuẫn; báo cần sửa input.
- Điểm M vừa là trung điểm AB vừa thỏa AM:MB=2:1 (A≠B): mâu thuẫn.
- Đường tròn tâm O bán kính 3 và điểm A cách O 5 nhưng được ghi là nằm trên đường tròn: không tạo hình sai.
- Hàm $y=\log_2(x-1)$ trên miền $x\le1$: không tự dựng giá trị thực ngoài miền xác định.
- Số đường chéo của ngũ giác không được bằng 10 (10 là số đoạn nối cặp đỉnh).

# Trình tự nghiệm thu đề xuất

- Bước 1: chạy toàn bộ L1 để xác minh primitive; bước 2: chạy L3 cho ghép hình.
- Bước 3: chạy kiểm thử âm tính; bước 4: rerun ít nhất 3 lần/case trên cùng phiên bản để nhận diện bất ổn.
- Bước 5: lập ma trận coverage theo `grade/chapter/lesson` và theo nhóm kỹ thuật (trục số/đồ thị/2D/3D/TikZ tables).

Không đưa Expected/Oracle vào prompt thật của hệ thống, tránh data leakage khi đo độ chính xác.
