"""Placeholder LangChain prompt for intent identification."""

from langchain_core.prompts import ChatPromptTemplate

from app.agents.teaching_assistant.prompts.system_prompt import SYSTEM_PROMPT

INTENT_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        ("human", "Identify the intent and relevant entities in: {request}"),
    ]
)
