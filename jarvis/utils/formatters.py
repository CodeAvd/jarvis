from __future__ import annotations

from html import escape

from ..schemas import DailyPlan, PlanAction, PlanActionStatus, PlanModificationProposal, ReviewNote, WeeklyReviewNote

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
    gaps = "\n".join(f"• {escape(item)}" for item in review.gaps) or "—"
    hypotheses = "\n".join(
        f"• <b>{escape(item.title)}</b>: {escape(item.experiment)}"
        for item in review.hypotheses
    ) or "—"
    non_negotiables = "\n".join(f"• {escape(item)}" for item in review.non_negotiables) or "—"
    return (
        f"<b>Weekly Review {escape(review.week_start)} → {escape(review.week_end)}</b>\n\n"
        f"<b>Wins</b>\n{wins}\n\n"
        f"<b>Blockers</b>\n{blockers}\n\n"
        f"<b>Carry Over</b>\n{carry_over}\n\n"
        f"<b>Gaps</b>\n{gaps}\n\n"
        f"<b>Hypotheses</b>\n{hypotheses}\n\n"
        f"<b>Non-Negotiables</b>\n{non_negotiables}\n\n"
        f"<b>Summary</b>\n{escape(review.summary)}\n\n"
        f"<b>Focus Update</b>\n{escape(review.focus_update)}"
    )


def render_modify_proposal(proposal: PlanModificationProposal) -> str:
    top_items = "\n".join(f"• {escape(item)}" for item in proposal.updated_top_3) or "—"
    blocks = "\n".join(
        f"• {escape(block.start)}-{escape(block.end)} — {escape(block.label)}"
        for block in proposal.updated_time_blocks
    ) or "—"
    admin_tasks = "\n".join(f"• {escape(item)}" for item in proposal.updated_admin_tasks) or "—"
    warning = f"\n\n<b>Warning</b>\n{escape(proposal.warning)}" if proposal.warning else ""
    return (
        "<b>Proposed Plan Edit</b>\n"
        f"{escape(proposal.summary)}\n\n"
        f"<b>Updated Top 3</b>\n{top_items}\n\n"
        f"<b>Updated Blocks</b>\n{blocks}\n\n"
        f"<b>Updated Admin</b>\n{admin_tasks}"
        f"{warning}"
    )


