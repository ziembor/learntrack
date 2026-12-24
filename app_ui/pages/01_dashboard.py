from __future__ import annotations


import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app_ui.components.widgets import STATE_COLORS, badge, empty_state, money, num, parse_date, priority_badge, status_badge
from app_ui.data.insights import agenda, attention_items, effort_summary, learning_year
from app_ui.data.repository import get_repo
from backend.domain.enums import OPEN_STATUSES
from backend.domain.workspace import open_cycles, profile_for

# Chart colours (reference palette, light steps): one hue for "how much", gray for references.
BLUE = "#2a78d6"
BLUE_LIGHT = "#9ec5f4"
REF_GRAY = "#8a8984"
SEVERITY_ICON = {"critical": ":material/error:", "warning": ":material/warning:", "info": ":material/info:"}
SEVERITY_COLOR = {"critical": "red", "warning": "orange", "info": "blue"}
KIND_COLOR = {"Exam": "violet", "Expires": "red", "AMF due": "orange", "Cycle ends": "red", "Starts": "blue", "Due": "gray"}

repo = get_repo()
profile = repo.get_profile()
today = repo.today
base = profile["base_currency"]

credentials = repo.list_credentials()
cycles = open_cycles(repo.cycle_summary())
spend = pd.DataFrame(repo.spend_summary(year=today.year))
activities = repo.list_activities()


def rules_for(rec: dict):
    return profile_for(rec.get("body"))


entries = repo.list_cpe_entries()
evidence_ids = {e["entry_id"] for e in repo.list_evidence()}

st.title(f"Hi {profile['display_name'].split()[0]} 👋")
st.caption(f"Your learning at a glance · {today:%A, %d %B %Y}")

def compact_money(amount: float, ccy: str) -> str:
    """Tile-sized amount: 7 540 PLN, 12.3k PLN, 1.2M PLN."""
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:.1f}M {ccy}"
    if amount >= 10_000:
        return f"{amount / 1_000:.1f}k {ccy}"
    return money(amount, ccy)


# ---- KPI row ---------------------------------------------------------------
# The spend tile gets a little more room so the amount and its currency fit.
k1, k2, k3, k4, k5 = st.columns([1, 1, 1, 1, 1.35])
if cycles:
    rec, prog, _roll = cycles[0]
    k1.metric(
        f"{rec['credential']} {rules_for(rec).unit}",
        f"{num(prog.counted_total)} / {num(prog.required_total)}",
        f"{float(prog.counted_total - prog.expected_by_now):+.1f} vs. pace",
        help=f"Credits counted in this cycle. Even pace = {num(prog.expected_by_now)} credits by today.",
        border=True,
    )
else:
    k1.metric("CPE this cycle", "—", help="No CPE cycle set up.", border=True)

future_expiries = sorted(
    ((d, c) for c in credentials if (d := parse_date(c.get("expires"))) and d >= today), key=lambda x: x[0]
)
if future_expiries:
    d, c = future_expiries[0]
    left = (d - today).days
    k2.metric("Next expiry", f"{left} days" if left < 100 else f"{round(left / 30.44)} mo", c["cert_id"], delta_color="off", delta_arrow="off",
              border=True, help=f"{c['name']} expires {d:%d %b %Y}")
else:
    k2.metric("Next expiry", "—", border=True)

exams = sorted(
    ((d, a) for a in activities if a["status"] in OPEN_STATUSES and (d := parse_date(a.get("exam_date"))) and d >= today),
    key=lambda x: x[0],
)
if exams:
    d, a = exams[0]
    k3.metric("Next exam", f"{(d - today).days} days", a.get("code") or a["title"], delta_color="off",
              delta_arrow="off", border=True, help=f"{a['title']} on {d:%d %b %Y}")
else:
    k3.metric("Next exam", "—", border=True, help="No exam date on an open roadmap item.")

