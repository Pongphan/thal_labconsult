from __future__ import annotations

import hashlib
import inspect
import pickle
import platform
import subprocess
import tempfile
from html import escape
from pathlib import Path

import streamlit as st
from PIL import Image

from thalab.model_weights import EXPECTED_SHA256, resolve_checkpoint
from thalab.rbc_segmentation import (
    CLASS_COLORS, CLASS_NAMES, MODEL_PATH, PIPELINE_VERSION, UnsupportedPixelFormat, load_model, open_image, segment_image,
)
from thalab.rbc_worker import IsolatedModel
from thalab.styles import hero, production_footer, top_navigation


st.set_page_config(
    page_title="RBC Analysis | ThalLink", page_icon="🩸", layout="wide",
    initial_sidebar_state="auto",
)
top_navigation("RBC analysis")
hero("RBC Analysis", "แยกขอบเขตวัตถุและนับผลตามคลาสของโมเดล YOLO จากภาพสเมียร์เลือด", "Module 3 · RBC segmentation")


@st.cache_resource(max_entries=1, show_spinner=False)
def get_model(revision: tuple[int | None, str, int]):
    path = resolve_checkpoint(MODEL_PATH, Path(tempfile.gettempdir()) / "thallink-models")
    try:
        return load_model(path)
    except ModuleNotFoundError as exc:
        if (platform.system(), platform.machine()) != ("Linux", "x86_64") or exc.name not in {
            "torch", "torchvision", "cv2", "ultralytics",
        }:
            raise
        from thalab.cpu_environment import cpu_python

        return IsolatedModel(cpu_python(), path)


def preview_picture(picture, caption: str, alt: str) -> None:
    # Streamlit 1.57 supports captions; later versions also expose a separate accessible name.
    description = {"alt": alt} if "alt" in inspect.signature(st.image).parameters else {}
    st.image(picture, caption=caption, width="stretch", **description)


st.html("""
<style>
.st-key-rbc_panels { container-type: inline-size; }
.st-key-rbc_panels [data-testid="stFileUploaderDropzone"] {
    min-height: 8.5rem; align-content: center; background: #fff8fa;
    border: 1px dashed #aa7587; border-radius: .6rem;
}
.st-key-rbc_upload_card, .st-key-rbc_preview_card, .st-key-rbc_summary_card {
    background: linear-gradient(180deg, #fceef2, #fffafa 5rem, white);
}
.st-key-rbc_actions button:disabled { background: #f4e9ed; border-color: #ad8794; color: #684855; }
@container (max-width: 54rem) {
    .st-key-rbc_panels [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
    .st-key-rbc_panels [data-testid="stColumn"] { flex: 1 1 15rem; min-width: min(15rem, 100%); }
}
.st-key-rbc_preview_card img { border-radius: .55rem; }
.rbc-counts { width: 100%; border-collapse: collapse; color: #37252a; font-size: .94rem; }
.rbc-counts th, .rbc-counts td { text-align: left; padding: .48rem .35rem; border-bottom: 1px solid #e6d5da; }
.rbc-counts thead th { color: #682137; background: #f8edf0; }
.rbc-counts th[scope=row] { font-weight: 500; }
.rbc-counts td, .rbc-counts th:last-child { text-align: center; }
.rbc-counts .dot {
    display: inline-block; width: .68rem; height: .68rem; border-radius: 50%;
    margin-right: .48rem; background: var(--dot);
}
.rbc-counts caption { text-align: left; color: #513842; margin-bottom: .4rem; }
</style>
""")

upload_col, preview_col, summary_col = st.container(key="rbc_panels").columns([1, 1.16, 1.05], gap="small")
image = None
image_hash = None
sample_path = Path(__file__).resolve().parents[1] / "static" / "rbc-smear-sample.png"
sample_url = "https://commons.wikimedia.org/wiki/File:Human_Blood_Smear.png"
source_name = None
source_type = None
try:
    model_timestamp = MODEL_PATH.stat().st_mtime_ns
except FileNotFoundError:
    model_timestamp = None
