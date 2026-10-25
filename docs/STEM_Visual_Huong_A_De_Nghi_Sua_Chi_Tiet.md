ĐỀ NGHỊ SỬA CHI TIẾT — STEM Visual Native Python SVG
Hướng A: Tài liệu giao dev theo từng testcase, trọng tâm 4 nhóm hình
Phiên bản: review/action draft 1.2 (đối chiếu ảnh đợt mới, 25/10/2026) · Cơ sở: các ảnh báo cáo trong hội thoại (chưa xác minh hiện trạng build mới nhất) và checklist [STEM_Visual_Native_Python_QA_158_v2.md](STEM_Visual_Native_Python_QA_158_v2.md) · Kiến trúc: Python native → geometry model → SVG, không dùng TikZ/PGFPlots.
QUAN TRỌNG: Đây là đề xuất kỹ thuật dựa trên ảnh tổng hợp, không phải finding đã xác minh từ SVG gốc. Mỗi mục phải đối chiếu fixture gốc (request, figure_expectation, expected_output, oracle) và Visual Contract được review trước khi lập ticket. Không tự sửa fixture/oracle để renderer đạt. Không cấp PASS từ ảnh này.

A. Đánh giá chênh lệch giữa các đợt — cập nhật ảnh mới
Cặp ảnh đối chiếu: các file sheet_01(2).png … sheet_18(2).png (đợt trước) và sheet_01(4).png … sheet_18(3).png (đợt mới). Số cuối cùng của sheet 18 ở đợt mới là (3). Đây là ảnh montage, không phải SVG nguyên bản, vì vậy các ghi nhận chỉ có mức IMAGE_COMPARISON.

Thay đổi đáng kể: 3D có thêm M/N/O, đoạn phụ và dấu góc; đồ thị có lỗ, nhiều đường phụ, tiếp tuyến, asymptote, vùng tô; bảng biến thiên đã xuất hiện dưới đồ thị T12; vòng tròn lượng giác đã có cung/tia/hình chiếu; một số cây xác suất và boxplot đã đầy đủ hơn. Không lặp lại đề nghị 'thêm object' nếu object đã hiện; chỉ kiểm geometry/style/visibility/độ đọc được.

Hồi quy cần triage P0: T11-C01-B03-L1 và T11-C01-B03-L3: đường sóng sin đã thấy ở đợt trước nhưng bản mới chỉ thấy trục + text. Điều tra đường đi từ expression parser → domain → sampling → path SVG → viewport. Không suy đoán ngay root cause.

Vẫn là lỗi hệ thống khả nghi: hình 3D phần lớn chưa phân biệt cạnh khuất và thấy; một số marker/điểm phụ chưa xác minh bằng tọa độ thật. T10-C06-B17-L1 có bảng dấu khó đọc; T11-C01-B04-L1 vẫn thiếu đường phụ y=1/2; T11-C09-B32-L3 cần kiểm 2 tiếp tuyến ngang do chồng đường.

Trạng thái QA: nhãn đang là UNVERIFIED; không tự cấp PASS. Sự cải thiện trên montage không thay thế kiểm SVG gốc, case/hash/contract evidence. Không tạo enum mới cho trạng thái thay đổi trong lần review này.
A.0. Thứ tự ưu tiên theo phát hiện mới
Priority	Nhóm	ID baseline	Gate nghiệm thu
P0	Regression mất curve	T11-C01-B03-L1, T11-C01-B03-L3	Có curve path đúng hàm/miền, kiểm ảnh trước/sau và SVG DOM
P0	3D hidden-line	T11-C04-B10-L3, T11-C07-B23-L3, T12-C02-B06-L3	Nét thấy/khuất từ occlusion 3D, không hard-code theo cạnh
P1	3D projection/angle	T11-C07-B24-L3, T12-C02-B07-L3	Kiểm tọa độ chân chiếu và góc bằng geometry assertions
P1	Curve phụ/tangent/asymptote	T11-C09-B31-L1, T12-C01-B03-L3	Đúng số đối tượng và phương trình
P1	Math table	T10-C06-B17-L1, T12-C01-B01-L1/L3	Table layout đọc được, đúng mốc và signs
P2	Unit circle remaining details	T11-C01-B04-L1, T11-C01-B02-L3	Đúng hướng cung, tia, hình chiếu, không ghi đáp số


A.1. Cập nhật độ tin cậy và đường dẫn tài liệu
- Liên kết tài liệu gốc: [Checklist QA 158 testcase (v2)](STEM_Visual_Native_Python_QA_158_v2.md). Đây là đường dẫn tương đối khi đặt hai file cùng thư mục; trong repo cần đổi đúng theo vị trí đích, không tự coi docs/ hay AI_Services/docs/ đã tồn tại trong workspace này.
- Bằng chứng SVG/code: các ảnh chụp không cho biết svg_sha256, branch, commit hoặc timestamp của từng ca; mọi mô tả "thiếu" dưới đây là ứng viên kiểm tra, không phải bằng chứng lỗi của bản mới nhất. Nếu SVG/contract hiện tại đã có đối tượng thì gỡ đề nghị fix tương ứng.
- Gate hash: qua mô tả code đã được cung cấp, case_sha256 bao gồm request, figure_expectation, expected_output và oracle; không gọi nó đơn giản là hash đề. Review gate đã kiểm hash ca + SVG trong phiên bản từng được rà; contract_sha256 chưa được chứng minh là điều kiện gate hiện hành. Phân biệt đã có với cần bổ sung trong ticket.
- Điều kiện đóng issue: đính kèm đúng đường dẫn repo đến fixture, SVG thực tế và finding có hash; không đóng issue chỉ dựa trên việc hình tại ảnh cũ có vẻ khác.
B. Quy tắc đối chiếu bắt buộc trước và sau sửa
1. Source of truth: ID ↔ fixture chính xác. Oracle chỉ đối chiếu nội bộ; visual_role=none không tự có nghĩa NOT_REQUIRED. Ưu tiên kiểm request, must_render, must_hold, must_not_reveal, output kind, review evidence.
2. Trước sửa: lưu case_sha256, SVG gốc, svg_sha256, contract_sha256, renderer build/commit, screenshot phóng lớn; chụp phần tử SVG cụ thể nghi ngờ.
3. Phân loại lỗi: MISSING_OBJECT, WRONG_GEOMETRY, WRONG_VISIBILITY, WRONG_MARKER, WRONG_DOMAIN, WRONG_TABLE, TEXT_LAYOUT, ORACLE_CONFLICT, ANSWER_LEAK, CONTRACT_CONFLICT.
4. Sửa theo pipeline: parse/normalize → semantic geometry → constraint check → projection/layout → SVG emitter → validation. Không chỉ thay CSS/nét cho đủ ảnh khi mô hình hình học gốc sai.
5. Sau sửa: đối chiếu lại geometry logic + SVG/XML + quan sát; so theo quan hệ và thuộc tính chứ không chỉ pixel; kiểm thêm một ca regression cùng primitive.
6. Điều kiện bảo toàn: đầu ra SVG student-facing chỉ chứa must_render và các phụ trợ được phép; các kết quả suy ra từ must_hold vẫn dùng nội bộ, không tự viết số/đánh dấu trên SVG.
7. Review gate — phân biệt hiện trạng/đề xuất: Theo lần đối chiếu code đã được người dùng cung cấp trước đây, evaluator đang kiểm case_sha256 và svg_sha256; việc kiểm contract_sha256 là đề xuất nâng cấp, không được mô tả như tính năng sẵn có. Cần kiểm lại evaluator ở commit hiện hành trước khi ghi kết luận. Review theo contract chỉ được dùng để cấp PASS khi đã xác thực được contract hash/version (bằng gate chính thức hoặc quy trình kiểm thủ công có chứng cứ tạm thời); contract đổi phải xem lại hiệu lực evidence.
C. Yêu cầu kỹ thuật chung cho Python native SVG
1. 3D — nét thấy, nét khuất và mặt phẳng
- Mô hình 3D lưu tọa độ 3D thật; camera/projection chỉ dùng cho bước hiển thị. Không dùng phép chiếu 2D để tính trung điểm, vuông góc, giao tuyến, khoảng cách.
- Đối với mặt đặc/đa giác, xác định độ che bởi mặt trước (depth, visibility, ray/face intersection) hoặc thuật toán đơn giản bảo đảm nhất quán cho polyhedron convex. Tách segment bị che một phần thành subpath: đoạn nhìn thấy stroke liền, đoạn bị che stroke-dasharray. Không mặc định tất cả cạnh của hộp đều nét liền, cũng không mặc định một cạnh luôn đứt bất kể góc nhìn.
- hidden_edge khác auxiliary_projection, asymptote, construction_line trong metadata và style mặc dù có thể cùng dùng nét đứt. Đường phụ chính yếu có thể nét liền mảnh khi SGK cần; quy tắc hình học chi phối hơn aesthetic.
- Điểm phụ như chân chiếu, trung điểm, giao tuyến, O là tâm phải được tính trong scene graph; ký hiệu góc phải gắn đúng đỉnh và được định hướng theo hai vector tạo góc trong mặt tương ứng.
- Mặt phẳng nên có plane_patch với boundary/hatch nhẹ (giữ rõ khi in đen trắng); giao tuyến intersection_line, thiết diện section_curve; có clipping và độ ưu tiên vẽ để không che nhãn. Với mặt không có biên thật, patch chỉ là minh họa hữu hạn và không được gây hiểu nhầm mặt phẳng chỉ có dạng tam giác đó.
2. Function plot
- Sample theo từng khoảng liên thông của tập xác định, ngắt tại cực, lỗ và điểm không xác định; không nối path qua singularity. Với parabol/cubic cần đúng tỉ lệ trục và đúng hàm, không 'vẽ phỏng dáng'.
- Scene gồm các lớp tách biệt: axes, curve, special_points, guides, asymptotes, tangent, normal, domain_markers, shade_regions, labels. Các lớp chỉ phát SVG khi thực sự được đề/contract yêu cầu.
- Tiệm cận dùng path khác đường cong chính; xác thực bằng phép giới hạn hoặc oracle số học/đại số. Đường trục Ox/Oy không thay thế nhầm y=c hay x=c.
- Đường thẳng tiếp tuyến bắt buộc qua điểm tiếp xúc và có slope đúng; pháp tuyến có slope âm nghịch đảo trừ tiếp tuyến ngang/đứng. Phải xử lý các trường hợp ngang/đứng riêng.
3. Bảng toán
- Dùng SVG layout kiểu bảng thật: hàng x, hàng f'(x) (nếu phù hợp), hàng f(x) với các cột tại mốc chia và khoảng. Không render thành scatter dots. Mũi tên lên/xuống theo dấu đạo hàm; ô 'không xác định' có vạch ngắt riêng.
- Nhãn −∞, +∞, mốc x, cực trị, mũi tên phải căn theo ô và không chồng nhau. Dùng độ rộng cột đủ text; kiểm bbox tối thiểu và scale tại kích thước report thực.
4. Lượng giác
- Dùng tọa độ đồng tỷ lệ và một đường tròn đơn vị; start_ray từ Ox dương, terminal_ray tại (cos θ, sin θ), oriented_arc có direction, nhãn cung không chồng bán kính.
- Cùng terminal point có thể nhiều góc hướng/số vòng khác nhau, không vẽ hai điểm khác nhau. Hình chiếu vuông góc lên Ox/Oy lấy tọa độ số học chính xác, không lấy pixel từ screenshot.
- Không tự ghi sin, cos, góc bằng số hoặc phép giải nếu đề đang hỏi học sinh tính; thể hiện đối tượng cần thiết theo must_render/figure expectation.
D. Format ticket dev dùng từ tài liệu
case_id: T11-C07-B23-L3
artifact_before:
  case_sha256: "<from evaluator>"
  svg_sha256: "<actual hash>"
  contract_sha256: "<proposed binding; verify current evaluator support>"
  renderer_build: "<commit>"
