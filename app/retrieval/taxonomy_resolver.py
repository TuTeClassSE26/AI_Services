"""Standardized High School Math Taxonomy Resolver and Validator for AI Essay Grading & RAG.

Provides normalized mapping for:
- Subject (Toán)
- Grades (10, 11, 12)
- Topics & Chapters
- Problem Types & canonical method taxonomy
- Taxonomy Version provenance
"""

import logging

logger = logging.getLogger(__name__)

TAXONOMY_VERSION = "taxonomy-math-vn-v1.0"

# Standard Vietnam High School Math Topics & Canonical Problem Types for Grade 10
MATH_GRADE_10_TAXONOMY: dict[str, list[str]] = {
    "Mệnh đề và Tập hợp": [
        "Mệnh đề và mệnh đề phủ định",
        "Tập hợp và các phép toán trên tập hợp",
    ],
    "Bất phương trình và Hệ bất phương trình bậc nhất hai ẩn": [
        "Biểu diễn miền nghiệm của bất phương trình bậc nhất hai ẩn",
        "Hệ bất phương trình bậc nhất hai ẩn và bài toán quy hoạch tuyến tính",
    ],
    "Hàm số bậc hai và đồ thị": [
        "Khảo sát sự biến thiên và vẽ đồ thị hàm số bậc hai",
        "Tìm tham số liên quan đến đồ thị và điểm đặc biệt của hàm số bậc hai",
        "Ứng dụng hàm số bậc hai vào bài toán thực tế",
    ],
    "Bất phương trình bậc hai một ẩn": [
        "Xét dấu tam thức bậc hai",
        "Giải bất phương trình bậc hai",
        "Tìm tham số m để bất phương trình nghiệm đúng với mọi x",
        "Phương trình quy về phương trình bậc hai chứa căn",
    ],
    "Hệ thức lượng trong tam giác": [
        "Định lý cosin và định lý sin trong tam giác",
        "Tính diện tích tam giác và bán kính đường tròn ngoại tiếp, nội tiếp",
        "Giải tam giác và ứng dụng thực tế",
    ],
    "Vectơ và các phép toán": [
        "Định nghĩa vectơ, vectơ cùng phương, cùng hướng",
        "Tổng và hiệu của hai vectơ",
        "Tích của một số với một vectơ",
        "Tọa độ của vectơ và tọa độ của điểm",
        "Tích vô hướng của hai vectơ và ứng dụng tính góc, khoảng cách",
    ],
    "Phương pháp tọa độ trong mặt phẳng": [
        "Phương trình đường thẳng trong mặt phẳng",
        "Vị trí tương đối giữa hai đường thẳng, góc và khoảng cách",
        "Phương trình đường tròn",
        "Phương trình đường elip, hypebol, parabol",
    ],
    "Đại số tổ hợp": [
        "Quy tắc cộng và quy tắc nhân",
        "Hoán vị, chỉnh hợp và tổ hợp",
        "Khai triển nhị thức Newton",
    ],
    "Một số yếu tố thống kê và xác suất": [
        "Số gần đúng và sai số",
        "Các số đặc trưng đo xu thế trung tâm và độ phân tán",
        "Biến cố và tính xác suất theo định nghĩa cổ điển",
    ],
}

MATH_GRADE_11_TAXONOMY: dict[str, list[str]] = {
    "Hàm số lượng giác và phương trình lượng giác": [
        "Khảo sát hàm số lượng giác",
        "Giải phương trình lượng giác cơ bản và nâng cao",
    ],
    "Dãy số, cấp số cộng và cấp số nhân": [
        "Dãy số và tính chất",
        "Cấp số cộng",
        "Cấp số nhân",
    ],
    "Các số đặc trưng đo xu thế trung tâm của mẫu số liệu ghép nhóm": [
        "Số trung bình, mốt, trung vị của mẫu số liệu ghép nhóm",
        "Tứ phân vị của mẫu số liệu ghép nhóm",
    ],
    "Xác suất": [
        "Biến cố hợp, biến cố giao, biến cố độc lập",
        "Công thức cộng và công thức nhân xác suất",
    ],
}

