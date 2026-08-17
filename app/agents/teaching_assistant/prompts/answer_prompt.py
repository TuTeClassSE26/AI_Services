"""Placeholder LangChain prompt for the final teacher-facing answer."""

from langchain_core.prompts import ChatPromptTemplate

from app.agents.teaching_assistant.prompts.system_prompt import SYSTEM_PROMPT

ANSWER_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        ("human", "Answer the request using only the supplied context: {request}"),
    ]
)
