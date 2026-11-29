from __future__ import annotations

import inspect
import json
from html import escape
from pathlib import Path

import streamlit as st
from PIL import Image

from thalab.rbc_atlas import AtlasEntry, CATEGORIES, ENTRIES
from thalab.styles import hero, production_footer, symbol, top_navigation


ROOT = Path(__file__).resolve().parents[1]
PLATES = ROOT / "static" / "rbc-atlas"
PAGE_SIZE = 8
MODES = {
    "Educational Atlas": ":material/menu_book: **Educational Atlas**  \nลักษณะเซลล์และบริบททางโลหิตวิทยา",
    "AI Reference Atlas": ":material/database: **AI Reference Atlas**  \nภาพประกอบและข้อมูลกำกับภาพ",
}


def reset_page() -> None:
    st.session_state.atlas_page = 1


def clear_filters() -> None:
    st.session_state.update(atlas_category="All", atlas_search="", atlas_page=1, atlas_selected="target-cell")


def request_focus(target: str) -> None:
    st.session_state.atlas_focus_target = target
    st.session_state.atlas_focus_sequence = st.session_state.get("atlas_focus_sequence", 0) + 1


def pick_entry(slug: str) -> None:
    st.session_state.atlas_selected = slug
    request_focus("detail")


def set_page(number: int) -> None:
    st.session_state.atlas_page = number
    request_focus("browse")


def bullet_list(items: tuple[str, ...]) -> str:
    return "<ul>" + "".join(f"<li>{escape(text)}</li>" for text in items) + "</ul>"


def info_block(icon: str, title: str, body: str, wide: bool = False) -> str:
    panel_class = "atlas-info atlas-wide" if wide else "atlas-info"
    return f'<section class="{panel_class}"><h3>{symbol(icon)}{escape(title)}</h3>{body}</section>'


def illustration_url(slug: str) -> str:
    base = st.get_option("server.baseUrlPath").strip("/")
    prefix = f"/{base}" if base else ""
    return f"{prefix}/app/static/rbc-atlas/{slug}.webp"


def show_entry(entry: AtlasEntry, is_reference: bool) -> None:
    path = PLATES / f"{entry.slug}.webp"
    image_description = " ".join(entry.visible_features)
    references = "<ul>" + "".join(
        f'<li><a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{escape(label)}</a></li>'
        for label, url in entry.references
    ) + "</ul>"
    header = (
        f'<a class="atlas-back" href="#atlas-browse" target="_self">{symbol("arrow_upward")}กลับไปยังรายการภาพ</a>'
        '<header class="atlas-entry-header">'
        f'<a class="atlas-enlarge" href="{illustration_url(entry.slug)}" target="_blank" rel="noopener noreferrer" '
        f'aria-label="ขยายภาพ {escape(entry.name, quote=True)} ในแท็บใหม่">'
        f'<img src="{illustration_url(entry.slug)}" alt="{escape(image_description, quote=True)}">'
        f'<span>{symbol("zoom_in")}ขยายภาพ</span></a>'
        '<div class="atlas-entry-intro">'
        f'<h2 id="atlas-detail" tabindex="-1">{escape(entry.name)}</h2>'
        f'<p class="atlas-thai-name">{escape(entry.thai)}</p>'
        f'<span class="atlas-category">{escape(entry.category)}</span>'
        f'<p class="atlas-description">{escape(entry.description)}</p></div></header>'
    )
    reference_section = info_block("library_books", "แหล่งอ้างอิง", references, wide=True)
    if is_reference:
        with Image.open(path) as image:
            width, height = image.size
        image_info = (
            f'<dl><dt>ชนิดภาพ</dt><dd>ภาพวาดการแพทย์ที่สร้างด้วย GPT</dd>'
            f'<dt>รูปแบบไฟล์</dt><dd>WebP · {width:,} × {height:,} px</dd>'
            '<dt>ข้อมูลกำกับ</dt><dd>คำอธิบายระดับภาพ</dd></dl>'
        )
        sections = info_block("image", "ข้อมูลภาพ", image_info) + info_block(
            "center_focus_strong", "ลักษณะที่เห็นในภาพนี้", bullet_list(entry.visible_features)
        )
    else:
        sections = (
            info_block("center_focus_strong", "จุดสังเกต", bullet_list(entry.features))
            + info_block("stethoscope", "ภาวะที่พบร่วม", bullet_list(entry.associations))
            + info_block("clinical_notes", "ความสำคัญทางคลินิก", f"<p>{escape(entry.significance)}</p>")
            + info_block("compare", "ลักษณะที่ควรแยก", bullet_list(entry.differentials))
        )
    st.html(f'{header}<div class="atlas-information">{sections}{reference_section}</div>')
    if is_reference:
        metadata = {
            "id": entry.slug, "name": entry.name, "thai_name": entry.thai, "category": entry.category,
            "description": image_description, "visible_features": entry.visible_features, "aliases": entry.aliases,
            "educational_guidance": {"morphology_definition": entry.description, "identification_tips": entry.features},
            "image": {"filename": path.name, "width_px": width, "height_px": height,
                      "provenance": "GPT-generated educational illustration", "watermark": "use in Thallink"},
            "annotation_level": "image-level description",
            "references": [{"label": label, "url": url} for label, url in entry.references],
        }
        with st.container(horizontal=True, gap="small", key="atlas_downloads"):
            st.download_button("ดาวน์โหลดภาพ", path.read_bytes(), file_name=path.name, mime="image/webp",
                               icon=":material/download:", key="atlas_image_download", on_click="ignore")
            st.download_button("ข้อมูลกำกับ JSON", json.dumps(metadata, ensure_ascii=False, indent=2),
                               file_name=f"{entry.slug}.json", mime="application/json",
                               icon=":material/data_object:", key="atlas_json_download", on_click="ignore")


