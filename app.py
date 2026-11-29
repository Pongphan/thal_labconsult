from __future__ import annotations

import streamlit as st

from thalab.assets import STATIC_DIR, image_url
from thalab.styles import PAGES, production_footer, symbol, top_navigation

st.set_page_config(page_title="ThalLink Laboratory", page_icon="🩸", layout="wide", initial_sidebar_state="auto")
top_navigation("Home")

module_art = image_url(STATIC_DIR / "laboratory-modules.png", "image/png")
st.html(
    f'<style>.st-key-home_modules {{ --module-art: url("{module_art}"); }}</style>'
    '<div class="tl-welcome">'
    '<h1>ยินดีต้อนรับสู่ <span>ThalLink Laboratory</span></h1>'
    '<p>ระบบสนับสนุนการตรวจวิเคราะห์ด้านโลหิตวิทยาและธาลัสซีเมีย</p></div>'
)

with st.container(key="home_modules"):
    cards = st.columns(3, gap="medium")
    for card, page, motif in zip(cards, PAGES[1:4], ("drop", "dna", "rbc")):
        with card.container(key=f"module_{motif}"):
            st.page_link(page.path, label=f"**{page.title}**  \n{page.caption}", width="stretch")

steps = (
    ("edit_note", "กรอกข้อมูล", "Input data"),
    ("biotech", "วิเคราะห์ผล", "Run analysis"),
    ("insert_chart", "ดูผลลัพธ์", "View results"),
    ("picture_as_pdf", "ส่งออกรายงาน", "Export report"),
)
steps_html = "".join(
    f'<li><span class="tl-step-mark">{symbol(icon)}</span>'
    f'<div><b>{thai}</b><small lang="en">{english}</small></div></li>'
    for icon, thai, english in steps
)
st.html(
    f'<section class="tl-guide"><h2>{symbol("route")}วิธีใช้งาน <span>How to use</span></h2>'
    f'<ol>{steps_html}</ol></section>'
)
production_footer()