year = learning_year(today, activities)
effort = effort_summary(today, activities)
k4.metric(f"Learning in {today.year}", f"{effort.real_hours:.0f} h",
          f"{year['done']} done · {year['in_progress']} active", delta_color="off", delta_arrow="off",
          border=True, help="Real effort logged on items finished this year or running now.")

committed = float(spend[spend["committed"]]["amount_base"].sum()) if not spend.empty else 0.0
planned = float(spend[~spend["committed"] & spend["open"]]["amount_base"].sum()) if not spend.empty else 0.0
k5.metric(f"Spent in {today.year}", compact_money(committed, base), f"+{money(planned, base)} planned" if planned else None,
          delta_color="off", delta_arrow="off", border=True,
          help=f"{money(committed, base)} committed (paid, running, done or failed items). Planned = open items not yet paid.")

# ---- Needs attention | Coming up -------------------------------------------
left, right = st.columns([3, 2], gap="large")
with left:
    items = attention_items(today, activities, credentials, cycles, entries, evidence_ids, repo.list_development())
    st.subheader("Needs attention", anchor=False)
    if not items:
        st.success("All clear. Nothing urgent right now.", icon=":material/check_circle:")
    else:
        with st.container(border=True):
            for item in items:
                text_col, act_col = st.columns([4, 1.3], vertical_alignment="center")
                text_col.markdown(f":{SEVERITY_COLOR[item.severity]}[{SEVERITY_ICON[item.severity]}] {item.text}")
                act_col.page_link(item.page, label=item.action, width="stretch")

with right:
    events = agenda(today, activities, credentials, [r for r, _, _ in cycles], horizon_days=90)
    st.subheader("Coming up · 90 days", anchor=False)
    if not events:
        empty_state("Nothing scheduled in the next 90 days.", "Add dates to roadmap items to see them here.")
    else:
        with st.container(border=True, height=420):
            month = None
            for e in events:
                if e.when.strftime("%B %Y") != month:
                    month = e.when.strftime("%B %Y")
                    st.markdown(f"**{month}**")
                days = (e.when - today).days
                when = "today" if days == 0 else ("tomorrow" if days == 1 else f"in {days} d")
                st.markdown(f"`{e.when:%a %d}` {badge(e.kind, KIND_COLOR.get(e.kind, 'gray'))} {e.title} "
                            f":gray[· {when}]")

