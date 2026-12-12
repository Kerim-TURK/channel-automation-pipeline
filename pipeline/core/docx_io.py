"""Word files: the narration script and its THUMBNAIL INFO companion.

The narration .docx keeps SSML tags as literal visible text on purpose - it is
also meant to be pasteable into a TTS tool by hand. The title is Heading 1 so
step 4 reads it instead of guessing a new one.

THUMBNAIL INFO docs are kept OUT of the scripts folder (scripts/thumbnail_info)
because step 3 renders every *.docx it finds in scripts/ - a companion doc
sitting next to the script would be rendered as if it were a script.
"""

import glob
import os
import re

from docx import Document

from core.textcheck import SSML_TAG_RE

INFO_SUFFIX = " - THUMBNAIL INFO.docx"


def save_narration(text, title, path):
    document = Document()
    if title:
        document.add_heading(title, level=1)
    for paragraph in re.split(r"\n\s*\n", (text or "").strip()):
        if paragraph.strip():
            document.add_paragraph(paragraph.strip())
    document.save(path)
    return path


def _is_heading(paragraph):
    style = (paragraph.style.name if paragraph.style else "") or ""
    return style.lower().startswith("heading")


def read_narration(path):
    """(title or None, body text). Body keeps SSML tags if present."""
    document = Document(path)
    title, body = None, []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        if _is_heading(paragraph) and title is None:
            title = text
            continue
        if _is_heading(paragraph):
            continue
        body.append(text)
    return title, "\n\n".join(body)


def save_clean_copy(src_path, dest_folder):
    """SSML-free copy of the script next to its video, for reading later."""
    source = Document(src_path)
    cleaned = Document()
    for paragraph in source.paragraphs:
        text = re.sub(r"\s+", " ", SSML_TAG_RE.sub(" ", paragraph.text)).strip()
        if not text:
            continue
        if _is_heading(paragraph):
            cleaned.add_heading(text, level=1)
        else:
            cleaned.add_paragraph(text)
    dest = os.path.join(dest_folder, os.path.basename(src_path))
    cleaned.save(dest)
    return dest


def save_info(info, chosen_title, path, full_description):
    document = Document()
    document.add_heading("Thumbnail / Upload Info", level=1)
    document.add_heading("Chosen Video Title", level=2)
    document.add_paragraph(chosen_title)
    document.add_heading("Alternative Titles", level=2)
    for alt in info.get("title_alternatives", []) or []:
        document.add_paragraph(str(alt), style="List Bullet")
    document.add_heading("Summary", level=2)
    document.add_paragraph(str(info.get("summary", "")))
    document.add_heading("Main Character", level=2)
    document.add_paragraph(f"Name: {info.get('character_name', '')}")
    document.add_paragraph(f"Age: {info.get('character_age', '')}")
    document.add_paragraph(f"Gender: {info.get('character_gender', '')}")
    if info.get("outcome"):
        document.add_heading("Outcome", level=2)
        document.add_paragraph(str(info["outcome"]))
    if info.get("series"):
        document.add_heading("Series", level=2)
        document.add_paragraph(str(info["series"]))
    document.add_heading("Thumbnail Design", level=2)
    for key, value in (info.get("thumbnail_design") or {}).items():
        label = key.replace("_", " ").title()
        document.add_paragraph(f"{label}: {value}")
    if info.get("named_objects"):
        # Carried from the research brief to step 3, which uses these exact
        # names for archive image searches.
        document.add_heading("Named Objects For Imagery", level=2)
        for name in info["named_objects"]:
            document.add_paragraph(str(name))
    document.add_heading("YouTube Description (ready to paste)", level=2)
    document.add_paragraph(full_description)
    document.save(path)
    return path


def parse_sections(path):
    """{heading text: body text} following the doc's own headings."""
    document = Document(path)
    sections, current, buffer = {}, None, []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if _is_heading(paragraph):
            if current is not None:
                sections[current] = "\n".join(buffer).strip()
            current, buffer = text, []
        elif text:
            buffer.append(text)
    if current is not None:
        sections[current] = "\n".join(buffer).strip()
    return sections


def parse_design(sections):
    """The "Thumbnail Design" section as {field_name: value}, or None."""
    raw = sections.get("Thumbnail Design")
    if not raw:
        return None
    design = {}
    for line in raw.splitlines():
        if ":" in line:
            label, _, value = line.partition(":")
            design[label.strip().lower().replace(" ", "_")] = value.strip()
    return design if design.get("headline") else None


def named_objects_from(sections):
    raw = sections.get("Named Objects For Imagery") or ""
    return [line.strip() for line in raw.splitlines() if line.strip()]


def info_path_for_script(thumbnail_info_folder, script_path):
    stem = os.path.splitext(os.path.basename(script_path))[0]
    return os.path.join(thumbnail_info_folder, stem + INFO_SUFFIX)


def find_info_doc(folder):
    candidates = [p for p in glob.glob(os.path.join(folder, "*THUMBNAIL INFO*.docx"))
                  if not os.path.basename(p).startswith("~$")]
    return candidates[0] if candidates else None


def find_script_doc(folder):
    candidates = [p for p in glob.glob(os.path.join(folder, "*.docx"))
                  if not os.path.basename(p).startswith("~$")
                  and "THUMBNAIL INFO" not in os.path.basename(p)]
    return candidates[0] if candidates else None