evidence_level: IMAGE_ONLY  # nâng lên SVG_VERIFIED sau khi đối chiếu SVG
suspected_issue_codes: [MISSING_OBJECT, WRONG_VISIBILITY]
expected_geometry: "tham chiếu mục theo ID bên dưới"
forbidden_student_annotations: ["lời chứng minh", "giá trị cần tìm"]
validation:
  geometry_assertions: []
  svg_assertions: []
  regression_cases: []
review_status: UNVERIFIED
Kết luận sửa có thể là ROOT_CAUSE_NOT_RENDERER khi fixture/contract/oracle mâu thuẫn hoặc role không yêu cầu xuất hình. Không sửa renderer nếu root cause đã chứng minh là dataset.

I. Hình học không gian và Oxyz
Bản v1.2 ưu tiên đọc “CẬP NHẬT ĐỢT MỚI” trong từng ID; các nhận xét v1.1 phía dưới là lịch sử.\n\nSố testcase rà ưu tiên trong nhóm: 36. Mọi mục dưới đây là nghi vấn ảnh/đề nghị sửa, chưa phải finding SVG chính thức.
T11-C04-B10-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã xuất hiện M,CM,DM trên tứ diện.

Cần làm để đạt: Kiểm cạnh khuất và projection 3D.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Tứ diện nhìn như hình thoi phẳng; M trên AB chưa rõ và có thể thiếu nhãn

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng phối cảnh tứ diện ABCD có M trên AB, nối CM,DM; nét khuất tùy góc nhìn
- Tứ diện ABCD có M thuộc AB và CM, DM: bắt buộc có M trên AB; không thay tứ diện bằng một tứ giác phẳng có hai đường chéo. Chọn camera thể hiện chiều sâu và nét khuất hợp lý.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: M∈AB, CM/DM có mặt; biểu diễn không gian không nhập nhằng đáy phẳng

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C04-B10-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã thêm đường chéo đáy và SO.

Cần làm để đạt: Kiểm O=AC∩BD, nét khuất.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình chóp cơ bản nhưng thiếu đường SO qua giao AC∩BD

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Tính O giao hai đường chéo đáy, vẽ SO; vẽ các giao tuyến của (SAC),(SBD)
- O = AC ∩ BD trong đáy tứ giác. Giao (SAC) ∩ (SBD) là SO: muốn minh họa giao tuyến phải có cả AC, BD (nét thấy/khuất phù hợp), O và SO.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: O∈AC∩BD; giao tuyến SO; nét khuất đúng

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C04-B11-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có M,N và MN trên chóp S.ABC.

Cần làm để đạt: Kiểm midpoint 3D đúng SA/SB.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình chóp tam giác S.ABC nhưng chưa thể hiện M,N,MN

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đặt M∈SA,N∈SB tại trung điểm rồi dựng MN
- Đề là chóp S.ABC, M,N trên SA,SB và đoạn MN. Không dùng nhầm S.ABCD. M,N nằm đúng trung điểm; không tự gắn kết luận MN∥AB nếu học sinh phải chứng minh.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: SM/SA=SN/SB=1/2; MN∥AB, không tô dấu kết luận khi học sinh chứng minh

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C04-B11-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã xuất hiện M,N, MN.

Cần làm để đạt: Kiểm M trên SA, N trên SD, nét khuất.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình chóp S.ABCD nhưng chưa thấy M,N, các đoạn yêu cầu

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng M∈SA,N∈SD và MN,AD,BC đầy đủ, đúng cạnh ẩn/hiện
- M trung điểm SA, N trung điểm SD; MN phải nối đúng hai điểm; dùng tọa độ nội suy trung điểm (S+A)/2, (S+D)/2. Không thay bằng trung điểm SB.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: M,N trung điểm; MN∥AD∥BC (vì đáy hình bình hành)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C04-B12-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Tứ diện không có M,N trung điểm AB,AC

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng M,N trên AB,AC, nối MN; phân biệt đáy (BCD)
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: MN∥BC, nên MN∥(BCD); không gắn khẳng định sẵn vào hình data

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C04-B12-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình chóp S.ABCD không cho thấy M,N trên SA,SB và đường MN

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thêm M,N trung điểm, dựng MN, kiểm không giao mặt đáy và song song AB
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: MN∥AB, MN∥(ABCD); đường cắt mũi rõ

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C04-B13-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Thiết diện MNP đã xuất hiện.