# ---- CPE progress | Up next ------------------------------------------------
left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader("CPE progress", anchor=False)
    if not cycles:
        empty_state("No CPE cycle yet.", "Set one up under Settings.")
    for rec, prog, roll in cycles:
        start, end = parse_date(rec["start"]), parse_date(rec["end"])
        rules = rules_for(rec)
        unit = rules.unit
        tier_label = (rec["membership"] if len(rules.memberships) > 1
                      else rules.tier_labels.get(rules.tier(rec["credential"]), ""))
        with st.container(border=True):
            st.markdown(
                f"**{rec['credential']}** · {rec['body']} {tier_label} · cycle {start:%b %Y} – {end:%b %Y}  "
                f"{badge(prog.state, STATE_COLORS[prog.state])}"
            )
            req_b = prog.required_total - prog.required_group_a
            m1, m2, m3 = st.columns(3)
            for col, label, have, need in (
                (m1, "Total", prog.counted_total, prog.required_total),
                (m2, f"{rules.group_labels['A']} (minimum)", prog.group_a, prog.required_group_a),
                (m3, f"{rules.group_labels['B']} (counted)", min(prog.group_b, req_b), req_b),
            ):
                with col:
                    st.caption(label)
                    st.progress(float(min(have / need, 1)) if need else 1.0, text=f"{num(have)} / {num(need)}")

            mine = sorted((parse_date(e["activity_date"]), float(e["credits"])) for e in entries
                          if e["credential"] == rec["credential"] and start <= parse_date(e["activity_date"]) <= end)
            xs, ys, total = [start], [float(prog.carried_in)], float(prog.carried_in)
            for d, credits in mine:
                total += credits
                xs.append(d)
                ys.append(total)
            xs.append(min(today, end))
            ys.append(total)
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=[start, end], y=[0, float(prog.required_total)], name="Even pace", mode="lines",
                line=dict(dash="dot", color=REF_GRAY, width=2), hovertemplate="Even pace: %{y:.0f} " + unit + "<extra></extra>",
            ))
            fig.add_trace(go.Scatter(
                x=xs, y=ys, name="Earned", mode="lines+markers", line_shape="hv",
                line=dict(color=BLUE, width=2), marker=dict(size=8, color=BLUE, line=dict(color="white", width=2)),
                hovertemplate="%{x|%d %b %Y}: %{y:g} " + unit + "<extra></extra>",
            ))
            fig.add_hline(y=float(prog.required_total), line_dash="dash", line_color=REF_GRAY, line_width=1,
                          annotation_text=f"Required {num(prog.required_total)}", annotation_position="top left")
            fig.add_vline(x=today.isoformat(), line_color=REF_GRAY, line_width=1)
            fig.add_annotation(x=today.isoformat(), y=0.02, yref="paper", text="Today", showarrow=False, xanchor="left",
                               xshift=4, font=dict(size=11))
            fig.update_layout(height=300, margin=dict(l=10, r=10, t=20, b=10), hovermode="x unified",
                              legend=dict(orientation="h", y=1.08, x=1, xanchor="right"), yaxis_title=unit,
                              yaxis=dict(rangemode="tozero", gridcolor="rgba(128,128,128,0.15)"),
                              xaxis=dict(showgrid=False))
            st.plotly_chart(fig, width="stretch", key=f"burnup-{rec['credential']}-{rec['start']}")
            per_month = float(prog.remaining_total) / max(prog.days_left / 30.4, 1)
            note = (f"{prog.days_left} days left · about **{per_month:.1f} {unit} per month** to finish on time"
                    if prog.remaining_total > 0 and prog.days_left > 0 else f"{prog.days_left} days left")
            if roll:
                note += f" · {num(roll)} {unit} will roll over to the next cycle"
            if prog.carried_in:
                note += f" · includes {num(prog.carried_in)} {unit} carried over from the previous cycle"
            if prog.annual_minimum:
                note += (f" · {today.year}: {num(prog.year_earned)} of {num(prog.annual_minimum)} required this year")
            st.caption(note)

with right:
    st.subheader("Up next", anchor=False)
    open_items = sorted(
        (a for a in activities if a["status"] in OPEN_STATUSES and a["status"] != "postponed"
         and (a.get("priority") if a.get("priority") is not None else 2) < 5),
        key=lambda a: (a.get("priority", 2), a.get("exam_date") or a.get("start_date") or "9999"),
    )[:6]
    if not open_items:
        empty_state("Nothing planned yet.", "Add your first activity on the Roadmap page.")
    for a in open_items:
        with st.container(border=True):
            st.markdown(f"**{a['title']}**  \n{status_badge(a['status'])} {priority_badge(a.get('priority'))} "
                        f"{badge(a['activity_type'], 'gray')}")
            when = parse_date(a.get("exam_date")) or parse_date(a.get("start_date"))
            if when:
                verb = "Exam" if a.get("exam_date") else ("Started" if when <= today else "Starts")
                late = " · :orange[date passed]" if a.get("exam_date") and when < today else ""
                st.caption(f"{verb} {when:%d %b %Y}{late}")
    st.page_link("pages/02_roadmap.py", label="Open roadmap", icon=":material/arrow_forward:")

# ---- Effort ------------------------------------------------------------------
st.subheader(f"Learning effort in {today.year}", anchor=False)
if not effort.real_hours and not effort.missing:
    empty_state("No real effort logged yet.", "Add “Real effort (hours)” to roadmap items as you finish them.")
