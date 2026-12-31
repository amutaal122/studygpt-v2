"""How students rated answers, per model: counts only, never what anyone wrote.

    python -m evals.feedback_report
"""

import asyncio

from sqlalchemy import func, select

from app.db import get_sessionmaker
from app.models import Message


async def main() -> None:
    async with get_sessionmaker()() as s:
        rows = (await s.execute(select(Message.model, Message.feedback, func.count())
                                .where(Message.feedback.is_not(None))
                                .group_by(Message.model, Message.feedback)
                                .order_by(Message.model, Message.feedback))).all()
    for model, rating, n in rows:
        print(f"{model or 'unknown':45} {rating:11} {n}")
    if not rows:
        print("No ratings yet.")


if __name__ == "__main__":
    asyncio.run(main())
