# TỔNG QUAN KIẾN TRÚC VÀ LUỒNG CHẤM TỰ LUẬN (ESSAY GRADING & RAG BAREM)

Tài liệu này tổng hợp toàn bộ quy trình vận hành, danh sách API Backend và Giao diện UI cho toàn bộ chu trình: **Soạn Barem -> Học sinh Nộp bài & Xử lý lưu trữ -> Chấm bài bằng AI -> Giáo viên duyệt điểm**.

---

## 🌟 1. KỊCH BẢN CHUẨN HOÀN HẢO (HAPPY CASE FLOW)

Happy Case là luồng chuẩn mực, mượt mà nhất khi mọi khâu đều có đầy đủ thông tin:

```
[GV Tạo Đề & Barem]                 [Học Sinh Nộp Bài]                 [Chấm & Trả Bài Tự Động]
       │                                    │                                    │
 1. Chọn Buổi học                     4. Nộp bài gõ chữ                   6. Hết giờ: GV bấm 1 nút
    (Lớp 10, Bài 1, Mệnh đề)             hoặc Chụp ảnh                       "Chấm toàn bộ cả lớp"
       │                                    │                                    │
 2. Bấm "Gợi ý Barem AI"              5. Hệ thống lưu S3/DB               7. RabbitMQ chia việc chấm ngầm
    (RAG bốc đúng SGK Bài 1)             & OCR ra công thức                  (Khớp 100% Barem GV)
       │                                    │                                    │
 3. GV duyệt & bấm "Lưu"              (Chờ hết giờ nộp)                  8. Bảng điểm xanh mướt (✅)
    (Khóa Barem chính thức)                                                 GV bấm 1 nút "Công bố điểm"
```

### Chi tiết 4 bước trong Happy Case:
1. **Bước 1 (Soạn đề)**: Giáo viên tạo câu hỏi tự luận, chọn Buổi học áp dụng $\rightarrow$ Bấm nút **"Gợi ý Barem bằng AI"** $\rightarrow$ RAG tra đúng SGK bài đó và điền sẵn khung mốc điểm chuẩn $\rightarrow$ Giáo viên bấm **"Lưu Barem"** (Khóa thành Barem chính thức).
2. **Bước 2 (Nộp bài)**: Học sinh làm bài xong chụp ảnh hoặc gõ chữ nộp lên $\rightarrow$ Hệ thống lưu trữ an toàn, bóc tách công thức toán chuẩn xác.
3. **Bước 3 (Chấm bài)**: Hết giờ thi, Giáo viên bấm **"🚀 Chấm toàn bộ cả lớp"** $\rightarrow$ Đẩy vào **RabbitMQ** $\rightarrow$ AI chấm ngầm từng học sinh theo đúng Barem chính thức của GV $\rightarrow$ Điểm số, tích xanh ✅, nhận xét lỗi sai được cập nhật tự động.
4. **Bước 4 (Duyệt & Trả bài)**: Giáo viên mở bảng điểm cả lớp, thấy toàn bộ bài chấm chuẩn xác, không có cảnh báo $\rightarrow$ Bấm nút **"Công bố điểm cho học sinh"**.

---

## 2. NGUYÊN TẮC HOẠT ĐỘNG CỐT LÕI (NGHIỆP VỤ)

1. **Xử lý & Lưu bài làm học sinh (Text hoặc Ảnh chụp/OCR)**:
   - Học sinh có thể gõ trực tiếp văn bản (hoặc công thức LaTeX) HOẶC chụp ảnh bài làm trên giấy nộp lên.
   - Hệ thống lưu file ảnh gốc lên Cloud Storage (S3/MinIO), trích xuất văn bản/bước làm qua OCR $\rightarrow$ Lưu cấu trúc vào Database để AI sẵn sàng chấm.
2. **Barem của Giáo viên là chuẩn cao nhất**:
   - Nếu giáo viên đã có sẵn barem $\rightarrow$ Hệ thống bắt buộc lấy barem đó làm chính để chấm. RAG chỉ tìm thêm các cách giải khác trong SGK để hỗ trợ (nếu học sinh giải cách khác sáng tạo thì vẫn nhận diện được để chấm).
3. **Tự động hỗ trợ khi chưa có Barem (Fallback)**:
   - Nếu giáo viên quên chưa tạo barem $\rightarrow$ Hệ thống tự tìm bài toán tương đương trong SGK dựa theo **thông tin buổi học mà bài tập áp dụng** để sinh barem tạm thời và chấm ngay.
   - **Bắt buộc bật cảnh báo rủi ro màu vàng** trên giao diện để nhắc nhở giáo viên xem lại.
4. **Sửa Barem thì được quyền Chấm lại (Re-grade)**:
   - Khi giáo viên chỉnh sửa lại barem $\rightarrow$ Hệ thống sẽ hỏi giáo viên có muốn chấm lại toàn bộ bài của cả lớp hay không. Nếu có, hệ thống sẽ đẩy vào hàng đợi **RabbitMQ** để chấm lại ngầm dưới nền.