Cần làm để đạt: Kiểm ba trung điểm và thứ tự đường.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình chóp tam giác thiếu ba trung điểm M,N,P và tiết diện MNP

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đặt M∈SA,N∈SB,P∈SC, nối kín tam giác MNP
- M,N,P lần lượt trung điểm SA,SB,SC; tam giác MNP là thiết diện, không chỉ ghi chữ MNP trong đề.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: MN∥AB, NP∥BC, MP∥AC; tiết diện rõ nét

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C04-B13-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hộp 3D có đủ cạnh nhưng khó phân biệt hai mặt phẳng song song

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thể hiện hai mặt đáy tương ứng, nét khuất đúng; nếu tô mặt dùng nét xám rất nhẹ
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: ABCD∥A'B'C'D'; cạnh tương ứng song song; không giao

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C04-B14-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình bình hành phẳng thay vì minh họa phép chiếu song song giữa hai mặt phẳng

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng cả mặt phẳng trước/sau, các tia chiếu song song và hình ảnh A'B'C'D'
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Bảo toàn song song, thẳng hàng; không mặc định bảo toàn góc vuông

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C04-B14-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Lăng trụ và điểm M chưa đủ đường chiếu song song của A,B,C,M

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng các đường AA',BB',CC',MM' song song; M' là trung điểm A'B'
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Geometry3D + edge visibility + feature nodes. Đặt hình học trong không gian 3D trước khi chiếu 2D; xác định các điểm phụ bằng phép chia đoạn, giao tuyến hay phép chiếu; phân loại cạnh thấy/khuất sau khi chọn camera; vẽ nhãn ở điểm thực.
- Quy ước nét/nhãn: Điểm nằm đúng trên cạnh/đường, cạnh khuất có stroke-dasharray nếu bị che từ camera đã chọn; không bỏ cạnh/điểm được yêu cầu; không đánh dấu trước mệnh đề cần chứng minh.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Tỷ số AM/AB=A'M'/A'B'=1/2, các tia song song

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B22-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Khối lập phương chưa ký hiệu góc giữa AB và BC

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng ký hiệu góc vuông tại B; rà đúng hình chiếu và nét khuất
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: AB⊥BC, cạnh kề đáy, đường thấy khuất nhất quán

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B22-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Tứ diện có SA vuông góc đáy nhưng chưa có ký hiệu vuông góc

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ SA và dấu tại A, nếu góc giữa các đường khác thì bổ sung hình chiếu
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: SA⊥AB,SA⊥AC; đánh dấu tại A, tránh suy ra AB⊥AC

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B23-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chóp đáy vuông, đường SA cao tại A nhưng thiếu dấu và có thể sai khuất

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thêm dấu vuông góc chân A, nét khuất đáy; không vẽ chân tâm O
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: SA⊥(ABCD), chân là A, không phải tâm

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B23-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có O và SO.

Cần làm để đạt: Kiểm O tâm tam giác đều và SO vuông góc đáy.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chóp tam giác đều thiếu tâm O và đường SO

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng O là trọng tâm/ giao trung tuyến đáy, thêm SO và dấu vuông góc
- O là tâm tam giác đều ABC, nằm trong tam giác đáy; SO vuông góc đáy, không được thay SO bằng SA. Dấu góc chỉ đúng chân O khi được phép.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: O đúng tâm tam giác đều, SO⊥(ABC)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B24-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Có marker vuông góc.

Cần làm để đạt: Kiểm góc đường SB và đáy tại B = ∠SBA.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chóp tam giác có SA vuông góc đáy nhưng thiếu hình chiếu của SB lên đáy

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng AB là hình chiếu của SB, đánh dấu ∠SBA
- Hình chiếu của SB lên mặt đáy là AB vì S chiếu xuống A; góc đường–mặt tại B là ∠SBA, không phải ∠BSA.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Góc giữa SB,(ABC) bằng ∠SBA; tránh nhầm ∠BSA

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B24-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Có O, SO và đường phụ.

Cần làm để đạt: Kiểm ∠SCO, O=AC∩BD.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chóp đáy vuông chưa thể hiện O và OC làm hình chiếu SC

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng O=AC∩BD, SO⊥đáy, OC, ký hiệu ∠SCO
- O=AC∩BD; hình chiếu SC xuống đáy là OC. Góc cần minh hoạ là ∠SCO tại C.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Góc giữa SC và đáy là ∠SCO, không nhầm tại S

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B25-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hai hình chữ nhật và đường d biểu diễn mặt cắt nhưng chưa cho thấy góc nhị diện

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ mặt phẳng P,Q giao d, lấy hai tia vuông góc d trong từng mặt, đánh góc
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Hai tia thuộc hai nửa mặt phẳng, đều vuông góc d; góc 90°

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B25-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chóp đáy vuông thiếu phân biệt mặt SAB và đáy cho góc hai mặt phẳng

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đánh dấu giao AB và vẽ SA⊥AB trong SAB; AD⊥AB trong đáy
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Góc (SAB),(ABCD)=90°, không nhầm SA và SB

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B26-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chóp đáy vuông minh họa khoảng cách S tới đáy nhưng thiếu đường vuông góc rõ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đánh dấu SA là đường cao, chân A; không dùng SB/SO
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: d(S,(ABCD))=SA, dấu đúng chân

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B26-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hộp có số cạnh 3,4,5 nhưng đường chéo AC và đoạn A'A chưa rõ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thể hiện A'A vuông góc đáy và AC là đường chéo đáy; nhãn gọn
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: A'A=5, AC=5 với cạnh đáy 3,4; hai đoạn có ý nghĩa riêng

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B27-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Lăng trụ đứng tam giác vuông nhưng dấu góc vuông đáy và chiều cao chưa thấy

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thêm kí hiệu tam giác đáy vuông cạnh 3,4; đường cao 5
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Diện tích đáy 6, thể tích 30; lăng trụ đứng

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C07-B27-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chóp hình chữ nhật có 6,4,9 nhưng kí hiệu SA vuông góc đáy chưa rõ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ góc vuông tại A, chiều cao SA=9 và cạnh đáy 6,4
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Projection3D + angle/distance semantics. Tính chân chiếu trực giao, hình chiếu đường–mặt, giao tuyến và góc bằng vector trong mô hình 3D; tách cạnh khuất khỏi đường phụ và dấu góc; sau đó mới chiếu sang SVG.
- Quy ước nét/nhãn: Đúng chân vuông góc và đỉnh của dấu góc; loại nét phải phản ánh vật thể/góc nhìn, không áp 'tất cả cạnh sau đều đứt'; không đưa lời giải ra SVG dữ kiện.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: V=(1/3)·6·4·9=72; không biến chóp thành chóp đều

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C02-B06-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hộp có nhưng thiếu vector AB, A'B' với đầu mũi tên

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng hai vector trên cạnh tương ứng với mũi tên cùng hướng
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: AB=A'B' về vector; phân biệt AB' khác

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C02-B06-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hộp có nhưng thiếu 3 vector cạnh từ A và đường chéo AC'

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ AB,AD,AA' và AC' với mũi tên
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: AB+AD+AA'=AC', cùng gốc A, đầu C'

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C02-B07-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có H và MH.

Cần làm để đạt: Kiểm H=(2,3,0).
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Trục Oxyz và điểm M có nhưng hình chiếu lên Oxy thiếu đoạn

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đặt H=(2,3,0), dựng MH∥Oz, H thuộc (Oxy) với ký hiệu
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: M=(2,3,4), MH song song Oz, đúng 3 trục

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C02-B07-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Có các đường chiếu trục.

Cần làm để đạt: Kiểm hình chiếu riêng của A/B đúng trục và mặt.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): A,B có nhưng thiếu các hình chiếu riêng lên Ox,Oy,Oxy

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng A_x=(3,0,0),B_y=(0,4,0),A_xy=(3,0,0), B_xy=(0,4,0); nối chiếu nét phụ
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: A=(3,0,2) trên Oxz; B=(0,4,1) trên Oyz; không nhầm độ cao

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C02-B08-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hai điểm A,B có nhưng trục đơn làm khó hiểu AB song song mặt Oxy

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đặt tọa độ đúng, thêm vector AB và hình chiếu xuống Oxy
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: A=(1,2,3),B=(4,6,3), AB=(3,4,0),norm(AB)=5

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C02-B08-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình tứ diện 2D thay vì mô tả ba vector OA,OB,OC theo ba trục Oxyz

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng A(2,0,0),B(0,3,0),C(0,0,4), tô hai/ba cạnh tạo góc vuông tại O
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: OA⊥OB⊥OC từng cặp; ba độ dài 2,3,4 đúng

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C05-B14-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hai trục và tam giác intercept, chưa vẽ chính mặt phẳng x+y+z=6

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dùng tam giác chắn trục (6,0,0),(0,6,0),(0,0,6), hatch mặt
- Mặt phẳng x+y+z=6 qua ba giao điểm trục: cần có patch mặt, không chỉ một tam giác 2D mất trục z.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Ba giao điểm đúng, pháp tuyến (1,1,1)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C05-B14-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Có patch 2 mặt phẳng.

