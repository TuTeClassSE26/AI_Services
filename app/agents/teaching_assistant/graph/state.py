"""Shared state contract for one Teaching Assistant invocation."""

from typing import TypedDict

from langchain_core.messages import BaseMessage


class StudentData(TypedDict, total=False):
    """Business data supplied by Backend tools for the current invocation."""

    profile: dict[str, object]
    scores: list[dict[str, object]]
    attendance: list[dict[str, object]]
    assignments: list[dict[str, object]]


class RetrievedKnowledge(TypedDict, total=False):
    """One document fragment returned by the retrieval layer."""

    document_id: str
    chunk_id: str
    content: str
    score: float
    metadata: dict[str, str]


class TeachingAssistantState(TypedDict, total=False):
    """Ephemeral state shared across Teaching Assistant graph nodes.

    Chat history remains owned by the .NET Backend. Only the recent messages
    supplied with the current request belong in this state.
    """

    teacher_id: str
    conversation_id: str
    request: str
    messages: list[BaseMessage]

    intent: str
    student_id: str
    class_id: str
    document_ids: list[str]

    student_data: StudentData
    retrieved_documents: list[RetrievedKnowledge]
    analysis: str
    answer: str
    error: str