MATH_GRADE_12_TAXONOMY: dict[str, list[str]] = {
    "Ứng dụng đạo hàm để khảo sát và vẽ đồ thị hàm số": [
        "Tính đơn điệu và cực trị của hàm số",
        "Giá trị lớn nhất và giá trị nhỏ nhất của hàm số",
        "Tiệm cận của đồ thị hàm số",
    ],
    "Vectơ và hệ tọa độ trong không gian": [
        "Vectơ trong không gian",
        "Hệ tọa độ Oxyz",
        "Biểu diễn tọa độ điểm và vectơ trong không gian",
    ],
    "Các số đặc trưng đo độ phân tán của mẫu số liệu ghép nhóm": [
        "Khoảng biến thiên và khoảng tứ phân vị của mẫu số liệu ghép nhóm",
        "Phương sai và độ lệch chuẩn của mẫu số liệu ghép nhóm",
    ],
    "Biến ngẫu nhiên rời rạc và các số đặc trưng": [
        "Biến ngẫu nhiên rời rạc và bảng phân bố xác suất",
        "Các số đặc trưng của biến ngẫu nhiên rời rạc (Kỳ vọng, Phương sai, Độ lệch chuẩn)",
        "Tính xác suất và các số đặc trưng trong bài toán thực tế thống kê",
    ],
}

# Synonyms & alias normalization for fuzzy matching
PROBLEM_TYPE_ALIASES: dict[str, str] = {
    "giai bat phuong trinh bac hai": "Giải bất phương trình bậc hai",
    "giai bpt bac 2": "Giải bất phương trình bậc hai",
    "bất phương trình bậc hai": "Giải bất phương trình bậc hai",
    "dấu tam thức bậc hai": "Xét dấu tam thức bậc hai",
    "xet dau tam thuc": "Xét dấu tam thức bậc hai",
    "tim tham so m de bpt nghiem dung voi moi x": "Tìm tham số m để bất phương trình nghiệm đúng với mọi x",
    "dinh ly cosin": "Định lý cosin và định lý sin trong tam giác",
    "dinh ly sin": "Định lý cosin và định lý sin trong tam giác",
    "he thuc luong": "Định lý cosin và định lý sin trong tam giác",
    "phuong trinh quy ve bac hai chua can": "Phương trình quy về phương trình bậc hai chứa căn",
    "pt chua can": "Phương trình quy về phương trình bậc hai chứa căn",
}

GENERIC_DISALLOWED_PROBLEM_TYPES = {
    "phương pháp",
    "phương pháp giải toán",
    "phương pháp giải",
    "lỗi sai thường gặp",
    "lỗi thường gặp",
    "lỗi sai",
    "general",
    "chưa xác định",
    "bài toán",
    "giải bài toán",
}


