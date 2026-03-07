from __future__ import annotations

from collections import Counter
from datetime import date
from uuid import uuid4

from pydantic import BaseModel, Field

from ..config import Settings
from ..llm_gateway import LLMGateway
from ..schemas import ReviewNote, WeeklyReviewNote


class _ReviewResponse(BaseModel):
    day_score: int | None = None
    wins: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    carry_over: list[str] = Field(default_factory=list)
    sleep_hours: float | None = None
    substances: list[str] = Field(default_factory=list)
    tomorrow_adjustment: str = ""


class _WeeklyReviewResponse(BaseModel):
    wins: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    carry_over: list[str] = Field(default_factory=list)
    summary: str = ""
    focus_update: str = ""


class ReviewService:
    def __init__(self, settings: Settings, gateway: LLMGateway) -> None:
        self.settings = settings
        self.gateway = gateway

    def evening_review(self, review_text: str, *, review_date: date | None = None) -> ReviewNote:
        target_date = review_date or date.today()
        if self.gateway.is_available():
            try:
                response = self.gateway.complete_structured(
                    messages=[
                        {
                            "role": "system",
                            "content": "Summarize the user's evening review into wins, blockers, carry over and tomorrow adjustment.",
                        },
                        {"role": "user", "content": review_text},
                    ],
                    response_model=_ReviewResponse,
                    model_alias="review_model",
                    metadata={"service": "review_evening"},
                )
                payload = response.model_dump()
            except Exception:
                payload = self._heuristic_review(review_text)
        else:
            payload = self._heuristic_review(review_text)
        return ReviewNote(
            id=f"review/{uuid4().hex[:12]}",
            source="telegram",
            review_date=target_date.isoformat(),
            **payload,
        )

    def weekly_review(self, review_notes: list[ReviewNote]) -> WeeklyReviewNote | None:
        if not review_notes:
            return None
        ordered = sorted(review_notes, key=lambda note: note.review_date)[-7:]
        payload = self._heuristic_weekly(ordered)
        if self.gateway.is_available():
            try:
                response = self.gateway.complete_structured(
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "Summarize the last 7 daily reviews into weekly wins, blockers, carry over, "
                                "a concise summary and one focus_update."
                            ),
                        },
                        {
                            "role": "user",
                            "content": "\n\n".join(
                                f"Date: {note.review_date}\nWins: {note.wins}\nBlockers: {note.blockers}\nCarry over: {note.carry_over}\nTomorrow: {note.tomorrow_adjustment}"
                                for note in ordered
                            ),
                        },
                    ],
                    response_model=_WeeklyReviewResponse,
                    model_alias="weekly_model",
                    metadata={"service": "review_weekly"},
                )
                payload = response.model_dump()
            except Exception:
                payload = self._heuristic_weekly(ordered)
        return WeeklyReviewNote(
            id=f"weekly/{uuid4().hex[:12]}",
            source="system",
            week_start=ordered[0].review_date,
            week_end=ordered[-1].review_date,
            **payload,
        )

    @staticmethod
    def _heuristic_review(review_text: str) -> dict[str, object]:
        lines = [line.strip("- ").strip() for line in review_text.splitlines() if line.strip()]
        wins = [line for line in lines if any(word in line.lower() for word in ("сделал", "done", "получилось", "успел"))][:3]
        blockers = [line for line in lines if any(word in line.lower() for word in ("не", "сорвал", "мешал", "устал"))][:3]
        carry_over = blockers[:2]
        return {
            "day_score": 3 if blockers else 4,
            "wins": wins or ["Зафиксировал день и не потерял контекст."],
            "blockers": blockers,
            "carry_over": carry_over,
            "sleep_hours": None,
            "substances": [],
            "tomorrow_adjustment": "Сделай день легче и начни с самого короткого шага.",
        }

    @staticmethod
    def _heuristic_weekly(review_notes: list[ReviewNote]) -> dict[str, object]:
        wins = Counter(item for note in review_notes for item in note.wins)
        blockers = Counter(item for note in review_notes for item in note.blockers)
        carry_over = Counter(item for note in review_notes for item in note.carry_over)
        top_wins = [item for item, _ in wins.most_common(3)] or ["Ты регулярно фиксировал состояние и не терял контекст."]
        top_blockers = [item for item, _ in blockers.most_common(3)]
        top_carry = [item for item, _ in carry_over.most_common(3)]
        focus_update = (
            f"Главный фокус недели: снять системный блокер `{top_blockers[0]}`."
            if top_blockers
            else "Продолжай текущий вектор ещё неделю и не добавляй новых обязательств."
        )
        summary = (
            f"За неделю было {len(review_notes)} review notes. "
            f"Повторяющиеся wins: {', '.join(top_wins[:2])}. "
            f"Повторяющиеся blockers: {', '.join(top_blockers[:2]) or 'нет явных блокеров'}."
        )
        return {
            "wins": top_wins,
            "blockers": top_blockers,
            "carry_over": top_carry,
            "summary": summary,
            "focus_update": focus_update,
        }
