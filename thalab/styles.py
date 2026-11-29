from __future__ import annotations

import html
from dataclasses import dataclass
from pathlib import Path

import streamlit as st


@dataclass(frozen=True)
class PageSpec:
    key: str
    title: str
    path: str
    icon: str
    caption: str


PAGES = (
    PageSpec("Home", "หน้าหลัก", "app.py", "home", ""),
    PageSpec("Laboratory screening", "Laboratory Screening", "pages/1_Laboratory_Screening_Test.py",
             "biotech", "คัดกรองธาลัสซีเมียจากผลเลือดและการตรวจทางห้องปฏิบัติการ"),
    PageSpec("PCR allele matching", "PCR Allele Matching", "pages/2_PCR_Allele_Matching.py",
             "genetics", "จับคู่แอลลีลและประเมินโอกาสถ่ายทอดทางพันธุกรรม"),
    PageSpec("RBC analysis", "RBC Analysis", "pages/3_RBC_Analysis.py",
             "hematology", "แสดงมาสก์และจำนวนวัตถุที่ YOLO ตรวจพบในภาพสเมียร์เลือด"),
    PageSpec("RBC Morphology Atlas", "RBC Morphology Atlas", "pages/4_RBC_Atlas.py",
             "menu_book", "ค้นหาภาพวาดเม็ดเลือดแดงปกติและผิดปกติ พร้อมจุดสังเกตและแหล่งอ้างอิง"),
    PageSpec("About", "เกี่ยวกับโครงการ", "pages/5_About_ThalLink.py", "info", ""),
)

THEME_COLORS = {
    "light": {
        "background": "#FFFCFC", "sidebar": "#770B27", "card": "#FFFFFF",
        "primary": "#A20D31", "text": "#2C2025", "secondary": "#605058",
        "border": "#D6BFC5", "active": "#FCE5EA", "input": "#FFFFFF",
        "button": "#A20D31", "chart_bg": "#FFFFFF", "chart_text": "#34242B",
        "chart_grid": "#EBDDE0", "hover": "#F9E9ED",
        "risk_high": "#861127", "risk_moderate": "#785000", "risk_low": "#115A40",
    },
    "dark": {
        "background": "#171B24", "sidebar": "#1D2330", "card": "#252B36",
        "primary": "#FF8D9D", "text": "#F1F2F5", "secondary": "#C6CBD5",
        "border": "#656D7A", "active": "#57232F", "input": "#252B36",
        "button": "#A92E43", "chart_bg": "#252B36", "chart_text": "#F1F2F5",
        "chart_grid": "#555D6B", "hover": "#303744",
        "risk_high": "#FFD6DE", "risk_moderate": "#FFE7A8", "risk_low": "#C9FFE9",
    },
}
DEFAULT_THEME = "light"
_STYLESHEET = Path(__file__).with_name("laboratory.css")


def get_theme_colors(theme: str | None = None) -> dict[str, str]:
    return THEME_COLORS.get((theme or DEFAULT_THEME).lower(), THEME_COLORS[DEFAULT_THEME]).copy()


def current_theme_type() -> str:
    return DEFAULT_THEME


def inject_css(theme: str | None = None) -> None:
    st.html(_STYLESHEET)


def symbol(name: str) -> str:
    return f'<span class="tl-symbol" aria-hidden="true">{html.escape(name)}</span>'