Cần làm để đạt: Kiểm giao tuyến thực z=2, x+y=4.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Một đường xiên thay cho hai mặt phẳng z=2 và x+y=4 cùng giao tuyến

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng phối cảnh hai mặt phẳng vuông nhau tương thích, vẽ giao tuyến x+y=4,z=2
- Hai mặt z=2 và x+y=4 có giao tuyến không gian; không thay bằng một đường xiên đơn.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Không nhầm hai mặt phẳng song song; giao có tham số (t,4-t,2)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C05-B15-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình chỉ đoạn P1P2, thiếu đường thẳng kéo dài có hướng

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng đường đi qua (1,0,2),(3,1,1) với vector chỉ phương (2,1,-1), đánh t=0,1
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Hai điểm đúng phương trình; không chỉ có đoạn nếu yêu cầu đường thẳng

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C05-B15-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hai đường song song gần trục z, khó xác nhận không trùng hay cắt

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng d1: (0,0,0)+t(1,1,0); d2:(0,1,1)+s(1,1,0); vẽ song song trên phối cảnh
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Vector chỉ phương đồng phương, hai đường không có giao

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C05-B16-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Có patch mặt z=0.

Cần làm để đạt: Kiểm OA⊥Oxy và hình chiếu AB là OB.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ thể hiện hai điểm A,B trên trục, thiếu đường AB và mặt z=0

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ mặt phẳng Oxy và đoạn AB với chân chiếu, ký hiệu góc
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: A=(0,0,3),B=(4,0,0), AO⊥Oxy, góc ABO có tan=3/4

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C05-B16-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Có patch hai mặt phẳng trục.

Cần làm để đạt: Kiểm x=0,y=0 giao Oz.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hai mặt phẳng x=0,y=0 chỉ là các trục, chưa có hai mặt vuông nhau

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng hai mặt Oxz và Oyz dạng hình bình hành bán trong/ hatch, đánh giao Oz
- x=0 và y=0 là hai mặt phẳng, giao theo trục Oz; không biến thành hai đường trục.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Hai mặt giao theo Oz, góc nhị diện 90°

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C05-B17-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Quả cầu chỉ minh họa hình tròn/elip, thiếu xác định tâm I=(1,2,3)

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thêm tâm I và đặc trưng bán kính r=4; phân biệt hình mô phỏng 3D và tiết diện
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Mọi điểm bề mặt cách I đúng 4 trong mô hình, không thay cầu bằng đường tròn Oxy

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C05-B17-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có đường tròn thiết diện.

Cần làm để đạt: Kiểm bán kính 4, tâm (0,0,3), nét khuất.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Quả cầu có elip nhưng thiếu mặt phẳng cắt z=3 và đường giao rõ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng mặt phẳng z=3 đi qua tâm (0,0,3), thiết diện đường tròn lớn
- Cầu tâm O bán kính 5 cắt mặt z=3 thành đường tròn bán kính 4, tâm (0,0,3); phải thể hiện mặt cắt và nét cong khuất đúng góc nhìn.
- Vị trí đề nghị can thiệp: Oxyz coordinate projection / plane-surface renderer. Xử lý Oxyz theo hệ trục đồng nhất; dựng vector/mặt phẳng/đường thẳng/cầu bằng đối tượng 3D, chiếu và cắt cảnh; phân biệt đường chính, đường chiếu, nét khuất và mặt hatch.
- Quy ước nét/nhãn: Tọa độ 3D, phép chiếu và hình học không gian đúng; các đường/mặt được đề yêu cầu không bị thay bằng hình 2D tiện lợi; nhãn không lẫn trục.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Tâm giao (0,0,3), r=4; nét khuất tiết diện nếu cần

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
II. Đồ thị, khảo sát, miền nghiệm và tích phân
Bản v1.2 ưu tiên đọc “CẬP NHẬT ĐỢT MỚI” trong từng ID; các nhận xét v1.1 phía dưới là lịch sử.\n\nSố testcase rà ưu tiên trong nhóm: 44. Mọi mục dưới đây là nghi vấn ảnh/đề nghị sửa, chưa phải finding SVG chính thức.
T10-C02-B03-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Miền gạch quá dày, đường biên liền nhưng thiếu phân biệt dễ nhìn

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Giảm mật độ gạch, vẽ biên 2x+y=4 và chọn nửa mặt phẳng đúng, thêm mũi tên/nhãn trục
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: 2D inequalities/interval plot. Từ biểu thức toán học xác định vùng nghiệm, miền xác định và ranh giới đóng/mở; phân giải đường biên với fill hoặc hatch SVG; tách trục và biên; kiểm điểm thử.
- Quy ước nét/nhãn: Điểm thử nằm trong/ngoài đúng; ranh giới thuộc miền dùng nét liền, không thuộc miền dùng nét đứt nếu là bất phương trình; điểm đầu khoảng rỗng/đặc đúng.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Điểm (0,0) thuộc; (4,2) không thuộc; biên liền và miền 2x+y≤4

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C02-B03-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Nửa mặt phẳng có biên liền, dù bất đẳng thức chặt; gạch dày

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Chuyển biên 5x+2y=2 sang nét đứt, chỉ tô phía 5x+2y>2
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: 2D inequalities/interval plot. Từ biểu thức toán học xác định vùng nghiệm, miền xác định và ranh giới đóng/mở; phân giải đường biên với fill hoặc hatch SVG; tách trục và biên; kiểm điểm thử.
- Quy ước nét/nhãn: Điểm thử nằm trong/ngoài đúng; ranh giới thuộc miền dùng nét liền, không thuộc miền dùng nét đứt nếu là bất phương trình; điểm đầu khoảng rỗng/đặc đúng.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: O không thuộc; (0,2) thuộc; biên không thuộc và đi qua (-2/5,0),(0,1)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C02-B04-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Miền tam giác hình tương đối đúng nhưng trục/mốc còn sơ sài

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Giữ x≥0,y≥0,x+y≤4; đặt dấu giao (4,0),(0,4), biên liền, giảm gạch
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: 2D inequalities/interval plot. Từ biểu thức toán học xác định vùng nghiệm, miền xác định và ranh giới đóng/mở; phân giải đường biên với fill hoặc hatch SVG; tách trục và biên; kiểm điểm thử.
- Quy ước nét/nhãn: Điểm thử nằm trong/ngoài đúng; ranh giới thuộc miền dùng nét liền, không thuộc miền dùng nét đứt nếu là bất phương trình; điểm đầu khoảng rỗng/đặc đúng.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Tam giác góc phần tư I gồm cả ba cạnh; các đỉnh (0,0),(4,0),(0,4)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C02-B04-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hai biên xiên gần nhau, tam giác miền chưa rõ các đỉnh và cạnh

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Tính đa giác giao ba miền trước khi tô; vẽ từng đường biên với nhãn phân biệt
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: 2D inequalities/interval plot. Từ biểu thức toán học xác định vùng nghiệm, miền xác định và ranh giới đóng/mở; phân giải đường biên với fill hoặc hatch SVG; tách trục và biên; kiểm điểm thử.
- Quy ước nét/nhãn: Điểm thử nằm trong/ngoài đúng; ranh giới thuộc miền dùng nét liền, không thuộc miền dùng nét đứt nếu là bất phương trình; điểm đầu khoảng rỗng/đặc đúng.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Các đỉnh (0,0),(4,0),(2,4),(0,6) theo điều kiện x+y≤6,2x+y≤8; kiểm mục tiêu riêng không in nghiệm lên hình dữ kiện

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C06-B15-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đường thẳng có nhưng thiếu mũi tên trục/tick rõ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Bổ sung dấu cắt Oy (0,-1), Ox (1/2,0), kiểm độ dốc
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + SVG layers. Dựng toàn bộ đối tượng mà đề yêu cầu theo các lớp nền/trục/curve/đường phụ/điểm/nhãn; kiểm miền xác định và đạo hàm/toạ độ bằng oracle độc lập.
- Quy ước nét/nhãn: Đúng hàm, đúng phụ trợ và điều kiện miền, SVG không làm lộ đáp số không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: y=2x-1; cắt Oy -1, cắt Ox 1/2

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C06-B15-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đề yêu cầu hai đường để tìm giao, ảnh chỉ thấy một đường

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng đồng thời y=x+1 và y=-x+3, nhãn riêng và điểm giao nếu role cho phép
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + SVG layers. Dựng toàn bộ đối tượng mà đề yêu cầu theo các lớp nền/trục/curve/đường phụ/điểm/nhãn; kiểm miền xác định và đạo hàm/toạ độ bằng oracle độc lập.
- Quy ước nét/nhãn: Đúng hàm, đúng phụ trợ và điều kiện miền, SVG không làm lộ đáp số không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Giao (1,2), hai hệ số góc trái dấu, không lẫn một đường

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C06-B16-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Parabol có vẻ đúng dạng nhưng thiếu tick nghiệm và đỉnh

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đánh dấu đỉnh (2,-1), nghiệm 1,3, giao Oy=3; trục x=2
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + SVG layers. Dựng toàn bộ đối tượng mà đề yêu cầu theo các lớp nền/trục/curve/đường phụ/điểm/nhãn; kiểm miền xác định và đạo hàm/toạ độ bằng oracle độc lập.
- Quy ước nét/nhãn: Đúng hàm, đúng phụ trợ và điều kiện miền, SVG không làm lộ đáp số không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: y=x²-4x+3; nghiệm 1 và 3, cực tiểu -1

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C06-B16-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Parabol và đường thẳng dựng nhưng chưa cho thấy giao điểm chính xác; nhãn khó đọc

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Tính giao y=-x²+4x và y=x; đánh dấu các giao theo role
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + SVG layers. Dựng toàn bộ đối tượng mà đề yêu cầu theo các lớp nền/trục/curve/đường phụ/điểm/nhãn; kiểm miền xác định và đạo hàm/toạ độ bằng oracle độc lập.
- Quy ước nét/nhãn: Đúng hàm, đúng phụ trợ và điều kiện miền, SVG không làm lộ đáp số không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Giao (0,0),(3,3); đỉnh parabol (2,4)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C06-B17-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ có đoạn [-1,2], không có parabol dù đề yêu cầu đồng thời minh họa

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng parabol y=(x-2)(x+1), tô/đánh dấu khoảng nghiệm; giữ hai đầu đóng
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: 2D inequalities/interval plot. Từ biểu thức toán học xác định vùng nghiệm, miền xác định và ranh giới đóng/mở; phân giải đường biên với fill hoặc hatch SVG; tách trục và biên; kiểm điểm thử.
- Quy ước nét/nhãn: Điểm thử nằm trong/ngoài đúng; ranh giới thuộc miền dùng nét liền, không thuộc miền dùng nét đứt nếu là bất phương trình; điểm đầu khoảng rỗng/đặc đúng.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Tập nghiệm [-1,2]; dấu bằng được lấy; đủ trục và đồ thị khi yêu cầu

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C06-B18-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Một đồ thị căn nhưng đề chỉ cần hình khi cần; không thấy đối chiếu y=x

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Nếu dựng minh họa giao, vẽ cả y=√(x+2) và y=x; không tự sinh hình nếu vai trò không yêu cầu
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + SVG layers. Dựng toàn bộ đối tượng mà đề yêu cầu theo các lớp nền/trục/curve/đường phụ/điểm/nhãn; kiểm miền xác định và đạo hàm/toạ độ bằng oracle độc lập.
- Quy ước nét/nhãn: Đúng hàm, đúng phụ trợ và điều kiện miền, SVG không làm lộ đáp số không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Domain x≥-2; nghiệm giao x=2; không phát sinh nghiệm ngoại lai

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C06-B18-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Có đồ thị chữ V nhưng parabol đối chiếu chưa thấy rõ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ y=abs(x-1) và y=2-x² trên cùng trục, đánh dấu giao hợp lệ
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + SVG layers. Dựng toàn bộ đối tượng mà đề yêu cầu theo các lớp nền/trục/curve/đường phụ/điểm/nhãn; kiểm miền xác định và đạo hàm/toạ độ bằng oracle độc lập.
- Quy ước nét/nhãn: Đúng hàm, đúng phụ trợ và điều kiện miền, SVG không làm lộ đáp số không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Giao x=(-1+√13)/2 và (1-√5)/2; so đúng từng nhánh

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C01-B03-L1
ĐỢT MỚI — REGRESSION · IMAGE_COMPARISON: Mất đồ thị y=2 sin x; hiện chỉ còn trục và text.