---

## 3. BẢNG DANH SÁCH API (BACKEND)

### A. Nhóm API Nộp Bài & Xử Lý Lưu Trữ Bài Làm (Học Sinh & OCR)

| API Endpoint | Phương thức & Dữ liệu truyền nhận | Mục đích thực tế |
| :--- | :--- | :--- |
| **`POST /api/v1/submissions/submit`**<br>*(Backend C# / .NET)* | **Gửi**: `student_id`, `assignment_id`, câu trả lời dạng chữ HOẶC link ảnh bài làm chụp trên giấy.<br>**Nhận**: `submission_id` xác nhận nộp bài thành công. | Nhận bài nộp của học sinh, lưu thông tin vào bảng `StudentSubmissions` và upload ảnh lên Cloud Storage. |
| **`POST /api/v1/content_processing/ocr-student-answer`**<br>*(AI Service - nếu nộp bằng ảnh)* | **Gửi**: File ảnh bài làm / Link S3.<br>**Nhận**: Text bài làm được chuẩn hóa công thức Toán + danh sách các dòng/bước làm (`student_steps`). | Xử lý nhận diện chữ viết tay từ ảnh chụp bài làm của học sinh sang dạng text/LaTeX để AI có thể đọc và chấm được. |

---

### B. Nhóm API Quản lý Barem (Tạo, Sửa, RAG Gợi ý)

| API Endpoint | Phương thức & Dữ liệu truyền nhận | Mục đích thực tế |
| :--- | :--- | :--- |
| **`POST /api/v1/essay_grading/generate-rubric`** | **Gửi**: Đề bài + **Thông tin buổi học mà bài tập áp dụng** (Tên bài, Chương, Mục tiêu).<br>**Nhận**: Barem gợi ý từ RAG + AI (các bước giải chuẩn, đáp án, điểm từng bước). | RAG tra cứu chính xác bài học trong SGK để điền sẵn khung barem chuẩn, giáo viên không phải tự gõ từ đầu. |
| **`POST /api/v1/rubrics`**<br>hoặc **`PUT /api/v1/rubrics/{id}`** | **Gửi**: Danh sách các bước chấm (thêm/sửa/xóa bước, sửa điểm) + Thông tin buổi học áp dụng.<br>**Nhận**: Barem hoàn chỉnh đã lưu. | Cho phép giáo viên tự gõ barem bằng tay hoặc chỉnh sửa lại gợi ý của AI cho đúng ý đồ sư phạm. |
| **`POST /api/v1/rubrics/{id}/confirm-and-regrade`** | **Gửi**: Mã barem + Lựa chọn `apply_regrade: true/false`.<br>**Nhận**: Trạng thái xác nhận (và đẩy event vào RabbitMQ nếu có chấm lại). | Khóa barem thành "Chính thức" để tắt cảnh báo rủi ro; đồng thời kích hoạt chấm lại toàn bộ các bài đã nộp (nếu GV chọn). |

---

### C. Nhóm API Chấm Bài Tự Luận (3 Hình thức Action)

| Hình thức Chấm | API Endpoint | Cách xử lý & Dữ liệu | Mục đích thực tế |
| :--- | :--- | :--- | :--- |
| **Action 1: Chấm 1 câu cụ thể** | **`POST /api/v1/essay_grading/evaluate-single-question`** | **Xử lý**: Trực tiếp (Sync, 1-2s).<br>**Gửi**: Bài làm 1 câu + Barem (nếu có) + Thông tin buổi học.<br>**Nhận**: Điểm từng bước, nhận xét lỗi sai, **cảnh báo nếu câu này chưa có barem chính thức**. | Dành cho giáo viên khi đang xem bài và muốn bấm nút **"Chấm thử câu này bằng AI"** để thấy ngay kết quả. |
| **Action 2: Chấm toàn bộ câu của 1 học sinh** | **`POST /api/v1/essay_grading/grade-submission`** | **Xử lý**: Trực tiếp (Sync).<br>**Gửi**: Mã bài nộp + Tất cả các câu tự luận của học sinh đó.<br>**Nhận**: Bảng điểm tổng và chi tiết từng câu của học sinh. | Dành cho giáo viên khi mở bài của 1 học sinh và bấm nút **"Chấm toàn bộ bài này"** trước khi trả bài. |
| **Action 3: Chấm hàng loạt cả lớp** | **`POST /api/v1/essay_grading/batch-grade-job`** | **Xử lý**: Bất đồng bộ qua **RabbitMQ Queue**.<br>**Gửi**: Mã bài tập/Đề thi của cả lớp.<br>**Nhận**: Mã tiến trình (`job_id`) để theo dõi trạng thái. | Hết giờ nộp bài, giáo viên bấm **"Chấm toàn bộ cả lớp"**. Hệ thống đẩy vào RabbitMQ để xử lý ngầm, tránh treo web. |

---

## 4. BẢNG GIAO DIỆN (FRONTEND UI)

| Màn hình | Thành phần giao diện cần có | Mục đích thực tế |
| :--- | :--- | :--- |
| **1. Màn hình Nộp bài (Dành cho Học sinh)** | • Khung soạn thảo văn bản / công thức toán.<br>• Nút **Tải ảnh bài làm** (hỗ trợ chụp từ điện thoại hoặc upload file).<br>• Nút **"Nộp bài thi"** kèm trạng thái đã lưu bài. | Giúp học sinh làm bài và nộp bài dễ dàng bằng cả hình thức gõ chữ hoặc viết giấy chụp ảnh. |
| **2. Màn hình Soạn đề & Barem (Giáo viên)** | • **Thông tin buổi học mà bài tập áp dụng**: Hiển thị sẵn Tên bài, Chương của buổi học.<br>• Nút **"Tự tạo Barem"** & Nút **"Gợi ý bằng AI"**.<br>• Bộ công cụ **Sửa Barem (Rubric Editor)**: Thêm/xóa bước, chỉnh sửa điểm.<br>• Nút **"Lưu & Chốt Barem chính thức"**.<br>• *Pop-up khi sửa barem*: *"Bạn có muốn chấm lại toàn bộ bài đã nộp theo Barem mới này không?"* | Giúp giáo viên toàn quyền tạo mới, nhờ AI gợi ý, hoặc chỉnh sửa barem theo ý muốn trước/trong khi phát đề. |
| **3. Màn hình Chấm bài 1 Học sinh (Giáo viên)**<br>*(Dành cho Action 1 & Action 2)* | • Nút **"Chấm AI câu này"** (Action 1) cạnh mỗi câu.<br>• Nút **"Chấm toàn bộ bài này"** (Action 2) ở đầu trang.<br>• **Ảnh gốc bài làm + Bản text OCR đối chiếu** (nếu học sinh nộp bằng ảnh).<br>• **Banner cảnh báo màu vàng**: *"Chưa có Barem chính thức. AI đang tạm dùng kiến thức từ [Tên bài học] để chấm"**.<br>• Bảng chấm đối chiếu: Tích xanh ✅ (đạt) / đỏ ❌ (sai) từng bước.<br>• **Ô nhập điểm thực tế của GV**: Cho phép sửa đè điểm số nếu AI chấm chưa chuẩn. | Giúp giáo viên chấm siêu nhanh, xem được cả ảnh gốc và bản AI dịch, có cảnh báo rõ ràng khi AI tự phỏng đoán tiêu chí. |
| **4. Màn hình Danh sách Nộp bài Cả lớp (Giáo viên)**<br>*(Dành cho Action 3 & Re-grade)* | • Nút to nổi bật: **"🚀 Chấm AI toàn bộ cả lớp"** (Bắn vào RabbitMQ).<br>• **Thanh tiến độ Real-time**: *"Đang chấm: 25/40 học sinh..."* (hoặc *"Đang chấm lại theo Barem mới: 10/40 học sinh..."*).<br>• Bộ lọc trạng thái: *Đã chấm xong*, *Cần giáo viên duyệt lại (do chưa có Barem gốc)*. | Giúp giáo viên theo dõi tiến độ chấm hàng loạt hoặc tiến độ chấm lại cả lớp khi vừa sửa đổi barem. |

---

## 5. TÓM TẮT DÒNG CHẢY DỮ LIỆU ĐẦY ĐỦ (END-TO-END WORKFLOW)

```
[BƯỚC 1: GIÁO VIÊN SOẠN ĐỀ] 
    │
    ├── (Cách 1: Tự gõ barem) ──> Lưu Barem chính thức
    └── (Cách 2: Bấm "Gợi ý AI") ──> RAG lấy đúng SGK theo Buổi học ──> GV duyệt & sửa ──> Lưu Barem
          
[BƯỚC 2: HỌC SINH NỘP BÀI & HỆ THỐNG XỬ LÝ LƯU TRỮ]
    │
    ├── Nộp chữ/LaTeX ───> Lưu vào Database (StudentSubmissions / SubmissionAnswers)
    └── Nộp ảnh chụp ────> Lưu ảnh S3 ──> AI OCR bóc tách từng dòng chữ/công thức ──> Lưu vào Database

[BƯỚC 3: CHẤM BÀI BẰNG AI]
    │
    ├── [HAPPY CASE]: Có Barem chính thức ──> Chấm chuẩn 100% theo GV (+ nhận diện cách giải khác)
    └── [FALLBACK]:   Chưa có Barem ───────> Tự sinh Barem tạm thời + Bật Banner Cảnh Báo màu vàng cho GV
    
[BƯỚC 4: GIÁO VIÊN SỬA BAREM & CHẤM LẠI]
    │
    └── Bật Pop-up: "Có chấm lại cả lớp không?" 
             ├── [CÓ] ──> Bắn event vào RabbitMQ ──> Chấm lại ngầm & Cập nhật điểm mới cả lớp
             └── [KHÔNG] ──> Chỉ áp dụng barem mới cho các bài nộp về sau
```
