from __future__ import annotations

import streamlit as st

from thalab.styles import production_footer, top_navigation
from thalab.molecular_ui import render_standard_pcr, render_standalone


st.set_page_config(page_title="PCR Allele Matching | ThalLink", page_icon="🧬", layout="wide", initial_sidebar_state="auto")
top_navigation("PCR Allele Matching")
st.html('<div class="pcr-shell" aria-hidden="true"></div>')
report_view = (
    st.session_state.get("pcr_standalone_mode", True)
    and st.session_state.get("pcr_assessment_data", {}).get("standalone_step") == 6
)
if not report_view:
    st.html(
        '<div class="pcr-page-heading">'
        '<nav aria-label="Breadcrumb"><span>หน้าหลัก</span><i>/</i><span>PCR Allele Matching</span><i>/</i><b>เริ่มการประเมิน</b></nav>'
        '<h1>ประเมินความเสี่ยงทางพันธุกรรม</h1><p>วิเคราะห์ผลตรวจทางอณูพันธุศาสตร์และการถ่ายทอดโรคธาลัสซีเมีย</p></div>'
    )
st.markdown("""
<style>
:root {--pcr-primary:#900B20;--pcr-sidebar:#740B20;--pcr-hover:#76091B;--pcr-action:#BC1833;
  --pcr-selected:#FFF0F3;--pcr-bg:#F7F8FA;--pcr-surface:#FFFFFF;--pcr-text:#25252D;--pcr-muted:#64748B;--pcr-border:#E2E8F0;}
.pcr-page-heading {font-family:"Noto Sans Thai","Sarabun",sans-serif;color:var(--pcr-text);margin-bottom:2px}
.pcr-page-heading nav {display:flex;gap:10px;align-items:center;color:var(--pcr-muted);font-size:13px;margin-bottom:8px}
.pcr-page-heading nav i {font-style:normal;color:#94a3b8}.pcr-page-heading nav b {color:#7c0b20;font-weight:600}
.pcr-page-heading h1 {font-size:28px;line-height:1.35;margin:0;color:var(--pcr-primary);font-weight:750}
.pcr-page-heading p {font-size:16px;line-height:1.55;margin:5px 0 0;color:var(--pcr-muted)}
[data-testid="stMainBlockContainer"] {max-width:none!important;width:100%;padding:88px 28px 20px!important}
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {gap:16px}
.st-key-pcr_page {min-height:calc(100dvh - 88px)}
.st-key-pcr_page > [data-testid="stVerticalBlock"] {min-height:calc(100dvh - 88px);display:flex;flex-direction:column}
[data-testid="stSidebar"] {background:#740B20!important}
[data-testid="stSidebar"]:is([aria-expanded="true"],[data-collapsed="false"]) {min-width:248px!important;max-width:248px!important}
[data-testid="stSidebar"] [data-testid="stPageLink"] a p {white-space:nowrap!important;font-size:15px!important}
[data-testid="stSidebar"] .st-key-nav_current [data-testid="stPageLink"] a {background:#FFF0F3;color:#740B20}
.pcr-progress {display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:0;list-style:none;margin:0;padding:20px 18px;background:#fff;border:1px solid var(--pcr-border);border-radius:12px}
.pcr-progress li {position:relative;display:flex;min-width:0;flex-direction:column;align-items:center;gap:8px;text-align:center;color:#94a3b8;font:500 13px/1.35 "Noto Sans Thai","Sarabun",sans-serif}
.pcr-progress li::after {content:"";position:absolute;left:calc(50% + 18px);right:-50%;top:17px;height:2px;background:#e2e8f0;z-index:0}
.pcr-progress li:last-child::after {display:none}
.pcr-progress li.done::after {background:#900B20}
.pcr-step-node {position:relative;z-index:1;display:grid;place-items:center;width:36px;height:36px;border:1px solid #cbd5e1;border-radius:50%;background:#f8fafc;color:#64748b;font-size:14px;font-weight:700}
.pcr-progress li.current {color:#900B20;font-weight:700}
.pcr-progress li.current .pcr-step-node {background:#900B20;border-color:#900B20;color:#fff}
.pcr-progress li.done {color:#650817;font-weight:600}
.pcr-progress li.done .pcr-step-node {background:#900B20;border-color:#900B20;color:#fff}
.st-key-pcr_assessment [role="radiogroup"] {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
.st-key-pcr_assessment [role="radiogroup"] label {position:relative;display:flex;align-items:flex-start;justify-content:flex-start;cursor:pointer;min-height:260px;padding:24px;border:1px solid var(--pcr-border);border-radius:12px;background:#fff;color:var(--pcr-text);margin:0;gap:12px;box-shadow:0 1px 3px #0f172a08}
.st-key-pcr_assessment [role="radiogroup"] label:has(input:checked) {border:2px solid #900B20;padding:23px;background:#FFF0F3}
.st-key-pcr_assessment [role="radiogroup"] label:focus-within {outline:3px solid #2563eb;outline-offset:3px}
.st-key-pcr_assessment [role="radiogroup"] label::after {content:"";position:absolute;right:20px;top:20px;width:22px;height:22px;border:1.5px solid #94a3b8;border-radius:50%;background:#fff}
.st-key-pcr_assessment [role="radiogroup"] label:has(input:checked)::after {content:"\2713";display:grid;place-items:center;background:#900B20;border-color:#900B20;color:#fff;font-size:14px;font-weight:700}
.st-key-pcr_assessment [role="radiogroup"] label input[type="radio"] {position:absolute;right:20px;top:20px;width:22px;height:22px;opacity:0;z-index:2;cursor:pointer}
.st-key-pcr_assessment [role="radiogroup"] label:hover {border-color:#900B20;box-shadow:0 4px 14px #900b2012}
.st-key-pcr_assessment [role="radiogroup"] label p {white-space:normal;line-height:1.55;text-align:left;margin:0;color:inherit;font-size:15px}
.st-key-pcr_assessment [role="radiogroup"] label strong {display:block;color:#650817;font-size:20px;line-height:1.4;margin-bottom:2px}
.st-key-pcr_assessment [role="radiogroup"] label em {display:block;color:#64748b;font-size:13px;font-style:normal;margin-bottom:8px}
.st-key-pcr_assessment [role="radiogroup"] label span[role="img"] {font-size:24px!important;color:#900B20;vertical-align:middle}
.st-key-pcr_assessment [role="radiogroup"] label [data-testid="stMarkdownContainer"] {width:100%;justify-content:flex-start}
.st-key-pcr_assessment [role="radiogroup"] label ul {margin:9px 0 0;padding-left:22px;color:#475569;font-size:14px}
.st-key-pcr_assessment [role="radiogroup"] label li {margin:3px 0}
.st-key-pcr_assessment label>div:has(>[data-testid="stMarkdownContainer"])>:first-child:not([data-testid]) {position:absolute;right:20px;top:20px}
.st-key-pcr_next {margin-inline-start:auto}
.st-key-pcr_bottom_action {border-top:1px solid var(--pcr-border);padding:16px 0 0;margin-top:12px}
.st-key-pcr_bottom_action [data-testid="stHorizontalBlock"] {align-items:center}
.st-key-pcr_bottom_action [data-testid="stMarkdownContainer"] p {margin:0;color:#64748b;font-size:14px}
.st-key-pcr_bottom_action button {min-height:46px!important;min-width:190px;border-radius:8px!important;background:#900B20!important;border-color:#900B20!important;color:white!important;font-size:16px!important;font-weight:650}
.st-key-pcr_bottom_action button:disabled {opacity:.45}
.pcr-grow {height:1px}
.st-key-pcr_page [data-testid="stVerticalBlock"] > div:has(.pcr-grow) {flex:1 1 auto;min-height:16px}
.st-key-pcr_standalone_toggle {position:fixed;top:8px;right:24px;z-index:1000005;width:auto!important;color:#fff}
.st-key-pcr_standalone_toggle label,.st-key-pcr_standalone_toggle [data-testid="stWidgetLabel"],.st-key-pcr_standalone_toggle [data-testid="stWidgetLabel"] * {color:#fff!important}
.st-key-pcr_standalone_toggle [data-testid="stTooltipIcon"] {filter:brightness(0) invert(1)}
body:has(.pcr-shell) .tl-privacy {display:none!important}
.tl-footer {margin-top:0;border-color:#e2e8f0}
[data-testid="stDataFrame"] {max-width:100%;overflow:hidden;border-radius:8px}
@media(max-width:1100px){.pcr-progress{grid-template-columns:repeat(4,minmax(0,1fr));row-gap:18px}.pcr-progress li:nth-child(4)::after{display:none}}
@media(max-width:760px){[data-testid="stMainBlockContainer"]{padding:82px 18px 16px!important}.pcr-page-heading h1{font-size:25px}.pcr-page-heading p{font-size:15px}.pcr-progress{grid-template-columns:repeat(4,minmax(0,1fr));padding:16px 10px}.pcr-progress li{font-size:12px}.st-key-pcr_assessment [role="radiogroup"]{grid-template-columns:1fr}.st-key-pcr_assessment [role="radiogroup"] label{min-height:220px}}
@media(max-width:480px){.pcr-progress{grid-template-columns:repeat(2,minmax(0,1fr));row-gap:20px}.pcr-progress li:nth-child(even)::after{display:none}.pcr-page-heading nav{font-size:12px;gap:6px}}
</style>
""", unsafe_allow_html=True)


# Stand-alone and laboratory workflows have independent persistent drafts.
standalone_case = st.session_state.setdefault("pcr_assessment_data", {
    "standalone_step": 1,
    "standalone_assessment_type": None,
})
standalone_case.setdefault("standalone_step", 1)
standalone_case.setdefault("standalone_assessment_type", None)
laboratory_case = st.session_state.setdefault("pcr_laboratory_data", {})
st.session_state.setdefault("pcr_standalone_mode", True)

with st.container(key="pcr_standalone_toggle"):
    mode = st.toggle(
        "Stand-alone Mode",
        key="pcr_standalone_mode",
        help="เปิดเพื่อประเมินจาก Genotype ที่ยืนยันแล้วโดยตรง · ปิดเพื่อเข้าสู่ workflow ห้องปฏิบัติการสำหรับกรอกผลหรืออัปโหลด CSV",
    )

with st.container(key="pcr_page"):
    if mode:
        render_standalone(standalone_case)
    else:
        render_standard_pcr(laboratory_case)
    if not (mode and standalone_case.get("standalone_step", 1) == 1):
        st.html('<div class="pcr-grow" aria-hidden="true"></div>')
    production_footer()
