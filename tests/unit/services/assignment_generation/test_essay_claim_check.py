"""A false "chứng minh" statement must invalidate the essay stem."""

from typing import Any

import pytest
from app.services.assignment_generation.llm_review_fix import (
    EssayClaimCheck,
    EssayReviewFixResult,
    review_and_fix_essay,
)


class _Llm:
    def __init__(self, result: EssayReviewFixResult) -> None:
        self.result = result

    async def create_structured_completion(self, *_: Any, **__: Any) -> Any:
        return self.result


@pytest.mark.asyncio
async def test_false_claim_invalidates_the_stem_even_when_the_model_accepts() -> None:
    llm = _Llm(
        EssayReviewFixResult(
            claims=[EssayClaimCheck(claim="AE.AC = AD.AB", holds=False)],
            is_correct=True,
            final_answer="$DE=\\dfrac{24}{7}$",
        )
    )

    result = await review_and_fix_essay(llm, "Chứng minh AE.AC = AD.AB.", "old")

    assert result.stem_invalid
    assert not result.is_correct


@pytest.mark.asyncio
async def test_true_claims_keep_the_stem() -> None:
    llm = _Llm(
        EssayReviewFixResult(
            claims=[EssayClaimCheck(claim="AB = AC", holds=True)],
            is_correct=True,
            final_answer="$AB=AC$",
        )
    )

    result = await review_and_fix_essay(llm, "Chứng minh AB = AC.", "$AB=AC$")

    assert not result.stem_invalid
    assert result.is_correct