revision = (model_timestamp, EXPECTED_SHA256, PIPELINE_VERSION)

with upload_col.container(border=True, key="rbc_upload_card"):
    st.markdown("### :material/cloud_upload: Upload Image")
    upload = st.file_uploader(
        "เลือกภาพสเมียร์เลือด", type=["jpg", "jpeg", "png", "tif", "tiff", "bmp"],
        key="rbc_upload", max_upload_size=10,
    )
    use_example = False
    if upload is None and sample_path.is_file():
        use_example = st.toggle("ใช้ภาพตัวอย่าง", key="rbc_use_example")
    if upload is not None or use_example:
        source_type = "example" if use_example else "upload"
        source_name = sample_path.name if use_example else Path(upload.name).name
        try:
            raw_image = sample_path.read_bytes() if use_example else upload.getvalue()
            image, source_size, mime_type = open_image(raw_image)
            image_hash = hashlib.sha256(raw_image).hexdigest()
        except UnsupportedPixelFormat as exc:
            st.error(str(exc))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            st.error("เปิดภาพไม่ได้ กรุณาตรวจสอบว่าไฟล์ภาพสมบูรณ์และมีขนาดที่เหมาะสม")
        if image is not None:
            description = "ภาพตัวอย่าง" if use_example else source_name
            st.caption(f"{description} · {source_size[0]:,} × {source_size[1]:,} px")
            if mime_type == "image/tiff":
                st.caption("สำหรับ TIFF หลายเฟรม ระบบจะวิเคราะห์เฟรมแรก")
            preprocessing = image.info["rbc_preprocessing"]
            if preprocessing["source_bit_depth"] == 16:
                st.caption("แปลงระดับเทา 16 บิตจากช่วง 0–65,535 เป็น 0–255 ก่อนวิเคราะห์")
            if preprocessing["alpha_composited_on_white"]:
                st.caption("วางภาพบนพื้นขาวตามค่าความโปร่งใสก่อนวิเคราะห์")
            st.download_button("ดาวน์โหลดภาพต้นฉบับ", raw_image, source_name,
                               mime=mime_type, icon=":material/download:")
    else:
        st.caption("ลากภาพมาวางหรือเลือกไฟล์ขนาดไม่เกิน 10 MB")
    confidence = st.slider("ความมั่นใจขั้นต่ำของโมเดล", 0.05, 0.95, 0.25, 0.05, key="rbc_confidence")
    st.caption("การปรับเกณฑ์อาจเปลี่ยนจำนวนวัตถุที่นับได้ ใช้เกณฑ์เดียวกันเมื่อต้องการเปรียบเทียบภาพ")

result_key = (image_hash, source_type, source_name, confidence, revision)
if st.session_state.get("rbc_result_key") != result_key:
    st.session_state.pop("rbc_segmentation", None)
    st.session_state["rbc_result_key"] = result_key

with st.container(key="rbc_actions", horizontal_alignment="center"):
    run = st.button("วิเคราะห์ภาพ · Run Analysis", type="primary", icon=":material/play_arrow:",
                    disabled=image is None)
    if run:
        st.session_state.pop("rbc_segmentation", None)
        with st.spinner("กำลังเตรียมโมเดลและวิเคราะห์ภาพด้วย YOLO…"):
            try:
                model = get_model(revision)
                source = {
                    "filename": source_name, "source_type": source_type, "source_sha256": image_hash,
                    "source_width": source_size[0], "source_height": source_size[1],
                }
                if use_example:
                    source["source_url"] = sample_url
                if isinstance(model, IsolatedModel):
                    result = model.analyze(raw_image, confidence, source)
                else:
                    result = segment_image(model, image, confidence, source)
                st.session_state["rbc_segmentation"] = result
            except (ImportError, OSError, RuntimeError, KeyError, AttributeError, TypeError, ValueError,
                    pickle.UnpicklingError, subprocess.SubprocessError) as exc:
                st.error(f"วิเคราะห์ภาพไม่สำเร็จ กรุณาตรวจสอบ best.pt และไลบรารีของโปรเจกต์ ({exc})")

