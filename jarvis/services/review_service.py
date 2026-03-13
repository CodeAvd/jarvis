from __future__ import annotations

from collections import Counter
from datetime import date
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, Field

from ..config import Settings
from ..llm_gateway import LLMGateway
from ..schemas import ReviewNote, WeeklyHypothesis, WeeklyReviewNote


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
    gaps: list[str] = Field(default_factory=list)
    hypotheses: list[WeeklyHypothesis] = Field(default_factory=list)
    linked_days: list[str] = Field(default_factory=list)
    non_negotiables: list[str] = Field(default_factory=list)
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

    def weekly_review(
        self,
        review_notes: list[ReviewNote],
        *,
        hard_constraints: list[str] | None = None,
    ) -> WeeklyReviewNote | None:
        if not review_notes:
            return None
        ordered = sorted(review_notes, key=lambda note: note.review_date)[-7:]
        constraints = [item for item in (hard_constraints or []) if item][:5]
        plan_excerpt = self._workspace_plan_excerpt()
        payload = self._heuristic_weekly(ordered, constraints)
        if self.gateway.is_available():
            try:
                response = self.gateway.complete_structured(
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are a hard-mentor weekly strategist. "
                                "Be direct, analytical, and unsentimental about repeated gaps, but never insulting, diagnostic, or shaming. "
                                "Find concrete gaps between plans and reality, then return exactly 3 hypotheses for next week. "
                                "Each hypothesis must include observation, experiment, success_metric, risk, and related_days. "
                                "Also return 1 main focus_update and 1-3 non_negotiables."
                            ),
                        },
                        {
                            "role": "user",
                            "content": (
                                f"Hard constraints: {constraints}\n"
                                f"PLAN.md excerpt: {plan_excerpt}\n\n"
                                + "\n\n".join(
                                    f"Date: {note.review_date}\n"
                                    f"Wins: {note.wins}\n"
                                    f"Blockers: {note.blockers}\n"
                                    f"Carry over: {note.carry_over}\n"
                                    f"Tomorrow: {note.tomorrow_adjustment}"
                                    for note in ordered
                                )
                            ),
                        },
                    ],
                    response_model=_WeeklyReviewResponse,
                    model_alias="weekly_model",
                    metadata={"service": "review_weekly"},
                )
                payload = response.model_dump()
            except Exception:
                payload = self._heuristic_weekly(ordered, constraints)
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

    def _heuristic_weekly(
        self,
        review_notes: list[ReviewNote],
        hard_constraints: list[str],
    ) -> dict[str, object]:
        wins = Counter(item for note in review_notes for item in note.wins)
        blockers = Counter(item for note in review_notes for item in note.blockers)
        carry_over = Counter(item for note in review_notes for item in note.carry_over)
        top_wins = [item for item, _ in wins.most_common(3)] or ["Ты регулярно фиксировал состояние и не терял контекст."]
        top_blockers = [item for item, _ in blockers.most_common(3)] or ["Неделя была слишком размазанной и без стабильного ритма."]
        top_carry = [item for item, _ in carry_over.most_common(3)]
        linked_days = [note.review_date for note in review_notes]
        gaps = [
            f"Паттерн повторяется: `{top_blockers[0]}` мешал чаще, чем реально закрывались приоритеты.",
            "Фокус недели распадался быстрее, чем появлялись новые обязательства.",
            "Carry-over накапливался быстрее, чем исчезали старые хвосты.",
        ]
        if hard_constraints:
            gaps.append(f"Часть перегруза создавали жёсткие ограничения: {hard_constraints[0]}")
        hypotheses = [
            WeeklyHypothesis(
                title="Срезать вечерний перегруз",
                observation=top_blockers[0],
                experiment="Остановить тяжёлую работу за 90 минут до сна и оставить только короткий shutdown-ритуал.",
                success_metric="Средняя энергия утром >= 6/10 минимум в 4 дня недели.",
                risk="Может появиться тревога из-за недоделанных задач.",
                related_days=linked_days[:3],
            ),
            WeeklyHypothesis(
                title="Один реальный фокус вместо трёх воображаемых",
                observation="Carry-over сигналит, что задач больше, чем реальной ёмкости.",
                experiment="Каждое утро выбирать один deep-work приоритет, остальные держать как backup.",
                success_metric="Не меньше 4 дней недели с закрытым главным фокусом.",
                risk="Будет психологически тяжело отказываться от второстепенных целей.",
                related_days=linked_days[2:5] or linked_days[:2],
            ),
            WeeklyHypothesis(
                title="Recovery как обязательство, а не награда",
                observation="Энергия падает раньше, чем ты успеваешь перестроить день.",
                experiment="При энергии <= 4 автоматически включать recovery-first и не спорить с этим решением.",
                success_metric="Не больше 2 дней подряд с провалом по плану.",
                risk="Появится соблазн назвать это слабостью и сорвать протокол.",
                related_days=linked_days[-3:],
            ),
        ]
        focus_update = (
            f"Главный weekly focus: убрать системный разрыв вокруг `{top_blockers[0]}` и не разменивать неделю на новые обещания."
        )
        summary = (
            f"За неделю было {len(review_notes)} review notes. "
            f"Сильный сигнал: {top_blockers[0]}. "
            f"Повторяющийся плюс: {top_wins[0]}."
        )
        return {
            "wins": top_wins,
            "blockers": top_blockers,
            "carry_over": top_carry,
            "gaps": gaps[:3],
            "hypotheses": hypotheses,
            "linked_days": linked_days,
            "non_negotiables": [
                "Не добавлять новый deep-work трек, пока текущий не стабилизирован.",
                "При низкой энергии урезать план, а не докручивать вину.",
                "Держать один главный weekly focus без параллельного распыления.",
            ],
            "summary": summary,
            "focus_update": focus_update,
        }

    def _workspace_plan_excerpt(self) -> str:
        candidates = [
            self.settings.repo_root / "PLAN.md",
            self.settings.seed_source_dir / "PLAN.md",
        ]
        for path in candidates:
            if not path.exists():
                continue
            text = path.read_text(encoding="utf-8")
            return " ".join(text.split())[:800]
        return ""
