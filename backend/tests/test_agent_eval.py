"""The agent evaluation harness runs end to end (scripted model) and cleans up its temporary user."""

from __future__ import annotations

from sqlalchemy import func, select

from app.database.session import get_sessionmaker
from app.models import User
from tests.fakes.fake_llm_server import respond
from tests.fakes.openai_fake import render


async def test_agent_eval_harness(app, mock_llm):  # noqa: ARG001
    from app.evaluation.agents import run

    mock_llm(lambda body: render(body, respond(body)))
    report = await run(limit=3)
    assert "Completion | 3/3" in report and "Tool call errors | 0" in report
    assert "Router plan from the model (valid structured output) | 3/3" in report
    async with get_sessionmaker()() as db:
        assert (await db.execute(select(func.count(User.id)))).scalar_one() == 0  # temporary user removed