Cần làm để đạt: P0: kiểm expression parser, sampler, SVG path và viewport; khôi phục curve trên [-2π,2π].
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị sin có vẻ chu kỳ chưa được khớp với y=2sin x

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ đúng biên độ 2, chu kỳ 2π, mốc x=-2π..2π
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Trigonometric curve plotting. Đặt đúng biên độ, chu kỳ, độ lệch pha/trục giữa, khoảng lấy mẫu; lớp đường phụ y=c, giao hoặc mốc phải theo yêu cầu; không tự thêm nghiệm.
- Quy ước nét/nhãn: Các cực trị và giao điểm khớp hàm, nhãn π đặt đúng trên cùng thang đo; đường phụ đủ nếu được yêu cầu.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Các nghiệm kπ; cực trị ±2, không scale lệch

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C01-B03-L3
ĐỢT MỚI — REGRESSION · IMAGE_COMPARISON: Mất đồ thị y=sin(2x)+1; hiện chỉ còn trục và text.

Cần làm để đạt: P0: kiểm sampling 2 chu kỳ, layer x/y và curve path trên [-π,π].
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị dao động dương nhưng cần kiểm y=sin(2x)+1 và đường y=1

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thêm đường ngang y=1, đánh dấu giao tại x=kπ/2 trong [-π,π]
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Trigonometric curve plotting. Đặt đúng biên độ, chu kỳ, độ lệch pha/trục giữa, khoảng lấy mẫu; lớp đường phụ y=c, giao hoặc mốc phải theo yêu cầu; không tự thêm nghiệm.
- Quy ước nét/nhãn: Các cực trị và giao điểm khớp hàm, nhãn π đặt đúng trên cùng thang đo; đường phụ đủ nếu được yêu cầu.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: 5 nghiệm trong đoạn gồm hai đầu; biên độ 1, trục giữa y=1

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C01-B04-L1
ĐỢT MỚI — PARTIAL · IMAGE_COMPARISON: Đã có cung nhưng thiếu đường ngang y=1/2 và hai giao.

Cần làm để đạt: Vẽ giao đúng nếu contract cho phép; không ghi nghiệm tự động.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ có vòng tròn; thiếu đường y=1/2 và hai giao điểm

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng đường ngang y=1/2, nối tâm tới các giao
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Trigonometric curve plotting. Đặt đúng biên độ, chu kỳ, độ lệch pha/trục giữa, khoảng lấy mẫu; lớp đường phụ y=c, giao hoặc mốc phải theo yêu cầu; không tự thêm nghiệm.
- Quy ước nét/nhãn: Các cực trị và giao điểm khớp hàm, nhãn π đặt đúng trên cùng thang đo; đường phụ đủ nếu được yêu cầu.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: x=π/6,5π/6 trong [0,2π)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C01-B04-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ có sóng cos; thiếu hoặc chưa làm rõ y=0 và 4 nghiệm

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Nêu trục x là y=0, nhấn bốn điểm giao 0..2π
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Trigonometric curve plotting. Đặt đúng biên độ, chu kỳ, độ lệch pha/trục giữa, khoảng lấy mẫu; lớp đường phụ y=c, giao hoặc mốc phải theo yêu cầu; không tự thêm nghiệm.
- Quy ước nét/nhãn: Các cực trị và giao điểm khớp hàm, nhãn π đặt đúng trên cùng thang đo; đường phụ đủ nếu được yêu cầu.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: x=π/4,3π/4,5π/4,7π/4

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C05-B16-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã xuất hiện lỗ (1,2).

Cần làm để đạt: Kiểm open marker overlay, curve không che lỗ.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đường y=x+1 liên tục nhưng hàm phân thức rút gọn có lỗ tại x=1

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Chèn điểm rỗng tại (1,2) trên đường, không dùng nét liền xuyên qua lỗ
- Đồ thị rút gọn y=x+1 chỉ với x≠1: đặt lỗ (1,2), SVG không được dùng stroke liên tục che marker.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f(x)=(x²-1)/(x-1), x≠1, giới hạn bằng 2 nhưng không có f(1)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C05-B16-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị phân thức hai nhánh, nhưng cần kiểm x=2,y=1 rõ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Gắn tiệm cận đứng nét đứt x=2, ngang y=1, kiểm hướng nhánh
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: y=1+1/(x-2): x→2+→+∞, x→2-→-∞

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C05-B17-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị hai nhánh đúng dáng nhảy nhưng dấu vòng rỗng/đặc gần x=1 phải kiểm

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ (1,2) rỗng bên trái và (1,3) đặc bên phải, đường y=3 cho x≥1
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Giới hạn trái=2, phải=3, nhảy; f(1)=3

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C05-B17-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Parabol và đường thẳng ghép nhưng thiếu điều kiện x=2 và dấu nối tại (2,4)

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Phân đoạn tại x=2, cả hai cho giá trị 4; dùng chấm kín đúng
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f liên tục tại 2, không đặt hai giá trị khác nhau

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C06-B18-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị lũy thừa thể hiện bằng các chấm gần trục y; khó đọc độ tăng

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Nới khung/tick và thể hiện điểm (n,2^n) cho n=0..4 với trục đủ tỷ lệ
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Giá trị 1,2,4,8,16; không nối nếu đề chỉ yêu cầu dãy điểm

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C06-B18-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đường căn có nhưng yêu cầu so cùng y=x chưa được thể hiện

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ y=√x và y=x cho x≥0 trên cùng trục; đánh dấu hai giao nếu role cho phép
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Giao (0,0),(1,1), nhánh x≥0

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C06-B19-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị log nhìn đúng dạng nhưng thiếu 3 mốc yêu cầu

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đánh dấu (1,0),(2,1),(4,2), trục x=0 là tiệm cận
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: y=log₂x; x>0; các điểm đúng

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C06-B19-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ một nhánh log thay vì hai đường log_{1/2} và log_2

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng cả hai, một tăng một giảm, nhãn riêng
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Cùng qua (1,0), đối xứng qua Ox, miền x>0

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C06-B20-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có cả hàm mũ và hàm log.