def top_navigation(active: str) -> None:
    active_key = active.casefold()
    st.session_state["_thal_active_nav"] = active_key
    inject_css()
    st.html(
        f'<div class="tl-masthead"><div class="tl-brand" lang="en">'
        f'<span class="tl-mark">{symbol("genetics")}</span>'
        '<strong>ThalLink</strong><span class="tl-brand-line"></span>Laboratory</div>'
        f'<div class="tl-privacy">{symbol("verified_user")}'
        '<span lang="en">Data Protected</span></div></div>'
    )
    with st.sidebar:
        # Streamlit page links and the root document have no public language/current-page options.
        # The sidebar is updated incrementally on navigation. Observe it once per mount.
        st.html("""
            <div class="tl-nav-label">เมนูหลัก</div>
            <script>
            (() => {
                document.documentElement.lang = "th";
                const sidebar = document.querySelector('[data-testid="stSidebar"]');
                if (!sidebar || sidebar.dataset.thalNavigationReady) return;
                const markCurrentPage = () => {
                    for (const link of sidebar.querySelectorAll('[data-testid="stPageLink"] a')) {
                        if (link.closest(".st-key-nav_current")) {
                            link.setAttribute("aria-current", "page");
                        } else {
                            link.removeAttribute("aria-current");
                        }
                    }
                };
                markCurrentPage();
                new MutationObserver(markCurrentPage).observe(sidebar, {
                    childList: true, subtree: true, attributes: true, attributeFilter: ["class"]
                });
                sidebar.dataset.thalNavigationReady = "true";
            })();
            </script>
        """, unsafe_allow_javascript=True)
        for page in PAGES:
            selected = active_key in (page.key.casefold(), page.title.casefold())
            key = "nav_current" if selected else "nav_" + Path(page.path).stem
            with st.container(key=key):
                st.page_link(page.path, label=page.title, icon=f":material/{page.icon}:", width="stretch")
        with st.container(key="nav_session"):
            st.html(f'<div class="tl-session">{symbol("lock")}<span>เซสชันส่วนตัว</span></div>')
            st.button("ล้างข้อมูลเซสชัน", icon=":material/restart_alt:", key="clear_session",
                      on_click=st.session_state.clear, width="stretch")


def hero(title: str, subtitle: str, eyebrow: str = "", show_navigation: bool = False) -> None:
    active = st.session_state.get("_thal_active_nav", "home")
    page = next((p for p in PAGES if active in (p.key.casefold(), p.title.casefold())), PAGES[0])
    lead = f'<span class="tl-kicker">{html.escape(eyebrow)}</span>' if eyebrow else ""
    st.html(
        f'<div class="tl-hero"><div class="tl-hero-icon">{symbol(page.icon)}</div>'
        f'<div>{lead}<h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div></div>'
    )
    if show_navigation:
        page_card_navigation()


def page_card_navigation(active: str | None = None) -> None:
    for col, page in zip(st.columns(3), PAGES[1:4]):
        with col:
            st.page_link(page.path, label=page.title, icon=f":material/{page.icon}:")


def section(title: str, caption: str | None = None) -> None:
    st.html(f'<h2 class="tl-section">{html.escape(title)}</h2>')
    if caption:
        st.caption(caption)


def metric_card(label: str, value: str, caption: str = "", level: str = "info") -> None:
    safe_level = level if level in {"high", "moderate", "low", "danger"} else "info"
    st.html(f'<div class="tl-metric {safe_level}"><span>{html.escape(str(label))}</span>'
            f'<strong>{html.escape(str(value))}</strong><small>{html.escape(str(caption))}</small></div>')


def clinical_box(text: str, level: str = "warn") -> None:
    kind = level if level in {"warn", "danger", "success"} else "warn"
    st.html(f'<div class="tl-clinical {kind}">{text}</div>')


def pills(items: list[str], color: str = "red") -> None:
    st.html('<div class="tl-pills">' + "".join(f'<span>{html.escape(str(item))}</span>' for item in items) + '</div>')


def disclaimer() -> None:
    st.html(f'<aside class="tl-advisory">{symbol("clinical_notes")}<span>'
            '<b>สำหรับสนับสนุนการตัดสินใจในห้องปฏิบัติการ</b> '
            'ควรให้ผู้เชี่ยวชาญทบทวนผลร่วมกับผลตรวจยืนยันและแนวทางของห้องปฏิบัติการ</span></aside>')


def production_footer() -> None:
    st.html('<footer class="tl-footer"><b>ThalLink Laboratory</b><span>ต้นแบบเพื่อการวิจัย · Phase 1</span></footer>')


def sidebar_brand(active: str) -> None:
    top_navigation(active)
