from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Plan

# Draft numbers from RESEARCH.md; tune after beta measurements.
DEFAULT_PLANS = [
    Plan(code="free", name="Free", monthly_token_cap=1_500_000, daily_request_cap=150,
         max_file_mb=30, max_documents=15, features=["chat", "summary", "flashcards", "quiz"]),
    Plan(code="student", name="Student", monthly_token_cap=2_000_000, daily_request_cap=200,
         max_file_mb=50, max_documents=30, features=["chat", "summary", "flashcards", "quiz", "export"]),
    Plan(code="pro", name="Pro", monthly_token_cap=6_000_000, daily_request_cap=600,
         max_file_mb=100, max_documents=100, features=["chat", "summary", "flashcards", "quiz", "export", "notes_ai", "ocr"]),
    Plan(code="power", name="Power", monthly_token_cap=15_000_000, daily_request_cap=1500,
         max_file_mb=100, max_documents=300, features=["chat", "summary", "flashcards", "quiz", "export", "notes_ai", "ocr", "workspaces"]),
]


async def seed_plans(session: AsyncSession) -> None:
    for plan in DEFAULT_PLANS:
        if await session.get(Plan, plan.code) is None:
            session.add(Plan(**{c.name: getattr(plan, c.name) for c in Plan.__table__.columns}))
    await session.commit()