Cần làm để đạt: Kiểm đối xứng qua y=x.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ có đồ thị exponential, log chưa được vẽ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng y=2^x và y=log₂x trên cùng trục, thêm đường y=x nếu cần
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Đối xứng qua y=x; (0,1)↔(1,0)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C06-B20-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hai hàm y=2^(x-1)+1 và log₂(x-1)+1 cùng vẽ nhưng hình chỉ thấy mũ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ hai đường với hai tiệm cận y=1,x=1, phân biệt nhãn
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Cả hai xác định đúng; log x>1; hai TC khác nhau

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C06-B21-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có đường y=4.

Cần làm để đạt: Kiểm giao (2,4).
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ y=2^x, thiếu đường y=4 để giải 2^x=4

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ đường ngang y=4, điểm giao x=2
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Giao (2,4), đúng tỷ lệ và nhãn

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C06-B21-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có đường y=2.

Cần làm để đạt: Kiểm giao tại x=5.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ đồ thị log, thiếu đường y=2 và nghiệm đánh dấu

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ y=log₂(x-1) và y=2, chọn nhánh x>1
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Giao x=5; x≤1 không thuộc miền

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C09-B31-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Có cát tuyến và tiếp tuyến mới.

Cần làm để đạt: Kiểm đúng 1 cát tuyến, 1 tiếp tuyến tại A.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Parabol y=x² có nhưng thiếu cát tuyến và tiếp tuyến theo đề

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ cát tuyến qua A(1,1),B(2,4) và tiếp tuyến tại A
- Đây là một cát tuyến qua A,B và một tiếp tuyến tại A; không ghi nhầm hai tiếp tuyến.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Cát tuyến y=3x-2, tiếp tuyến tại A y=2x-1

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C09-B31-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Có tiếp tuyến và pháp tuyến.

Cần làm để đạt: Kiểm slope 3 và −1/3.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị y=x³ có nhưng chưa thể hiện tiếp tuyến và pháp tuyến tại x=1

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ tiếp tuyến y=3x-2 và pháp tuyến y=1-(x-1)/3, cắt tại A(1,1)
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f'(1)=3; hệ số góc pháp tuyến -1/3; hai đường vuông góc

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C09-B32-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Parabol y=x²-2x có nhưng chưa vẽ tiếp tuyến tại x=2

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thêm đường y=2x-4 qua (2,0), chấm tiếp điểm
- Thêm tiếp tuyến tại x=2 của y=x²−2x: y=2x−4 qua điểm (2,0).
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f'(2)=2; tiếp tuyến y=2x-4

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C09-B32-L3
ĐỢT MỚI — PARTIAL · IMAGE_COMPARISON: Đã thêm các đường ngang, nhưng lẫn Ox.

Cần làm để đạt: Xác minh hai tiếp tuyến y=±2 và xử lý scale/layer.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hàm bậc ba có nhưng thiếu hai tiếp tuyến ở điểm cực trị

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Tính f'=3x²-3, kẻ y=2 và y=-2 tại x=-1,+1
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Cực đại (-1,2), cực tiểu (1,-2); hai tiếp tuyến ngang

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C09-B33-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị x³ nhưng chưa có minh họa tính đổi độ cong hoặc tiếp tuyến

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đánh dấu điểm uốn O và tiếp tuyến y=0, không lẫn cực trị
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f''=6x đổi dấu tại 0; O là điểm uốn, không phải cực trị

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C09-B33-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Có tiếp tuyến qua điểm uốn.

Cần làm để đạt: Kiểm y=−3x+1.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Cubic x³-3x² nhưng hình điểm uốn và tiếp tuyến sai/thiếu

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Đánh dấu (1,-2), kẻ y=-3x+1; khác biệt rõ với trục Ox
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f''=6x-6, đổi dấu tại x=1; f'(1)=-3

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B02-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Parabol trên [0,4] có nhưng không chỉ giới hạn miền, mốc cực đại

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Chỉ render đoạn x∈[0,4], đầu đóng, cực đại tại x=2
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: y=-x²+4x, max 4 tại x=2, f(0)=f(4)=0

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B03-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Phân thức có nhánh nhưng TC xiên/ngang cần kiểm đúng với y=(2x+1)/(x-1)

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng TC đứng x=1, ngang y=2; thể hiện hai nhánh và giao
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f=2+3/(x-1); không nhầm TC xiên

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B03-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có tiệm cận xiên và đứng.

Cần làm để đạt: Kiểm x=1, y=x+1, hai nhánh không nối qua x=1.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hai nhánh và đường trục nhưng thiếu tiệm cận xiên y=x+1

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ đứng x=1 và xiên y=x+1 cho (x²+1)/(x-1)
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + singularities + domain. Tách miền thành các khoảng xác định liên thông; sampling từng khoảng, không nối qua tiệm cận/lỗ; thêm các lớp curve, asymptote, guide line, open/closed marker theo đề.
- Quy ước nét/nhãn: Không nối qua chỗ không xác định; tiệm cận đúng phương trình và style; các nhánh, điểm loại/điểm thuộc giữ đúng tọa độ.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f=x+1+2/(x-1); tiệm cận chính xác, không tự cho ngang

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B05-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình chữ nhật đơn không mô tả rõ tối ưu diện tích và hai biến

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Gắn x,10-x vào hai cạnh với điều kiện x∈(0,10), không in x tối ưu trước
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Chu vi 20, diện tích x(10-x), max25 tại x=5 (oracle nội bộ)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B05-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hình vuông đơn thay cho bài cắt bốn góc tấm 20×12 để gấp hộp

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng hình chữ nhật 20×12 với 4 góc vuông x×x được cắt; hình triển khai và hộp tùy yêu cầu
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: 0<x<6, hộp (20-2x)(12-2x) cao x, không làm chồng bốn ô

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C04-B11-L1
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ y=2x xuất hiện, không có hai nguyên hàm khác nhau

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ F1=x²,F2=x²+2 (cùng đạo hàm 2x); tránh vẽ đồ thị f thay vì F
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Integral / region diagram. Dùng path kín cho miền tích phân, tính các giao và cận; phân tách miền dương/âm khi cần, hatch đen-trắng; không đánh đồng tích phân có dấu với diện tích.
- Quy ước nét/nhãn: Miền tô chỉ nằm giữa đúng đường biên và cận; tính chất dấu/định hướng được giữ, không gắn kết quả tích phân nếu không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Hai parabol lệch Oy 2 đơn vị; F1'=F2'=2x

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C04-B11-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ đường cubic cơ sở, thiếu cặp nguyên hàm đối nhau theo hằng số

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ F_C=x³/3+C với C=-2,0,2
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Integral / region diagram. Dùng path kín cho miền tích phân, tính các giao và cận; phân tách miền dương/âm khi cần, hatch đen-trắng; không đánh đồng tích phân có dấu với diện tích.
- Quy ước nét/nhãn: Miền tô chỉ nằm giữa đúng đường biên và cận; tính chất dấu/định hướng được giữ, không gắn kết quả tích phân nếu không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Ba đồ thị tịnh tiến theo Oy, chênh C hằng

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C04-B12-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã xuất hiện vùng tô tích phân.

Cần làm để đạt: Kiểm miền đúng [0,2].
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ y=x², thiếu trục Ox và đường x=2 đóng miền cho tích phân

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Tô miền giữa y=x², Ox, x=0,x=2, chỉ trong [0,2]
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Integral / region diagram. Dùng path kín cho miền tích phân, tính các giao và cận; phân tách miền dương/âm khi cần, hatch đen-trắng; không đánh đồng tích phân có dấu với diện tích.
- Quy ước nét/nhãn: Miền tô chỉ nằm giữa đúng đường biên và cận; tính chất dấu/định hướng được giữ, không gắn kết quả tích phân nếu không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Diện tích 8/3; không vẽ như toàn miền vô hạn

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C04-B12-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã xuất hiện miền dương và âm.

