from __future__ import annotations

from html import escape

from ..schemas import DailyPlan, PlanAction, PlanActionStatus, ReviewNote, WeeklyReviewNote

try:
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
except ImportError:  # pragma: no cover
    InlineKeyboardButton = None
    InlineKeyboardMarkup = None


def render_daily_plan(plan: DailyPlan) -> str:
    blocks = "\n".join(
        f"• {escape(block.start)}-{escape(block.end)} — {escape(block.label)}"
        for block in plan.time_blocks
    )
    top_items = "\n".join(f"{index}. {escape(item)}" for index, item in enumerate(plan.top_3, start=1))
    constraints = "\n".join(f"• {escape(item)}" for item in plan.hard_constraints) or "—"
    admin_tasks = "\n".join(f"• {escape(item)}" for item in plan.admin_tasks) or "—"
    actions = "\n".join(_render_action_line(action) for action in plan.actions) or "—"
    return (
        f"<b>Plan for {escape(plan.plan_date)}</b>\n"
        f"Energy: {plan.energy_score}/10\n"
        f"Recovery mode: {'yes' if plan.recovery_mode else 'no'}\n\n"
        f"<b>Top 3</b>\n{top_items or '—'}\n\n"
        f"<b>Action Status</b>\n{actions}\n\n"
        f"<b>Hard Constraints</b>\n{constraints}\n\n"
        f"<b>Blocks</b>\n{blocks or '—'}\n\n"
        f"<b>Admin</b>\n{admin_tasks}\n\n"
        f"<b>Movement</b>\n{escape(plan.movement)}\n\n"
        f"<b>Why</b>\n{escape(plan.why_this_plan)}"
    )


def render_review(review: ReviewNote) -> str:
    wins = "\n".join(f"• {escape(item)}" for item in review.wins) or "—"
    blockers = "\n".join(f"• {escape(item)}" for item in review.blockers) or "—"
    return (
        f"<b>Review {escape(review.review_date)}</b>\n"
        f"Score: {review.day_score or '-'}\n\n"
        f"<b>Wins</b>\n{wins}\n\n"
        f"<b>Blockers</b>\n{blockers}\n\n"
        f"<b>Tomorrow</b>\n{escape(review.tomorrow_adjustment)}"
    )


def render_weekly_review(review: WeeklyReviewNote) -> str:
    wins = "\n".join(f"• {escape(item)}" for item in review.wins) or "—"
    blockers = "\n".join(f"• {escape(item)}" for item in review.blockers) or "—"
    carry_over = "\n".join(f"• {escape(item)}" for item in review.carry_over) or "—"
    return (
        f"<b>Weekly Review {escape(review.week_start)} → {escape(review.week_end)}</b>\n\n"
        f"<b>Wins</b>\n{wins}\n\n"
        f"<b>Blockers</b>\n{blockers}\n\n"
        f"<b>Carry Over</b>\n{carry_over}\n\n"
        f"<b>Summary</b>\n{escape(review.summary)}\n\n"
        f"<b>Focus Update</b>\n{escape(review.focus_update)}"
    )


def render_health_status(snapshot: dict[str, object]) -> str:
    counts = snapshot["counts"]
    usage = snapshot["usage_today"]
    scanner = snapshot["scanner"]
    latest_errors = snapshot["latest_errors"]
    return (
        "<b>Jarvis Health</b>\n"
        f"Bot: {escape(str(snapshot['bot']))}\n"
        f"SQLite: {escape(str(snapshot['sqlite']))}\n"
        f"Chroma: {escape(str(snapshot['chroma']))}\n"
        f"Scanner: {escape(str(scanner))}\n\n"
        "<b>Usage Today</b>\n"
        f"Prompt tokens: {usage['prompt_tokens']}\n"
        f"Completion tokens: {usage['completion_tokens']}\n"
        f"Total tokens: {usage['total_tokens']}\n"
        f"Estimated cost USD: {usage['estimated_cost_usd']}\n\n"
        "<b>Counts</b>\n"
        f"Profile facts: {counts['profile_facts']}\n"
        f"Capture notes: {counts['capture_notes']}\n"
        f"Review notes: {counts['review_notes']}\n"
        f"Weekly notes: {counts['weekly_review_notes']}\n"
        f"Manifests: {counts['manifests']}\n"
        f"Vector items: {counts['vector_items']}\n\n"
        "<b>Latest Errors</b>\n"
        f"Planner: {escape(_short_error(latest_errors.get('planner')))}\n"
        f"Router: {escape(_short_error(latest_errors.get('router')))}\n"
        f"Review: {escape(_short_error(latest_errors.get('review')))}"
    )


def render_daily_plan_note(plan: DailyPlan) -> str:
    top_items = "\n".join(f"- {item}" for item in plan.top_3) or "- none"
    blocks = "\n".join(
        f"- [{block.category}] {block.start}-{block.end} :: {block.label}"
        for block in plan.time_blocks
    ) or "- none"
    actions = "\n".join(
        f"- [{action.status.value}] {action.label} ({action.action_id})"
        for action in plan.actions
    ) or "- none"
    admin = "\n".join(f"- {item}" for item in plan.admin_tasks) or "- none"
    return (
        "# Plan\n\n"
        "## Top 3\n"
        f"{top_items}\n\n"
        "## Action Status\n"
        f"{actions}\n\n"
        "## Time Blocks\n"
        f"{blocks}\n\n"
        "## Admin\n"
        f"{admin}\n"
    )


def build_plan_keyboard(plan: DailyPlan):
    if not InlineKeyboardMarkup or not InlineKeyboardButton:
        return None
    rows = []
    for index, action in enumerate(plan.actions, start=1):
        rows.append(
            [
                InlineKeyboardButton(text=f"Done {index}", callback_data=f"plan:done:{action.action_id}"),
                InlineKeyboardButton(text=f"Skip {index}", callback_data=f"plan:skip:{action.action_id}"),
                InlineKeyboardButton(text=f"Modify {index}", callback_data=f"plan:modify:{action.action_id}"),
            ]
        )
    rows.append([InlineKeyboardButton(text="Low energy", callback_data="plan:low_energy")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _render_action_line(action: PlanAction) -> str:
    prefix = {
        PlanActionStatus.PENDING: "○",
        PlanActionStatus.DONE: "✓",
        PlanActionStatus.SKIPPED: "↷",
        PlanActionStatus.MODIFY_REQUESTED: "~",
    }[action.status]
    return f"{prefix} {escape(action.label)}"


def _short_error(payload: object) -> str:
    if not payload:
        return "none"
    if isinstance(payload, dict):
        for key in ("reason", "error"):
            if key in payload:
                return str(payload[key])[:120]
    return str(payload)[:120]
