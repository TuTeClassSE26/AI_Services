"""Placeholder LangChain prompt for learning analysis."""

from langchain_core.prompts import ChatPromptTemplate

from app.agents.teaching_assistant.prompts.system_prompt import SYSTEM_PROMPT

ANALYSIS_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        ("human", "Analyze the supplied student or class context: {context}"),
    ]
)