class MathTaxonomyResolver:
    """Resolves and validates subject, grade, topic, problem_type against the canonical math taxonomy."""

    def __init__(self, taxonomy_version: str = TAXONOMY_VERSION) -> None:
        self._taxonomy_version = taxonomy_version

    @property
    def taxonomy_version(self) -> str:
        """Return the taxonomy version used for metadata normalization."""
        return self._taxonomy_version

    def is_generic_disallowed(self, problem_type: str | None) -> bool:
        """Check if a problem_type string is generic or prohibited in production."""
        if not problem_type or not problem_type.strip():
            return True
        normalized = problem_type.strip().lower()
        return normalized in GENERIC_DISALLOWED_PROBLEM_TYPES

    def deduce_topic(
        self, raw_problem: str, grade: int = 10, current_topic: str | None = None
    ) -> str:
        """Deduce a precise canonical topic from problem text if topic is generic/missing."""
        if current_topic and current_topic.strip() not in (
            "",
            "Tổng hợp",
            "Chưa xác định",
            "General",
            "Khác",
        ):
            return current_topic.strip()

        problem_lower = raw_problem.lower()

        # Keywords matching for Statistics & Discrete Random Variables
        if any(
            w in problem_lower
            for w in [
                "biến ngẫu nhiên",
                "kỳ vọng",
                "phân bố xác suất",
                "kỳ vọng e(",
                "phương sai v(",
            ]
        ):
            return "Biến ngẫu nhiên rời rạc và các số đặc trưng"

        if any(
            w in problem_lower
            for w in [
                "thời gian sử dụng",
                "thống kê",
                "số trung bình",
                "trung vị",
                "mốt",
                "phương sai",
                "độ lệch chuẩn",
                "bảng",
                "mẫu số liệu",
            ]
        ):
            if grade == 12 or "biến ngẫu nhiên" in problem_lower:
                return "Biến ngẫu nhiên rời rạc và các số đặc trưng"
            elif grade == 11:
                return "Các số đặc trưng đo xu thế trung tâm của mẫu số liệu ghép nhóm"
            else:
                return "Các số đặc trưng đo xu thế trung tâm và độ phân tán"

        if any(w in problem_lower for w in ["xác suất", "biến cố"]):
            return "Xác suất"

        if any(
            w in problem_lower
            for w in ["tam thức", "bất phương trình bậc hai", "xét dấu"]
        ):
            return "Bất phương trình bậc hai một ẩn"

        if any(w in problem_lower for w in ["vectơ", "tọa độ"]):
            return "Vectơ và các phép toán"

        return (
            current_topic.strip()
            if current_topic
            else "Biến ngẫu nhiên rời rạc và các số đặc trưng"
        )

    def resolve(
        self,
        subject: str,
        grade: int,
        topic: str | None,
        problem_type: str | None,
        method_name: str | None = None,
    ) -> tuple[bool, str | None, str | None, list[str]]:
        """Resolve topic and problem_type against canonical taxonomy.

        Returns:
            (is_valid, resolved_topic, resolved_problem_type, errors)
        """
        errors: list[str] = []
        if subject.strip() != "Toán":
            # For non-math or general subjects, check only non-emptiness
            if not problem_type or self.is_generic_disallowed(problem_type):
                errors.append(
                    f"Subject '{subject}' has invalid or generic problem_type: {problem_type}."
                )
                return False, topic, None, errors
            return True, topic, problem_type.strip(), []

        # Validate math grade
        if grade not in (10, 11, 12):
            errors.append(
                f"Grade {grade} is outside supported high school math range (10, 11, 12)."
            )
            return False, topic, None, errors

        # Problem type resolution
        candidate_pt = problem_type.strip() if problem_type else None
        if not candidate_pt and method_name:
            # Check if method_name contains a recognizable taxonomy alias
            candidate_pt = method_name.strip()

        if self.is_generic_disallowed(candidate_pt):
            errors.append(
                f"Generic problem_type '{candidate_pt}' is disallowed in production. "
                "Must specify a specific canonical problem type."
            )
            return False, topic, None, errors

        # Check alias normalization
        if candidate_pt:
            normalized_key = candidate_pt.lower().replace("-", " ").strip()
            if normalized_key in PROBLEM_TYPE_ALIASES:
                candidate_pt = PROBLEM_TYPE_ALIASES[normalized_key]

        # Resolve topic & canonical existence
        resolved_topic = topic
        canonical_topics = MATH_GRADE_10_TAXONOMY
        if grade == 11:
            canonical_topics = MATH_GRADE_11_TAXONOMY
        elif grade == 12:
            canonical_topics = MATH_GRADE_12_TAXONOMY

        if not resolved_topic and candidate_pt:
            for t_name, pt_list in canonical_topics.items():
                if any(
                    candidate_pt.lower() in p.lower()
                    or p.lower() in candidate_pt.lower()
                    for p in pt_list
                ):
                    resolved_topic = t_name
                    break

        return True, resolved_topic, candidate_pt, errors
