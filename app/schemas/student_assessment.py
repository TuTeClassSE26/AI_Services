"""Schemas for AI prose comments over backend-computed student assessment numbers."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class StudentAssessmentCommentRequest(_CamelModel):
    """Backend-computed assessment numbers sent in for a prose comment."""

    input: dict[str, Any]


class CommentBullet(_CamelModel):
    """One strength or improvement bullet in the comment."""

    noi_dung: str = Field(alias="noiDung")
    nhan: str | None = None
    bang_chung: str = Field(alias="bangChung")
    nhan_xet: str = Field(alias="nhanXet")


class PaceComment(_CamelModel):
    """Comment on how often the student repeats the same work."""

    kieu_lap_lai: str | None = Field(default=None, alias="kieuLapLai")
    so_bai_lap_lai: int | None = Field(default=None, alias="soBaiLapLai")
    nhan_xet: str = Field(alias="nhanXet")


class ErrorComment(_CamelModel):
    """Comment on the student's recurring error pattern."""

    hay_gap: str | None = Field(default=None, alias="hayGap")
    muc_do_bang_chung: str | None = Field(default=None, alias="mucDoBangChung")
    bang_chung: str | None = Field(default=None, alias="bangChung")
    nhan_xet: str = Field(alias="nhanXet")


class TrendBullet(_CamelModel):
    """One trend note. ``key`` replaces open-ended dict keys (OpenAI forbids additionalProperties)."""

    key: str
    nhan: str | None = None
    chenh_lech: float | None = Field(default=None, alias="chenhLech")
    nhan_xet: str = Field(alias="nhanXet")


class ReviewSuggestion(_CamelModel):
    """One ranked review suggestion for the student."""

    uu_tien: int = Field(alias="uuTien")
    noi_dung: str = Field(alias="noiDung")
    ly_do: str = Field(alias="lyDo")
    goi_y: str = Field(alias="goiY")


class StudentAssessmentCommentResult(_CamelModel):
    """Structured Vietnamese comment returned to the backend."""

    mon: str
    diem_manh: list[CommentBullet] = Field(default_factory=list, alias="diemManh")
    can_cai_thien: list[CommentBullet] = Field(
        default_factory=list, alias="canCaiThien"
    )
    nhip_lam_bai: PaceComment | None = Field(default=None, alias="nhipLamBai")
    kieu_sai: ErrorComment | None = Field(default=None, alias="kieuSai")
    # list (not dict[str, …]) so OpenAI strict JSON schema keeps xuHuong in properties.
    xu_huong: list[TrendBullet] = Field(default_factory=list, alias="xuHuong")
    goi_y_on_tap: list[ReviewSuggestion] = Field(
        default_factory=list, alias="goiYOnTap"
    )
    nhan_xet_chung: str = Field(alias="nhanXetChung")