def render_health_status(snapshot: dict[str, object]) -> str:
    brain = snapshot["brain_state"]
    economy = snapshot["token_economy"]
    battery = snapshot["owner_battery"]
    system = snapshot["system"]
    latest_errors = snapshot["latest_errors"]
    energy_score = battery.get("energy_score")
    energy_value = int(energy_score) if isinstance(energy_score, int) else 0
    return "\n".join(
        [
            "*Jarvis Health Dashboard*",
            "",
            "*🧠 Brain State*",
            f"• Facts: {brain['profile_facts']}",
            f"• Captures: {brain['capture_notes']}",
            f"• Reviews: {brain['review_notes']}",
            f"• Weekly notes: {brain['weekly_notes']}",
            f"• Vector memory: {brain['vector_items']}",
            f"• Obsidian notes: {brain['obsidian_note_count']}",
            f"• Scanner: {_mdv2(str(brain['scanner_status']))}",
            f"• Scanner last run: {_mdv2(str(brain['scanner_last_run'] or 'never'))}",
            "",
            "*💰 Token Economy*",
            "• Today: "
            f"{_mdv2(str(economy['today']['prompt_tokens']))} prompt / "
            f"{_mdv2(str(economy['today']['completion_tokens']))} completion / "
            f"{_mdv2(str(economy['today']['total_tokens']))} total / "
            f"${_mdv2(str(economy['today']['estimated_cost_usd']))}",
            "• 7d: "
            f"{_mdv2(str(economy['last_7_days']['prompt_tokens']))} prompt / "
            f"{_mdv2(str(economy['last_7_days']['completion_tokens']))} completion / "
            f"{_mdv2(str(economy['last_7_days']['total_tokens']))} total / "
            f"${_mdv2(str(economy['last_7_days']['estimated_cost_usd']))}",
            "",
            "*🔋 Owner Battery*",
            f"• Energy: {_energy_bar(energy_value)} {energy_value}/10",
            f"• Recovery protocol: {_mdv2(str(battery['recovery_protocol']))}",
            "",
            "*⚙️ System*",
            f"• Bot: {_mdv2(str(system['bot_status']))}",
            f"• SQLite: {_mdv2(str(system['sqlite_status']))}",
            f"• Chroma: {_mdv2(str(system['chroma_status']))}",
            f"• Uptime: {_mdv2(_human_uptime(int(system['uptime_seconds'])))}",
            f"• Version: {_mdv2(str(system['app_version']))}",
            f"• Commit: {_mdv2(str(system['git_commit_short']))}",
            "",
            "*Latest Errors*",
            f"• Planner: {_mdv2(_short_error(latest_errors.get('planner')))}",
            f"• Router: {_mdv2(_short_error(latest_errors.get('router')))}",
            f"• Review: {_mdv2(_short_error(latest_errors.get('review')))}",
        ]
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


def render_weekly_review_note(review: WeeklyReviewNote) -> str:
    gaps = "\n".join(f"- {item}" for item in review.gaps) or "- none"
    hypotheses = "\n".join(
        (
            f"- {item.title}\n"
            f"  - Observation: {item.observation}\n"
            f"  - Experiment: {item.experiment}\n"
            f"  - Success metric: {item.success_metric}\n"
            f"  - Risk: {item.risk}\n"
            f"  - Days: {' '.join(f'[[{day}]]' for day in item.related_days) or '-'}"
        )
        for item in review.hypotheses
    ) or "- none"
    linked_days = " ".join(f"[[{day}]]" for day in review.linked_days) or "-"
    non_negotiables = "\n".join(f"- {item}" for item in review.non_negotiables) or "- none"
    return (
        "# Weekly Review\n\n"
        "## Linked Days\n"
        f"{linked_days}\n\n"
        "## Gaps\n"
        f"{gaps}\n\n"
        "## Hypotheses\n"
        f"{hypotheses}\n\n"
        "## Non-Negotiables\n"
        f"{non_negotiables}\n\n"
        "## Summary\n"
        f"{review.summary}\n\n"
        "## Focus Update\n"
        f"{review.focus_update}\n"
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


def build_modify_choice_keyboard():
    if not InlineKeyboardMarkup or not InlineKeyboardButton:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Перенести", callback_data="modify:choice:move_tomorrow"),
                InlineKeyboardButton(text="Сократить", callback_data="modify:choice:shorten"),
            ],
            [
                InlineKeyboardButton(text="Разбить", callback_data="modify:choice:split"),
                InlineKeyboardButton(text="Убрать", callback_data="modify:choice:remove"),
            ],
            [InlineKeyboardButton(text="Отмена", callback_data="modify:cancel")],
        ]
    )


def build_modify_input_keyboard():
    if not InlineKeyboardMarkup or not InlineKeyboardButton:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Отмена", callback_data="modify:cancel")]]
    )


def build_modify_confirm_keyboard(*, apply_allowed: bool, can_retry: bool = False):
    if not InlineKeyboardMarkup or not InlineKeyboardButton:
        return None
    rows = []
    if apply_allowed:
        rows.append([InlineKeyboardButton(text="Apply", callback_data="modify:apply")])
    if can_retry:
        rows.append([InlineKeyboardButton(text="Retry", callback_data="modify:retry")])
    rows.append([InlineKeyboardButton(text="Отмена", callback_data="modify:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_health_keyboard(*, confirm_maintenance: bool = False):
    if not InlineKeyboardMarkup or not InlineKeyboardButton:
        return None
    if confirm_maintenance:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Confirm maintenance", callback_data="health:maintenance:confirm")],
                [InlineKeyboardButton(text="Cancel", callback_data="health:maintenance:cancel")],
            ]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Refresh", callback_data="health:refresh"),
                InlineKeyboardButton(text="Run Maintenance", callback_data="health:maintenance"),
            ]
        ]
    )


def build_help_keyboard():
    if not InlineKeyboardMarkup or not InlineKeyboardButton:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Собрать план", callback_data="help:plan"),
                InlineKeyboardButton(text="Чекин энергии", callback_data="help:checkin"),
            ],
            [
                InlineKeyboardButton(text="Weekly review", callback_data="help:weekly"),
                InlineKeyboardButton(text="Health", callback_data="help:health"),
            ],
        ]
    )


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


def _energy_bar(score: int) -> str:
    filled = max(0, min(10, score))
    return "▰" * filled + "▱" * (10 - filled)


def _human_uptime(seconds: int) -> str:
    hours, remainder = divmod(max(0, seconds), 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _mdv2(value: str) -> str:
    special = "\\_*[]()~`>#+-=|{}.!"
    escaped = []
    for char in value:
        if char in special:
            escaped.append(f"\\{char}")
        else:
            escaped.append(char)
    return "".join(escaped)