Cần làm để đạt: Kiểm miền [−1,1] và dấu các miền.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Cubic trên Ox được vẽ nhưng miền dấu âm/dương chưa tô phân biệt

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Tô miền x∈[-1,0] dưới Ox và x∈[0,1] trên Ox bằng hai hatch khác
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Integral / region diagram. Dùng path kín cho miền tích phân, tính các giao và cận; phân tách miền dương/âm khi cần, hatch đen-trắng; không đánh đồng tích phân có dấu với diện tích.
- Quy ước nét/nhãn: Miền tô chỉ nằm giữa đúng đường biên và cận; tính chất dấu/định hướng được giữ, không gắn kết quả tích phân nếu không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Tích phân dấu có thể 0; tổng diện tích tuyệt đối 1/2

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C04-B13-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có hai curve và miền tô.

Cần làm để đạt: Kiểm giao (0,0),(2,4).
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đề yêu cầu miền giữa y=2x và y=x² nhưng hình chỉ đường thẳng

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ thêm parabol, tô miền giữa hai đồ thị 0≤x≤2
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Integral / region diagram. Dùng path kín cho miền tích phân, tính các giao và cận; phân tách miền dương/âm khi cần, hatch đen-trắng; không đánh đồng tích phân có dấu với diện tích.
- Quy ước nét/nhãn: Miền tô chỉ nằm giữa đúng đường biên và cận; tính chất dấu/định hướng được giữ, không gắn kết quả tích phân nếu không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Giao (0,0),(2,4), diện tích 4/3

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C04-B13-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ cung tròn phần tư, đề còn khối tròn xoay quanh Ox

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thể hiện miền phần tư x≥0,y≥0,x²+y²≤4; thêm mô tả khối/thiết diện nếu được phép
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: Integral / region diagram. Dùng path kín cho miền tích phân, tính các giao và cận; phân tách miền dương/âm khi cần, hatch đen-trắng; không đánh đồng tích phân có dấu với diện tích.
- Quy ước nét/nhãn: Miền tô chỉ nằm giữa đúng đường biên và cận; tính chất dấu/định hướng được giữ, không gắn kết quả tích phân nếu không được phép.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Diện tích π; thể tích bán cầu 16π/3, không vẽ như toàn cầu

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
III. Bảng xét dấu và bảng biến thiên
Bản v1.2 ưu tiên đọc “CẬP NHẬT ĐỢT MỚI” trong từng ID; các nhận xét v1.1 phía dưới là lịch sử.\n\nSố testcase rà ưu tiên trong nhóm: 6. Mọi mục dưới đây là nghi vấn ảnh/đề nghị sửa, chưa phải finding SVG chính thức.
T10-C06-B17-L1
ĐỢT MỚI — PARTIAL · IMAGE_COMPARISON: Bảng xét dấu vẫn rất khó đọc.

Cần làm để đạt: Dựng bảng x, f(x), các mốc 1,2 và các dấu +,-,+ đúng ô.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Bảng xét dấu biến thành các hàng chấm rời rạc, dấu ± và nghiệm không rõ

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng bảng dấu bằng primitive SVG trong Python: hàng x và f(x), vạch nghiệm, dấu +/− rõ và căn cột
- Đây là bảng xét dấu, không phải biểu đồ chấm; các nghiệm 1 và 2; dấu +,−,+ qua các khoảng.
- Vị trí đề nghị can thiệp: Native SVG mathematical-table renderer. Xây layout bảng theo hàng/cột và mốc toán học, không dùng scatter plot. Tính dấu đạo hàm và chiều biến thiên làm dữ liệu, sau đó vẽ separators, arrows, labels, infinity và undefined.
- Quy ước nét/nhãn: Bảng có đủ các hàng phải có; dấu/cột đúng thứ tự; mũi tên không đảo; không có overlap hay ký tự bị thay bằng dấu chấm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f(x)=x²-3x+2; nghiệm 1,2; dấu +,-,+

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B01-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có bảng biến thiên cùng cubic.

Cần làm để đạt: Kiểm mốc −1,1; cực trị ±2 và các mũi tên.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ có đồ thị x³-3x; đề còn yêu cầu bảng biến thiên

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng bảng biến thiên đồng bộ, mốc ±1 và chiều tăng/giảm
- Đề có bảng biến thiên và đồ thị y=x³−3x: không thể xem chỉ curve là đầy đủ. Bảng biến thiên theo x = −1,1.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Cực đại (-1,2), cực tiểu (1,-2); tăng/giảm đúng

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B01-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có bảng biến thiên cùng quartic.

Cần làm để đạt: Kiểm −1,0,1, hai cực tiểu −1 và cực đại 0.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị W nhưng thiếu bảng biến thiên và đánh dấu hai cực tiểu

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thêm bảng biến thiên với x=-1,0,1 và chiều biến thiên
- Đề có bảng biến thiên và đồ thị y=x⁴−2x²: mốc −1,0,1; cực tiểu hai bên và cực đại ở giữa.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f=x⁴-2x²; cực tiểu ±1 tại -1, cực đại 0 tại 0

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B02-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đồ thị cubic không giới hạn đúng [-2,2] và thiếu đánh dấu giá trị hai đầu

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Cắt đồ thị theo [-2,2], chấm -2,2 và các điểm tới hạn
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f(-2)=-1,f(-1)=3,f(1)=-1,f(2)=3; max=3,min=-1

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B04-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có bảng biến thiên.

Cần làm để đạt: Kiểm cực đại (0,2), cực tiểu (2,−2).
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Có cubic nhưng thiếu bảng biến thiên, nghiệm cực trị chính xác

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng bảng biến thiên riêng; các điểm tới hạn x=0,2
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: f=x³-3x²+2; cực đại (0,2), cực tiểu (2,-2)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T12-C01-B04-L3
Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Có cubic nhưng thiếu đường y=x và giao của hai đồ thị

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thêm đường y=x, điểm giao -2,0,2
- Không phát hành bản fix cho ca này cho tới khi fixture và contract xác nhận hình/số lượng đối tượng thực sự phải dựng.
- Vị trí đề nghị can thiệp: FunctionPlot + analytic features. Tính đạo hàm/điểm đặc biệt bằng số học hoặc SymPy làm oracle; tạo riêng đường tiếp tuyến, pháp tuyến, cực trị, vùng clip và bảng biến thiên nếu đề gọi; SVG là output đồ họa.
- Quy ước nét/nhãn: Đường tiếp tuyến chạm đúng tiếp điểm và có hệ số góc đúng; các đối tượng bắt buộc xuất hiện; không tự ghi nghiệm/cực trị nếu nhiệm vụ yêu cầu tự tìm.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: x³-3x=x ⇒ x=-2,0,2; giao (-2,-2),(0,0),(2,2)

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
IV. Đường tròn lượng giác
Bản v1.2 ưu tiên đọc “CẬP NHẬT ĐỢT MỚI” trong từng ID; các nhận xét v1.1 phía dưới là lịch sử.\n\nSố testcase rà ưu tiên trong nhóm: 6. Mọi mục dưới đây là nghi vấn ảnh/đề nghị sửa, chưa phải finding SVG chính thức.
T10-C03-B05-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có M,H, tia OM, cung 120° và hình chiếu.

Cần làm để đạt: Kiểm H=(-1/2,0) và marker vuông góc.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Chỉ có vòng tròn O-A; thiếu cung 120°, tia OM và chiếu Ox

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng tia OM ở góc phần tư II và cung quay 120°; nếu đề yêu cầu hình chiếu, dựng chân H
- Góc 120° có tia OM thuộc góc phần tư II, chân hình chiếu H ở trục Ox âm; cung có hướng.
- Vị trí đề nghị can thiệp: UnitCircle scene builder. Dựng đường tròn đơn vị ở hệ số tỉ lệ bằng nhau; tính terminal ray từ cos/sin góc; thêm oriented arcs, projections, ray layers và nhãn, chỉ khi đề/contract yêu cầu.
- Quy ước nét/nhãn: Tia cuối đúng góc phần tư, cung đúng chiều quay; hình chiếu đến đúng trục và vuông góc; cùng góc cuối chỉ có một điểm cuối.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: M=(-1/2,√3/2), H=(-1/2,0), mũi tên chiều dương góc

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T10-C03-B05-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có tam giác vuông OMH cho góc 150°.

