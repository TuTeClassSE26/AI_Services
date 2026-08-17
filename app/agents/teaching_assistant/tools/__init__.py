"""LangChain-compatible capabilities available to Teaching Assistant nodes."""

from app.agents.teaching_assistant.tools.assignment_tools import (
    create_assignment_tools,
)
from app.agents.teaching_assistant.tools.attendance_tools import (
    create_attendance_tools,
)
from app.agents.teaching_assistant.tools.class_tools import create_class_tools
from app.agents.teaching_assistant.tools.document_tools import create_document_tools
from app.agents.teaching_assistant.tools.student_tools import create_student_tools

__all__ = [
    "create_assignment_tools",
    "create_attendance_tools",
    "create_class_tools",
    "create_document_tools",
    "create_student_tools",
]
