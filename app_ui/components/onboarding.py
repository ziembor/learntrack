"""First-run wizard shown until the profile is onboarded: about you → certifications → first goal → review."""

from __future__ import annotations

from datetime import date
from typing import Any

import streamlit as st

from app_ui.data.onboarding_view import GOAL_TYPES, STEPS, Answers, build_workspace, isc2_problems
from app_ui.data.settings_view import ISC2_AMF, ISC2_CERTS, new_isc2_cycle
from backend.domain.cpe_rules import ISC2_PROFILE
from backend.domain.enums import Currency
from backend.domain.mslearn_transcript import MAX_CHARS

CCYS = [c.value for c in Currency]
GOAL_HINTS = {"exam": ("e.g. Microsoft Azure Security Engineer", "AZ-500"),
              "course": ("e.g. Cloud security fundamentals", "SEC-101"),
              "book": ("e.g. Threat Modeling: Designing for Security", ""),
              "conference": ("e.g. Regional security summit", ""),
              "webinar": ("e.g. Monthly ISC2 Think Tank", "")}


def _stepper(step: int) -> None:
    cols = st.columns(len(STEPS))
    for i, (col, label) in enumerate(zip(cols, STEPS, strict=True)):
        if i < step:
            col.markdown(f":green[:material/check_circle:] :gray[{label}]")
        elif i == step:
            col.markdown(f":red[:material/radio_button_checked:] **{label}**")
        else:
            col.markdown(f":gray[:material/radio_button_unchecked: {label}]")
    st.progress((step + 1) / len(STEPS))


def _step_about(a: Answers, organisation: str | None = None) -> list[str]:
    st.markdown("#### About you")
    a.name = st.text_input("What should we call you?", value=a.name, max_chars=200, placeholder="e.g. Sam Kowalski", key="ob_name")
    a.headline = st.text_input("Role or headline (optional)", value=a.headline, max_chars=200,
                               placeholder="e.g. Security engineer, cloud and identity", key="ob_headline")
    if organisation:
        # A team setting in an organisation workspace (ADR-18): shown, not chosen.
        st.markdown(f"Base currency :blue-badge[{a.base}]")
        st.caption(f"Set for everyone at {organisation} by its Tenant Admin. Costs keep their own currency.")
        return [] if a.name.strip() else ["Please tell us what to call you."]
    a.base = st.segmented_control("Base currency", CCYS, default=a.base, selection_mode="single", key="ob_base",
                                  help="Every cost keeps its original currency. Budgets and totals are shown in "
                                       "this one.") or a.base
    return [] if a.name.strip() else ["Please tell us what to call you."]


def _step_certs(repo: Any, a: Answers, today: date) -> list[str]:
    st.markdown("#### Certifications you hold")
    st.markdown("**ISC2** · tracks your CPE credits and annual maintenance fee")
    have = {r["cert"]: r for r in a.isc2}
    picked = st.multiselect("Which ISC2 certifications do you hold?", ISC2_CERTS, default=list(have),
                            placeholder="None, or pick one or more", key="ob_isc2")
    rows = []
    for cert in picked:
        prev = have.get(cert, {})
        with st.container(border=True):
            c1, c2, c3 = st.columns([1, 1.4, 1.6], vertical_alignment="bottom")
            c1.markdown(f"**{cert}**")
            ms = ["member", "associate"]
            membership = c2.selectbox("Membership", ms, index=ms.index(prev.get("membership", "member")),
                                      key=f"ob_m_{cert}", help="Members: 3-year cycle. Associates: 1-year cycle.")
            start = c3.date_input("Current cycle started", value=prev.get("start", date(today.year, 1, 1)),
                                  max_value=today, format="YYYY-MM-DD", key=f"ob_s_{cert}")
            cycle, _ = new_isc2_cycle(cert, membership, start)
            req = ISC2_PROFILE.required_total[membership]
            st.caption(f"Cycle {start:%d %b %Y} – {date.fromisoformat(cycle['end']):%d %b %Y} · {req:g} CPE "
                       f"required · maintenance fee {ISC2_AMF[membership]} USD, next due "
                       f"{date.fromisoformat(cycle['amf_due']):%d %b %Y}")
        rows.append({"cert": cert, "membership": membership, "start": start})
    a.isc2 = rows

    st.markdown("**Microsoft** · certifications, renewals and learning history")
    a.transcript = st.text_area(
        "Microsoft Learn transcript (optional)", value=a.transcript, height=140, max_chars=MAX_CHARS, key="ob_ms",
        help="Open your transcript on Microsoft Learn in English, select all, copy and paste it here. You can also "
             "do this later on the Credentials page.")
    problems = []
    if a.transcript.strip():
        try:
            preview = repo.preview_transcript_import(a.transcript)
        except ValueError as exc:
            problems = [str(exc)]
            st.error(str(exc), icon=":material/error:")
        else:
            st.caption(f":material/sync: Adds {len(preview['new_credentials'])} certifications and "
                       f"{len(preview['new_exams'])} passed exams.")
    st.caption("Other certifications can be added by hand on the Credentials page after setup.")
    return isc2_problems(rows, today) + problems