Cần làm để đạt: Kiểm M=(-√3/2,1/2), H=(-√3/2,0).
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Có tia góc 150° nhưng thiếu hình chiếu H và tam giác OMH

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Thêm đường vuông góc từ M tới Ox, đánh dấu H và góc, giữ hình không lộ số đo suy ra ngoài yêu cầu
- Góc 150° có M tại (-√3/2,1/2), H=(-√3/2,0); đoạn MH phải vuông góc Ox.
- Vị trí đề nghị can thiệp: UnitCircle scene builder. Dựng đường tròn đơn vị ở hệ số tỉ lệ bằng nhau; tính terminal ray từ cos/sin góc; thêm oriented arcs, projections, ray layers và nhãn, chỉ khi đề/contract yêu cầu.
- Quy ước nét/nhãn: Tia cuối đúng góc phần tư, cung đúng chiều quay; hình chiếu đến đúng trục và vuông góc; cùng góc cuối chỉ có một điểm cuối.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: M=(-√3/2,1/2), H=(-√3/2,0); H thuộc Ox âm; tam giác OMH vuông

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C01-B01-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có tia cuối 5π/6.

Cần làm để đạt: Kiểm góc phần tư II và nhãn.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Đường tròn chuẩn thiếu điểm góc 5π/6

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ tia góc 150°/điểm M tại (-√3/2,1/2), cung tăng góc
- Góc 5π/6 có terminal ray hướng góc phần tư II, không chỉ vòng tròn có bán kính OA.
- Vị trí đề nghị can thiệp: UnitCircle scene builder. Dựng đường tròn đơn vị ở hệ số tỉ lệ bằng nhau; tính terminal ray từ cos/sin góc; thêm oriented arcs, projections, ray layers và nhãn, chỉ khi đề/contract yêu cầu.
- Quy ước nét/nhãn: Tia cuối đúng góc phần tư, cung đúng chiều quay; hình chiếu đến đúng trục và vuông góc; cùng góc cuối chỉ có một điểm cuối.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: M ở góc phần tư II, không nhầm góc 30°

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C01-B01-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có cung và tia chung cho hai góc đồng vị.

Cần làm để đạt: Kiểm chiều âm −π/3 và chiều dương 5π/3.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Hai góc -π/3 và 5π/3 chưa thể hiện tia cuối/cung

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ hai cung có hướng (hoặc chú giải), cùng tia kết thúc
- Hai góc −π/3 và 5π/3 là hai cung đi khác chiều/khác số vòng nhưng cùng tia cuối.
- Vị trí đề nghị can thiệp: UnitCircle scene builder. Dựng đường tròn đơn vị ở hệ số tỉ lệ bằng nhau; tính terminal ray từ cos/sin góc; thêm oriented arcs, projections, ray layers và nhãn, chỉ khi đề/contract yêu cầu.
- Quy ước nét/nhãn: Tia cuối đúng góc phần tư, cung đúng chiều quay; hình chiếu đến đúng trục và vuông góc; cùng góc cuối chỉ có một điểm cuối.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Tia cuối tại (1/2,-√3/2); không tạo hai điểm cuối khác nhau

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C01-B02-L1
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có các cung và tia cho 30°+60°.

Cần làm để đạt: Kiểm tia cuối ở Oy dương.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Mẫu chỉ có vòng tròn mặc định, thiếu hai góc 30° và 60°

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Vẽ OA, hai tia cuối và cung cộng góc; ghi tổng ở Oy khi role cho phép
- Hai cung 30° và 60° được đặt nối tiếp theo chiều dương; tia cuối 90° trên Oy dương, không lộ phép cộng bằng chữ nếu đề để học sinh tự tìm.
- Vị trí đề nghị can thiệp: UnitCircle scene builder. Dựng đường tròn đơn vị ở hệ số tỉ lệ bằng nhau; tính terminal ray từ cos/sin góc; thêm oriented arcs, projections, ray layers và nhãn, chỉ khi đề/contract yêu cầu.
- Quy ước nét/nhãn: Tia cuối đúng góc phần tư, cung đúng chiều quay; hình chiếu đến đúng trục và vuông góc; cùng góc cuối chỉ có một điểm cuối.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: 30°+60°=90°; tia cuối trục Oy dương

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
T11-C01-B02-L3
ĐỢT MỚI — IMPROVED · IMAGE_COMPARISON: Đã có ba tia 30°/45°/75°.

Cần làm để đạt: Kiểm vị trí từng tia, nhãn không va chạm.
Đề nghị sửa/hạn chế ở v1.1 ngay bên dưới là lịch sử; ưu tiên nội dung cập nhật này. Không giao lại việc thêm phần tử đã có.

Quan sát tại ảnh báo cáo được cung cấp (không mặc định còn đúng ở build hiện tại; cần xác minh SVG gốc): Vòng tròn mặc định, thiếu ba tia góc 30°,45°,75°

Sửa cụ thể cho native Python/SVG:
- Hướng sửa có tính đặc thù của testcase: Dựng các tia, phân biệt cung alpha,beta,alpha+beta
- Tia 30°,45°,75° và các cung có thứ tự góc chính xác, không thay bằng vòng tròn mẫu.
- Vị trí đề nghị can thiệp: UnitCircle scene builder. Dựng đường tròn đơn vị ở hệ số tỉ lệ bằng nhau; tính terminal ray từ cos/sin góc; thêm oriented arcs, projections, ray layers và nhãn, chỉ khi đề/contract yêu cầu.
- Quy ước nét/nhãn: Tia cuối đúng góc phần tư, cung đúng chiều quay; hình chiếu đến đúng trục và vuông góc; cùng góc cuối chỉ có một điểm cuối.
Oracle nội bộ — kiểm toán học, không xuất nguyên văn lên hình học sinh: Tất cả trong góc phần tư I, thứ tự tia 30<45<75

Điều kiện đối chiếu trước khi xác nhận sửa đạt: so đối tượng bắt buộc theo must_render, quan hệ trong must_hold, chống lộ must_not_reveal; xác minh hình học/tọa độ gốc, chi tiết stroke SVG và crop phóng lớn. Chỉ xác nhận nếu ảnh sau sửa và kiểm tra máy đều phù hợp, không chỉ vì 'có SVG'.

Regression đề nghị: ít nhất 1 testcase cùng primitive (cùng chóp/đồ thị/bảng/lượng giác) để bảo đảm không làm hỏng nhãn, nét hoặc quan hệ vốn đúng.
D.1. Ma trận trạng thái so sánh đợt mới (không phải review_status evaluator)
Chỉ sử dụng cờ so sánh để QA định tuyến công việc:
- IMPROVED: object cần thiết đã hiện thêm; vẫn phải kiểm toán học, style, SVG.
- PARTIAL: cải thiện có thật nhưng vẫn thiếu phần tử/ngữ nghĩa trọng yếu.
- REGRESSION: tính năng có ở ảnh trước nhưng ở ảnh mới không thấy.
- Các ID không có dòng cập nhật: NEEDS_SVG_REVIEW, không có nghĩa đã ổn hoặc chưa thay đổi.
Các cờ trên là nhãn phụ cho tài liệu, không ghi đè GAP hay UNVERIFIED trong evaluator.
E. Checklist xác nhận sau khi dev sửa
Gate	Chỉ tiêu	Cách đối chiếu
G0 Fixture	Đúng ID, không tráo hình/đề	So catalog và case_sha256
G1 Contract	Hợp đồng hiển thị hợp lệ	must_render, must_hold, must_not_reveal, contract_sha256
G2 Geometry	Toán và cấu trúc hình đúng	Tính toán Python độc lập và geometric assertions
G3 Semantics	Đủ đối tượng, không lộ kết quả	Inspect scene graph và SVG data-role
G4 SVG	Không sai style, clipping/overlap	SVG DOM checks + ảnh phóng lớn
G5 Evidence	Hash, build, reviewer có đủ	Gate hiện có: kiểm case/SVG hash theo code đã mô tả; contract hash là yêu cầu bổ sung và phải xác nhận triển khai
G6 Regression	Không làm hỏng ca cùng primitive	Rerun benchmark theo nhóm


Tài liệu này không tự cấp PASS và không thay đổi enum GAP / UNVERIFIED của hệ thống hiện tại.
F. Gợi ý thứ tự sửa để tối ưu độ bao phủ
1. 3D hidden-line segmentation + projection/foot-point: chọn một hộp và một chóp làm baseline; áp vào loạt 3D trước khi tối ưu nhãn.
2. Graph scene completeness: sửa lỗ/tiệm cận/second curve; kế đến tiếp tuyến và miền tô.
3. Mathematical table primitives: fix bảng dấu và bảng biến thiên trước khi mở rộng sang nhiều dạng.
4. Unit-circle angle scene: dựng tia cuối + cung có hướng + hình chiếu; loại fallback vòng tròn trơn.
5. Rerun 4 nhóm và update evidence. Những testcase còn lại ngoài 4 nhóm không mặc nhiên PASS; tiếp tục dùng checklist 158 ID trong file v2.