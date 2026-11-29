from __future__ import annotations

from html import escape

import streamlit as st

from thalab.project_config import PROJECT
from thalab.styles import hero, production_footer, top_navigation


st.set_page_config(
    page_title="About ThalLink Laboratory", page_icon="ℹ️", layout="wide",
    initial_sidebar_state="auto",
)
top_navigation("About")
hero("About ThalLink Laboratory", "ข้อมูลโครงการ คณะทำงาน แหล่งทุน และประวัติการปรับปรุงระบบ", "About the project")

st.html("""
<style>
.st-key-about_section { container-type: inline-size; }
.st-key-about_section [role="radiogroup"] {
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .45rem;
}
.st-key-about_section button {
    width: 100%; min-height: 2.85rem; border-radius: .55rem; border: 1px solid #c7a5af;
    background: #fff4f6; color: #582638; white-space: normal;
}
.st-key-about_section [role="radiogroup"] button[role="radio"][aria-checked="true"],
.st-key-about_section button[aria-pressed="true"] {
    background: #941538; color: white; border-color: #79102d;
}
.st-key-about_section button p, .st-key-about_section button [data-testid="stIconMaterial"] {
    color: inherit; font-weight: 600;
}
@container (max-width: 43rem) {
    .st-key-about_section [role="radiogroup"] { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.st-key-about_overview, .st-key-about_goals {
    background: linear-gradient(135deg, #fceef2, white 88%);
}
.about-history { list-style: none; margin: 0; padding: 0; }
.about-history li {
    display: grid; grid-template-columns: 5rem max-content 1fr; align-items: baseline;
    gap: .35rem .85rem; color: #38282c; padding: .65rem 0; border-bottom: 1px solid #e7d6da;
}
.about-history li:last-child { border-bottom: 0; }
.about-history time { font-variant-numeric: tabular-nums; font-weight: 600; }
.about-history b {
    justify-self: start; color: #6e1832; background: #f9e6eb; border-radius: .35rem;
    padding: .12rem .5rem; white-space: nowrap; font-size: .86rem;
}
@media (max-width: 760px) {
    .about-history li { grid-template-columns: max-content 1fr; }
    .about-history span { grid-column: 1/-1; }
}
</style>
""")


def release_list(entries: list[dict[str, str]]) -> None:
    if not entries:
        st.caption("ยังไม่มีรายการปรับปรุงระบบ")
        return
    rows = "".join(
        f'<li><time>{escape(item["date"])}</time><b>{escape(item["version"])}</b>'
        f'<span>{escape(item["detail"])}</span></li>'
        for item in entries
    )
    st.html(f'<ol class="about-history" aria-label="ประวัติการปรับปรุงระบบ">{rows}</ol>')


def open_changelog() -> None:
    st.session_state["about_section"] = "history"


sections = {
    "overview": ":material/work_outline: ภาพรวมโครงการ",
    "team": ":material/groups: คณะทำงาน",
    "funding": ":material/account_balance: แหล่งทุน",
    "history": ":material/history: Changelog",
}
st.session_state.setdefault("about_section", "overview")
selected = st.segmented_control(
    "ข้อมูลเกี่ยวกับโครงการ", options=list(sections), format_func=sections.get,
    required=True, key="about_section", label_visibility="collapsed", width="stretch",
)
releases = list(reversed(PROJECT["changelog"]))

if selected == "overview":
    overview_col, goals_col = st.columns([1.15, 1], gap="small")
    with overview_col.container(border=True, key="about_overview"):
        st.markdown("### :material/description: ภาพรวมโครงการ")
        st.write(PROJECT["overview"])
        st.markdown("**ที่มาของโครงการ**")
        st.write(PROJECT["background"])
    with goals_col.container(border=True, key="about_goals"):
        st.markdown("### :material/flag: วัตถุประสงค์")
        for item in PROJECT["objectives"]:
            st.markdown(f"- {item}")
    with st.container(border=True):
        st.markdown("### :material/history: การปรับปรุงล่าสุด")
        release_list(releases[:1])
        st.button("ดูประวัติทั้งหมด", icon=":material/arrow_forward:", on_click=open_changelog)
elif selected == "team":
    team_col, advisors_col = st.columns(2, gap="small")
    for column, heading, field in (
        (team_col, ":material/groups: คณะทำงาน", "team_members"),
        (advisors_col, ":material/school: ที่ปรึกษาโครงการ", "advisors"),
    ):
        with column.container(border=True):
            st.markdown(f"### {heading}")
            if PROJECT[field]:
                for name in PROJECT[field]:
                    st.write(name)
            else:
                st.caption("ยังไม่ได้ระบุรายชื่อ")
elif selected == "funding":
    with st.container(border=True):
        st.markdown("### :material/account_balance: แหล่งทุนและรางวัล")
        if PROJECT["funding_awards"]:
            for item in PROJECT["funding_awards"]:
                st.write(item)
        else:
            st.caption("ยังไม่ได้ระบุข้อมูลแหล่งทุนหรือรางวัล")
else:
    with st.container(border=True):
        st.markdown("### :material/history: ประวัติการปรับปรุงระบบ")
        release_list(releases)

production_footer()