def _step_goal(a: Answers, today: date) -> list[str]:
    st.markdown("#### Your first goal")
    st.caption("One thing you want to do next. It becomes the first item on your roadmap.")
    on = st.toggle("Add a first goal", value=a.goal is not None, key="ob_goal_on")
    if not on:
        a.goal = None
        st.caption("No problem. You can plan everything later on the Roadmap page.")
        return []
    g = a.goal or {"type": "exam", "title": "", "code": "", "target": None, "hours": 10.0}
    g["type"] = st.segmented_control("What kind of goal?", list(GOAL_TYPES), default=g["type"],
                                     format_func=GOAL_TYPES.get, key="ob_goal_type") or g["type"]
    title_hint, code_hint = GOAL_HINTS[g["type"]]
    c1, c2 = st.columns([3, 1])
    g["title"] = c1.text_input("Title", value=g["title"], max_chars=300, placeholder=title_hint, key="ob_goal_title")
    g["code"] = c2.text_input("Code (optional)", value=g["code"], max_chars=40, placeholder=code_hint, key="ob_goal_code")
    c3, c4 = st.columns(2)
    g["target"] = c3.date_input("Exam date" if g["type"] == "exam" else "Target date", value=g["target"],
                                min_value=today, format="YYYY-MM-DD", key="ob_goal_target")
    g["hours"] = c4.number_input("Expected effort (hours)", min_value=0.0, max_value=2000.0, step=1.0,
                                 value=float(g["hours"]), key="ob_goal_hours")
    a.goal = g
    return [] if g["title"].strip() else ["Give your goal a title, or switch the goal off."]


def _step_review(repo: Any, a: Answers) -> None:
    st.markdown("#### Ready to go")
    ws = build_workspace(a)
    lines = [f":material/person: **{a.name.strip()}**" + (f" · {a.headline.strip()}" if a.headline.strip() else ""),
             f":material/payments: Budgets in **{a.base}**"]
    for c in ws["cycles"]:
        lines.append(f":material/verified: **{c['credential']}** CPE cycle {c['start']} – {c['end']} "
                     f"({c['membership']})")
    if a.transcript.strip():
        preview = repo.preview_transcript_import(a.transcript)
        lines.append(f":material/sync: Microsoft Learn import: {len(preview['new_credentials'])} certifications, "
                     f"{len(preview['new_exams'])} passed exams")
    if not ws["cycles"] and not a.transcript.strip():
        lines.append(":gray[:material/info: No certifications yet. Add them any time on the Credentials page.]")
    for act in ws["activities"]:
        when = f" by {act['end_date']}" if act["end_date"] else ""
        lines.append(f":material/flag: Goal: **{act['title']}**{when}")
    st.markdown("  \n".join(lines))
    st.caption("Everything here can be changed later in Settings.")


def _create(repo: Any, a: Answers) -> None:
    ws = build_workspace(a)
    for c in ws["cycles"]:
        repo.add_cycle(c)
    for c in ws["credentials"]:
        repo.add_credential(c)
    if a.transcript.strip():
        repo.apply_import(a.transcript)
    for act in ws["activities"]:
        repo.upsert_activity(act)
    repo.update_profile(**ws["profile"])  # last: flips the app from the wizard to the dashboard


def render(repo: Any, profile: dict[str, Any], today: date, explore_persona: str | None,
           on_explore: Any) -> None:
    key = f"ob_{repo.persona_id}"
    # A signed-in user may already have a name from their sign-in provider; start from it.
    a: Answers = st.session_state.setdefault(key, Answers(name=profile.get("display_name") or "",
                                                          base=profile.get("base_currency") or "EUR"))
    step: int = st.session_state.setdefault(f"{key}_step", 0)

    main, side = st.columns([3, 1.25], gap="large")
    with main:
        st.title("Welcome to LearnTrack 🎓")
        st.caption("A few questions so your dashboard starts useful. About a minute. Everything can be changed later.")
        _stepper(step)
        with st.container(border=True):
            if step == 0:
                problems = _step_about(a, profile.get("tenant_name") if profile.get("tenant_kind") == "corporate"
                                        else None)
            elif step == 1:
                problems = _step_certs(repo, a, today)
            elif step == 2:
                problems = _step_goal(a, today)
            else:
                problems = []
                _step_review(repo, a)
            show = st.session_state.pop(f"{key}_tried", False)
            if show:
                for p in problems:
                    st.error(p, icon=":material/error:")

        b_back, _, b_next = st.columns([1, 1.6, 1.9])
        if step > 0 and b_back.button("Back", icon=":material/arrow_back:", width="stretch"):
            st.session_state[f"{key}_step"] = step - 1
            st.rerun()
        if step < len(STEPS) - 1:
            if b_next.button("Continue", type="primary", icon=":material/arrow_forward:", icon_position="right",
                             width="stretch"):
                if problems:
                    st.session_state[f"{key}_tried"] = True
                else:
                    st.session_state[f"{key}_step"] = step + 1
                st.rerun()
        elif b_next.button("Create my workspace", type="primary", icon=":material/rocket_launch:", width="stretch"):
            _create(repo, a)
            st.session_state.pop(key, None)
            st.session_state.pop(f"{key}_step", None)
            st.toast(f"Welcome, {a.name.strip().split()[0]}! Your workspace is ready.", icon="🎉")
            st.rerun()

    with side:
        st.markdown("&nbsp;")
        with st.container(border=True):
            st.markdown("**What you'll get**")
            st.markdown(":material/dashboard: **Dashboard**: what needs attention and what's coming up  \n"
                        ":material/map: **Roadmap**: plan exams, courses and books; log real effort  \n"
                        ":material/workspace_premium: **Credentials**: expiry and renewal timeline  \n"
                        ":material/folder_managed: **CPE & evidence**: claims, proof and an audit pack")
        if explore_persona:
            with st.container(border=True):
                st.markdown("**Just looking around?**")
                st.caption("Open a demo workspace with two years of sample data instead.")
                st.button("Explore the demo", icon=":material/visibility:", width="stretch",
                          on_click=on_explore, args=(explore_persona,))