st.set_page_config(page_title="RBC Morphology Atlas | ThalLink", page_icon="🩸", layout="wide",
                   initial_sidebar_state="auto")
top_navigation("RBC Morphology Atlas")
st.html(ROOT / "thalab" / "rbc_atlas.css")
hero("RBC Morphology Atlas", "สารานุกรมเม็ดเลือดแดงและความผิดปกติทางสัณฐานวิทยา พร้อมภาพวาดการแพทย์ที่สร้างด้วย GPT")
st.session_state.setdefault("atlas_selected", "target-cell")
st.session_state.setdefault("atlas_page", 1)
mode = st.segmented_control("มุมมองคลังภาพ", list(MODES), format_func=MODES.get, default="Educational Atlas",
                            required=True, key="atlas_mode", label_visibility="collapsed", width="stretch")

browse, detail = st.container(key="atlas_workspace").columns([1.13, 1], gap="medium")
with browse, st.container(key="atlas_browse"):
    st.html('<h2 class="atlas-browse-title" id="atlas-browse" tabindex="-1">Browse by category</h2>')
    category = st.pills("หมวดสัณฐานวิทยา", ("All", *CATEGORIES), default="All", required=True,
                        key="atlas_category", label_visibility="collapsed", on_change=reset_page)
    # Current Streamlit supports live search; 1.57 commits the query on Enter.
    search_options = {"live": True} if "live" in inspect.signature(st.text_input).parameters else {}
    query = st.text_input("ค้นหาสัณฐานวิทยา", placeholder="ค้นหาชื่อไทยหรืออังกฤษ เช่น เซลล์เป้า, microcyte",
                          icon=":material/search:", key="atlas_search", label_visibility="collapsed",
                          on_change=reset_page, **search_options).casefold().split()
    matches = []
    for entry in ENTRIES:
        terms = " ".join((entry.name, entry.thai, entry.slug.replace("-", " "), *entry.aliases)).casefold()
        if (category == "All" or entry.category == category) and all(word in terms for word in query):
            matches.append(entry)
    if matches:
        number_of_pages = (len(matches) + PAGE_SIZE - 1) // PAGE_SIZE
        page = min(st.session_state.atlas_page, number_of_pages)
        start = (page - 1) * PAGE_SIZE
        visible = matches[start:start + PAGE_SIZE]
        selected = next((entry for entry in visible if entry.slug == st.session_state.atlas_selected), visible[0])
        st.session_state.atlas_selected = selected.slug
        with st.container(key="atlas_cards"):
            for entry in visible:
                active = entry.slug == selected.slug
                label = f"![]({illustration_url(entry.slug)}) **{entry.name}**  \n{entry.thai}"
                if active:
                    label += " *(กำลังแสดงรายละเอียด)*"
                st.button(label, key=f"atlas_pick_{entry.slug}", width="stretch",
                          type="primary" if active else "secondary", on_click=pick_entry, args=(entry.slug,))
        st.caption(f"แสดง {start + 1}–{start + len(visible)} จาก {len(matches)} รายการ")
        if number_of_pages > 1:
            with st.container(key="atlas_pagination", horizontal=True, horizontal_alignment="center", gap="small"):
                st.button("‹", key="atlas_prev", help="หน้าก่อนหน้า", disabled=page == 1,
                          on_click=set_page, args=(page - 1,))
                for index in range(1, number_of_pages + 1):
                    st.button(str(index), key=f"atlas_page_{index}", help=f"หน้า {index}",
                              type="primary" if page == index else "secondary", on_click=set_page, args=(index,))
                st.button("›", key="atlas_next", help="หน้าถัดไป", disabled=page == number_of_pages,
                          on_click=set_page, args=(page + 1,))
    else:
        st.info("ไม่พบรายการที่ตรงกับหมวดและคำค้นนี้")
        st.button("ล้างตัวกรองและคำค้น", key="atlas_clear_filters", on_click=clear_filters)

if matches:
    with detail, st.container(key="atlas_detail", border=True):
        show_entry(selected, mode == "AI Reference Atlas")
    focus_target = st.session_state.pop("atlas_focus_target", None)
    if focus_target in ("browse", "detail"):
        # A distinct script lets a second activation of the same card restore focus too.
        st.html(f"<script>/* Activation {st.session_state.atlas_focus_sequence} */\n"
                f"requestAnimationFrame(() => {{ const target = '{focus_target}';\n" + """
            const heading = document.getElementById("atlas-" + target);
            if (!heading) return;
            heading.focus({preventScroll: true});
            if (target === "browse") {
                heading.scrollIntoView({block: "start", behavior: "instant"});
                return;
            }
            const detail = heading.closest(".st-key-atlas_detail");
            const browse = document.querySelector(".st-key-atlas_browse");
            if (!detail || !browse) return;
            const top = detail.getBoundingClientRect().top;
            const headerBottom = document.querySelector(".tl-masthead").getBoundingClientRect().bottom;
            const stacked = top >= browse.getBoundingClientRect().bottom - 4;
            if (stacked || top < headerBottom || heading.getBoundingClientRect().bottom > window.innerHeight) {
                detail.scrollIntoView({block: "start", behavior: "instant"});
            }
        });
        </script>
        """, unsafe_allow_javascript=True)
production_footer()