result = st.session_state.get("rbc_segmentation")

with preview_col.container(border=True, key="rbc_preview_card"):
    st.markdown("### :material/image: Image Preview")
    if result is not None:
        overlay_tab, input_tab = st.tabs(["ภาพซ้อนมาสก์", "ภาพนำเข้า"])
        with overlay_tab:
            preview_picture(result.overlay_png, "สีบนภาพตรงกับคลาสในตาราง",
                            f"ผลแยกขอบเขตวัตถุ class_0 จำนวน {result.counts['class_0']} และ class_1 จำนวน {result.counts['class_1']}")
        with input_tab:
            preview_picture(image, "ภาพนำเข้าก่อนซ้อนมาสก์", "ภาพสเมียร์เลือดก่อนแสดงผลโมเดล")
        st.caption(f"ภาพผลลัพธ์ {image.width:,} × {image.height:,} px")
        st.download_button("ดาวน์โหลดภาพซ้อนมาสก์", result.overlay_png,
                           f"{Path(source_name).stem}_segmentation.png", "image/png", icon=":material/download:")
    elif image is not None:
        preview_picture(image, "ภาพตัวอย่างก่อนวิเคราะห์" if use_example else "ภาพนำเข้าก่อนวิเคราะห์",
                        "ภาพสเมียร์เลือดที่เลือกสำหรับการแยกขอบเขตวัตถุ")
    elif upload is None and sample_path.is_file():
        preview_picture(str(sample_path), "ภาพตัวอย่างสเมียร์เลือด · ยังไม่ได้วิเคราะห์",
                        "สเมียร์เลือดมนุษย์สำหรับทดลองการแยกขอบเขตวัตถุ")
    else:
        st.info("เลือกไฟล์เพื่อดูภาพนำเข้าและผลการแยกขอบเขตวัตถุ", icon=":material/image:")
    if upload is None and sample_path.is_file():
        st.caption(f"[ภาพตัวอย่างโดย DocImages · CC0]({sample_url})")

with summary_col.container(border=True, key="rbc_summary_card"):
    st.markdown("### :material/bar_chart: Segmentation Summary")
    rows = []
    for class_id, label in CLASS_NAMES.items():
        value = result.counts[label] if result is not None else "—"
        rows.append(
            f'<tr><th scope="row"><span class="dot" style="--dot:{CLASS_COLORS[class_id]}" '
            f'aria-hidden="true"></span>{escape(label)}</th><td>{value}</td></tr>'
        )
    st.html(
        '<table class="rbc-counts"><caption>จำนวนวัตถุที่มีมาสก์ แยกตามคลาส</caption>'
        '<thead><tr><th scope="col">คลาสของโมเดล</th><th scope="col">จำนวน</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )
    if result is None:
        st.caption("— รอการวิเคราะห์")
    else:
        total = sum(result.counts.values())
        if result.detection_limit_reached:
            st.warning(f"ผลตรวจถึงเพดาน {result.max_det:,} วัตถุต่อภาพก่อนคัดมาสก์ "
                       "จำนวนที่รายงานอาจต่ำกว่าจำนวนที่ตรวจได้หากเพิ่มเพดาน")
        if total:
            st.write(f"รวม **{total:,}** วัตถุ · ความมั่นใจขั้นต่ำ **{confidence:.0%}**")
        else:
            st.info(f"ไม่พบวัตถุที่มีมาสก์ที่ความมั่นใจขั้นต่ำ {confidence:.0%}")
        st.download_button("ดาวน์โหลดมาสก์และผลนับ (ZIP)", result.mask_archive,
                           f"{Path(source_name).stem}_masks.zip", "application/zip", icon=":material/download:")
        st.caption("ZIP มีมาสก์ PNG รายวัตถุ พิกัดและคะแนนใน CSV และผลรวมใน JSON")
    st.caption("class_0 และ class_1 เป็นรหัสวัตถุในโมเดล การระบุชนิดเซลล์จากรหัสเหล่านี้ยังรอการยืนยันจากห้องปฏิบัติการ")

production_footer()