else:
    left, right = st.columns([3, 2], gap="large")
    with left:
        areas = sorted(effort.by_area.items(), key=lambda kv: kv[1])
        if areas:
            fig = go.Figure(go.Bar(
                y=[k for k, _ in areas], x=[v for _, v in areas], orientation="h", marker_color=BLUE,
                marker_line=dict(color="white", width=2), text=[f"{v:g} h" for _, v in areas],
                textposition="outside", cliponaxis=False,
                hovertemplate="%{y}: %{x:g} h<extra></extra>",
            ))
            fig.update_layout(height=60 + 48 * len(areas), margin=dict(l=10, r=40, t=10, b=10), bargap=0.35,
                              xaxis=dict(title="Hours", gridcolor="rgba(128,128,128,0.15)"), showlegend=False)
            st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            st.caption("Real hours by knowledge area: finished this year plus items in progress.")
    with right:
        e1, e2 = st.columns(2)
        e1.metric("Hours logged", f"{effort.real_hours:g} h", border=True)
        if effort.ratio is not None:
            diff = (effort.ratio - 1) * 100
            e2.metric("Real vs. estimate", f"{effort.ratio * 100:.0f}%",
                      f"{diff:+.0f}% vs. plan" if abs(diff) >= 1 else "on estimate", delta_color="off", delta_arrow="off", border=True,
                      help=f"Finished items: {effort.done_real:g} h spent against {effort.done_planned:g} h estimated.")
        else:
            e2.metric("Real vs. estimate", "—", border=True, help="Needs finished items with both values.")
        if effort.missing:
            st.caption(f":orange[{effort.missing} finished item{'s' if effort.missing != 1 else ''} without real "
                       f"effort.] Log it on the roadmap so CPE suggestions use real hours.")

# ---- Spend -------------------------------------------------------------------
st.subheader(f"Spending in {today.year}", anchor=False)
if spend.empty:
    empty_state("No costs recorded this year.", "Add costs to roadmap items to track spending.")
else:
    left, right = st.columns([3, 2], gap="large")
    rows = spend[spend["open"] | spend["committed"]]
    with left:
        agg = (rows.assign(kind=rows["committed"].map({True: "Committed", False: "Planned"}))
               .groupby(["funding_source", "kind"], as_index=False)["amount_base"].sum())
        order = agg.groupby("funding_source")["amount_base"].sum().sort_values().index.tolist()
        fig = go.Figure()
        for kind, color in (("Committed", BLUE), ("Planned", BLUE_LIGHT)):
            sub = (agg[agg["kind"] == kind].set_index("funding_source")["amount_base"]
                   .reindex(order, fill_value=0).reset_index())
            if sub["amount_base"].sum() == 0:
                continue
            fig.add_trace(go.Bar(
                y=sub["funding_source"], x=sub["amount_base"], name=kind, orientation="h", marker_color=color,
                marker_line=dict(color="white", width=2),
                hovertemplate="%{y} · " + kind.lower() + ": %{x:,.0f} " + base + "<extra></extra>",
            ))
        fig.update_layout(barmode="stack", height=60 + 56 * len(order), margin=dict(l=10, r=10, t=10, b=10),
                          showlegend=len(fig.data) > 1, legend=dict(orientation="h", y=1.15, x=1, xanchor="right"),
                          xaxis=dict(title=base, gridcolor="rgba(128,128,128,0.15)"), bargap=0.35)
        st.plotly_chart(fig, width="stretch")
        st.caption(f"Amounts in other currencies are converted to {base} with the rates in the sidebar.")
    with right:
        st.markdown("**Biggest items**")
        top = rows.sort_values("amount_base", ascending=False).head(5)
        st.dataframe(
            pd.DataFrame({
                "Item": top["title"],
                "Amount": [money(a, c) for a, c in zip(top["amount"], top["currency"], strict=False)],
                f"In {base}": top["amount_base"].round(0),
                "Paid by": top["funding_source"],
            }),
            hide_index=True, width="stretch",
            column_config={f"In {base}": st.column_config.NumberColumn(format="%.0f")},
        )
