"""Small reusable LangChain prompt templates for Teaching Assistant nodes."""

from app.agents.teaching_assistant.prompts.analysis_prompt import ANALYSIS_PROMPT
from app.agents.teaching_assistant.prompts.answer_prompt import ANSWER_PROMPT
from app.agents.teaching_assistant.prompts.intent_prompt import INTENT_PROMPT
from app.agents.teaching_assistant.prompts.system_prompt import SYSTEM_PROMPT

__all__ = ["ANALYSIS_PROMPT", "ANSWER_PROMPT", "INTENT_PROMPT", "SYSTEM_PROMPT"]
