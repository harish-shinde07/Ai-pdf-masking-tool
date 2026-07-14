from flask import Flask, render_template, request, send_file
import os
import shutil
import base64
import json
from datetime import datetime
from masker import mask_partial, mask_pdf, find_mask_items, apply_mask_items
from werkzeug.utils import secure_filename
import uuid
import fitz

import re

CURRENT_FILE = None
CURRENT_MASK_ID = None

# Per-upload record of every individual item the AI masked, keyed by mask_id.
# Each entry: {"original_file": path, "entries": [ {page_num, rect, original, masked}, ... ]}
AI_MASK_SESSIONS = {}

# Per-action record of manual mask/replace operations (via /mask_extra and
# /replace_text), keyed by action_id, so a single OCCURRENCE can be undone
# on its own using a pixel-perfect copy of the page exactly as it was
# beforehand. Each entry: {before_file, after_file, page_num, rects, text}
# "rects" is a list because one occurrence (e.g. a two-word phrase) can be
# made of several word-rects that must all be restored together.
MANUAL_MASK_ACTIONS = {}

app = Flask(__name__)

BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
OUTPUT_FOLDER = os.path.join(BASE_DIR, "outputs")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)


# ── Text / string helpers ───────────────────────────────────────────────────

def normalize_selected_text(text):
    return re.sub(r"\s+", " ", (text or "")).strip()


def clean_search_token(text):
    return re.sub(r"[^a-zA-Z0-9@._%+-]", "", text or "").lower()


def selected_text_variants(text):
    normalized = normalize_selected_text(text)
    variants = [
        text,
        normalized,
        (text or "").replace("\r", " ").replace("\n", " "),
        (text or "").replace("\r\n", "\n"),
    ]
    clean_variants = []
    for variant in variants:
        variant = normalize_selected_text(variant)
        if variant and variant not in clean_variants:
            clean_variants.append(variant)
    return clean_variants


# ── Occurrence detection: groups matches so a single occurrence (which may
# span several word-rects, e.g. a two-word name) can be treated as ONE
# undoable unit, and so multiple identical occurrences on a page can be
# told apart by position instead of being lumped together. ─────────────────

def find_selected_text_occurrences(page, selected_text):
    """
    Returns a list of occurrences. Each occurrence is itself a list of
    (rect, text) tuples covering every rect that belongs to that one
    occurrence (a single word, or every word of a multi-word phrase).
    """
    for variant in selected_text_variants(selected_text):
        rects = page.search_for(variant)
        if rects:
            # Each rect from search_for is already one full occurrence hit.
            return [[(rect, variant)] for rect in rects]

    target_tokens = [
        clean_search_token(token)
        for token in normalize_selected_text(selected_text).split()
        if clean_search_token(token)
    ]
    if not target_tokens:
        return []

    words = page.get_text("words")
    page_tokens = [(clean_search_token(w[4]), fitz.Rect(w[:4]), w[4]) for w in words]

    occurrences = []
    token_count = len(target_tokens)
    for index in range(len(page_tokens) - token_count + 1):
        current_tokens = [token for token, _, _ in page_tokens[index:index + token_count]]
        if current_tokens == target_tokens:
            occurrence = [(rect, original) for _, rect, original in page_tokens[index:index + token_count]]
            occurrences.append(occurrence)

    return occurrences


def occurrence_bbox(occurrence):
    rects = [r for r, _ in occurrence]
    x0 = min(r.x0 for r in rects)
    y0 = min(r.y0 for r in rects)
    x1 = max(r.x1 for r in rects)
    y1 = max(r.y1 for r in rects)
    return fitz.Rect(x0, y0, x1, y1)


def _rect_overlap_area(a, b):
    x0 = max(a.x0, b.x0)
    y0 = max(a.y0, b.y0)
    x1 = min(a.x1, b.x1)
    y1 = min(a.y1, b.y1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def _rect_center(r):
    return ((r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0)


def _center_distance(a, b):
    ca = _rect_center(a)
    cb = _rect_center(b)
    return ((ca[0] - cb[0]) ** 2 + (ca[1] - cb[1]) ** 2) ** 0.5


def pick_closest_occurrence(occurrences, target_rect):
    """
    Disambiguates between multiple identical occurrences on a page by
    picking the one whose bounding box the user actually selected
    (best overlap with target_rect, falling back to nearest center).
    If no position was supplied, just returns the first occurrence found
    (used for the "manual text box" flow, which has no selection).
    """
    if not occurrences:
        return None
    if target_rect is None:
        return occurrences[0]

    best = None
    best_overlap = 0.0
    for occ in occurrences:
        bbox = occurrence_bbox(occ)
        overlap = _rect_overlap_area(bbox, target_rect)
        if overlap > best_overlap:
            best_overlap = overlap
            best = occ

    if best is not None:
        return best

    best = occurrences[0]
    best_dist = _center_distance(occurrence_bbox(best), target_rect)
    for occ in occurrences[1:]:
        dist = _center_distance(occurrence_bbox(occ), target_rect)
        if dist < best_dist:
            best_dist = dist
            best = occ
    return best


def redact_occurrence(page, page_num, occurrence):
    """
    Masks every rect belonging to ONE occurrence only. Returns a list of
    {page_num, rect, masked} — one entry per rect — so the caller can bundle
    them all under a single undoable action.
    """
    replacements = []
    for rect, original_text in occurrence:
        padded = fitz.Rect(rect.x0 - 1, rect.y0 - 1, rect.x1 + 1, rect.y1 + 1)
        page.add_redact_annot(padded, fill=(1, 1, 1))
        replacements.append((rect, mask_partial(original_text)))
    page.apply_redactions()

    results = []
    for rect, masked_text in replacements:
        page.insert_text(
            (rect.x0, rect.y0 + rect.height * 0.75),
            masked_text,
            fontsize=max(6, rect.height * 0.7),
            fontname="helv",
            color=(0, 0, 0),
        )
        results.append({
            "page_num": page_num,
            "rect": (rect.x0, rect.y0, rect.x1, rect.y1),
            "masked": masked_text,
        })
    return results


def replace_occurrence(page, page_num, occurrence, replacement_text):
    """
    Replaces ONE occurrence with custom text. The replacement is inserted
    once across the occurrence's combined (union) rect, so a multi-word
    phrase doesn't get the replacement stamped once per word.
    """
    bbox = occurrence_bbox(occurrence)
    for rect, _original_text in occurrence:
        padded = fitz.Rect(rect.x0 - 1, rect.y0 - 1, rect.x1 + 1, rect.y1 + 1)
        page.add_redact_annot(padded, fill=(1, 1, 1))
    page.apply_redactions()

    page.insert_text(
        (bbox.x0, bbox.y0 + bbox.height * 0.75),
        replacement_text,
        fontsize=max(6, bbox.height * 0.7),
        fontname="helv",
        color=(0, 0, 0),
    )
    return [{
        "page_num": page_num,
        "rect": (bbox.x0, bbox.y0, bbox.x1, bbox.y1),
        "masked": replacement_text,
    }]


def parse_position(form):
    """Reads optional page_num / rect (JSON [x0,y0,x1,y1]) fields sent by
    the frontend describing exactly what the user selected."""
    page_num_raw = form.get("page_num")
    rect_raw = form.get("rect")

    target_page_num = None
    target_rect = None

    if page_num_raw not in (None, ""):
        try:
            target_page_num = int(page_num_raw)
        except ValueError:
            target_page_num = None

    if rect_raw:
        try:
            coords = json.loads(rect_raw)
            target_rect = fitz.Rect(*coords)
        except Exception:
            target_rect = None

    return target_page_num, target_rect


def output_file_is_allowed(file_path):
    if not file_path:
        return False
    output_root = os.path.abspath(OUTPUT_FOLDER)
    target_path = os.path.abspath(file_path)
    return target_path.startswith(output_root + os.sep) and os.path.exists(target_path)


def generate_private_download_name():
    """
    Builds a download filename that reveals nothing about the original
    uploaded file: masked_<timestamp>_<random>.pdf
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    random_suffix = uuid.uuid4().hex[:6]
    return f"masked_{timestamp}_{random_suffix}.pdf"


def render_patch(page, rect, zoom=4, pad=2):
    """
    Rasterizes `rect` (+ small padding) from `page` at high zoom so the
    resulting PNG can be pasted into the browser's <canvas> pixel-perfectly
    on top of the existing render, without reloading the whole PDF.
    Returns (base64_png_string, padded_rect).
    """
    padded = fitz.Rect(rect.x0 - pad, rect.y0 - pad, rect.x1 + pad, rect.y1 + pad)
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=padded)
    b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
    return b64, padded


def paste_patch_from_page(dest_page, src_page, rect, zoom=4, pad=0):
    """
    Copies the exact pixels of `rect` from src_page onto dest_page at the
    same location. Because this is a literal pixel copy of the original
    (pre-mask) page content, the restored text keeps its exact original
    font family, size, weight, color and spacing — nothing is redrawn or
    approximated.
    Returns (pixmap, padded_rect) so the caller can also send the same PNG
    back to the frontend for instant on-canvas restoration.
    """
    padded = fitz.Rect(rect.x0 - pad, rect.y0 - pad, rect.x1 + pad, rect.y1 + pad)
    pix = src_page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=padded)
    dest_page.draw_rect(padded, color=(1, 1, 1), fill=(1, 1, 1))
    dest_page.insert_image(padded, stream=pix.tobytes("png"))
    return pix, padded


# ── Routes ───────────────────────────────────────────────────────────────────

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/mask", methods=["POST"])
def mask():
    global CURRENT_FILE, CURRENT_MASK_ID

    try:
        if "pdf" not in request.files:
            return {"error": "No file uploaded"}, 400

        file = request.files["pdf"]
        if file.filename == "":
            return {"error": "No selected file"}, 400

        safe_original_name = secure_filename(file.filename)
        if not safe_original_name.lower().endswith(".pdf"):
            return {"error": "Only PDF files are supported"}, 400

        unique_id = str(uuid.uuid4())

        input_path    = os.path.join(UPLOAD_FOLDER, unique_id + ".pdf")
        original_path = os.path.join(OUTPUT_FOLDER, unique_id + "_original.pdf")
        output_path   = os.path.join(OUTPUT_FOLDER, unique_id + "_masked.pdf")

        file.save(input_path)
        shutil.copyfile(input_path, original_path)

        fields = request.form.getlist("fields")

        items_by_page = find_mask_items(input_path, fields)
        applied_entries = apply_mask_items(input_path, output_path, items_by_page)

        AI_MASK_SESSIONS[unique_id] = {
            "original_file": original_path,
            "entries": applied_entries,
        }

        CURRENT_FILE = output_path
        CURRENT_MASK_ID = unique_id

        return {"output_file": output_path, "original_file": original_path, "mask_id": unique_id}

    except Exception as e:
        print("ERROR:", e)
        return {"error": str(e)}, 500


@app.route("/mask_by_position", methods=["POST"])
def mask_by_position():
    global CURRENT_FILE

    if not CURRENT_FILE or not os.path.exists(CURRENT_FILE):
        return {"error": "No file loaded"}, 400

    data       = request.get_json()
    x          = data.get("x")
    y          = data.get("y")
    page_index = data.get("page_index", 0)

    doc  = fitz.open(CURRENT_FILE)
    page = doc[page_index]
    replacements = []

    for w in page.get_text("words"):
        rect = fitz.Rect(w[:4])
        if rect.contains(fitz.Point(x, y)):
            text = w[4]
            page.add_redact_annot(rect, fill=(1, 1, 1))
            replacements.append((rect, mask_partial(text)))

    if replacements:
        page.apply_redactions()
        for rect, masked_text in replacements:
            page.insert_text(
                (rect.x0, rect.y0 + rect.height * 0.75),
                masked_text,
                fontsize=max(6, rect.height * 0.7),
                fontname="helv",
                color=(0, 0, 0),
            )

    new_file = CURRENT_FILE.replace(".pdf", "_click.pdf")
    doc.save(new_file)
    doc.close()

    CURRENT_FILE = new_file
    return {"output_file": new_file}


@app.route("/mask_extra", methods=["POST"])
def mask_extra():
    """
    Masks the given text. If page_num/rect are supplied (the user selected
    a specific occurrence in the preview), ONLY that occurrence is masked —
    other identical words elsewhere in the document are left untouched.
    If no position is supplied (text typed into the manual sidebar box),
    every occurrence in the document is masked, but each one is still
    recorded as its own independent action so any single one can later be
    undone without affecting the others.

    Returns small base64 PNG "patches" (one per changed rect) so the
    frontend can paint the change directly onto the existing canvas
    instead of reloading the whole PDF.
    """
    global CURRENT_FILE

    extra = normalize_selected_text(request.form.get("extra"))

    if not CURRENT_FILE or not os.path.exists(CURRENT_FILE):
        return {"error": "No file"}, 400
    if not extra:
        return {"error": "No text provided"}, 400

    target_page_num, target_rect = parse_position(request.form)

    before_file = CURRENT_FILE
    doc = fitz.open(CURRENT_FILE)

    occurrence_jobs = []  # list of (page_num, occurrence)
    if target_page_num is not None and 0 <= target_page_num < len(doc):
        page = doc[target_page_num]
        occurrences = find_selected_text_occurrences(page, extra)
        occurrence = pick_closest_occurrence(occurrences, target_rect)
        if occurrence:
            occurrence_jobs.append((target_page_num, occurrence))
    else:
        for page_num in range(len(doc)):
            page = doc[page_num]
            for occurrence in find_selected_text_occurrences(page, extra):
                occurrence_jobs.append((page_num, occurrence))

    all_results = []
    for page_num, occurrence in occurrence_jobs:
        page = doc[page_num]
        all_results.append(redact_occurrence(page, page_num, occurrence))

    new_file = CURRENT_FILE.replace(".pdf", "_updated.pdf")
    doc.save(new_file, garbage=4, deflate=True)

    patches = []
    total_masked = 0
    for results in all_results:
        if not results:
            continue
        action_id = str(uuid.uuid4())
        MANUAL_MASK_ACTIONS[action_id] = {
            "before_file": before_file,
            "after_file": new_file,
            "page_num": results[0]["page_num"],
            "rects": [r["rect"] for r in results],
            "text": extra,
        }
        for r in results:
            page = doc[r["page_num"]]
            b64, padded = render_patch(page, fitz.Rect(r["rect"]))
            patches.append({
                "page_num": r["page_num"],
                "rect": [padded.x0, padded.y0, padded.x1, padded.y1],
                "image": "data:image/png;base64," + b64,
                "action_id": action_id,
            })
        total_masked += len(results)

    doc.close()
    CURRENT_FILE = new_file
    return {"output_file": CURRENT_FILE, "masked_count": total_masked, "patches": patches}


@app.route("/replace_text", methods=["POST"])
def replace_text():
    """
    Replaces the exact selected OCCURRENCE with custom user-provided text
    (e.g. swap a real name for "Client A"). Uses the same true-redaction
    technique as masking so the original content is fully removed. Only
    the occurrence at page_num/rect is touched — other identical text
    elsewhere in the document is left alone.
    """
    global CURRENT_FILE

    target = normalize_selected_text(request.form.get("target"))
    replacement = normalize_selected_text(request.form.get("replacement"))

    if not CURRENT_FILE or not os.path.exists(CURRENT_FILE):
        return {"error": "No file"}, 400
    if not target:
        return {"error": "No text selected"}, 400
    if not replacement:
        return {"error": "No replacement text provided"}, 400

    target_page_num, target_rect = parse_position(request.form)

    before_file = CURRENT_FILE
    doc = fitz.open(CURRENT_FILE)

    occurrence_jobs = []
    if target_page_num is not None and 0 <= target_page_num < len(doc):
        page = doc[target_page_num]
        occurrences = find_selected_text_occurrences(page, target)
        occurrence = pick_closest_occurrence(occurrences, target_rect)
        if occurrence:
            occurrence_jobs.append((target_page_num, occurrence))
    else:
        for page_num in range(len(doc)):
            page = doc[page_num]
            for occurrence in find_selected_text_occurrences(page, target):
                occurrence_jobs.append((page_num, occurrence))

    all_results = []
    for page_num, occurrence in occurrence_jobs:
        page = doc[page_num]
        all_results.append(replace_occurrence(page, page_num, occurrence, replacement))

    new_file = CURRENT_FILE.replace(".pdf", "_replaced.pdf")
    doc.save(new_file, garbage=4, deflate=True)

    patches = []
    total_replaced = 0
    for results in all_results:
        if not results:
            continue
        action_id = str(uuid.uuid4())
        MANUAL_MASK_ACTIONS[action_id] = {
            "before_file": before_file,
            "after_file": new_file,
            "page_num": results[0]["page_num"],
            "rects": [r["rect"] for r in results],
            "text": target,
        }
        for r in results:
            page = doc[r["page_num"]]
            b64, padded = render_patch(page, fitz.Rect(r["rect"]))
            patches.append({
                "page_num": r["page_num"],
                "rect": [padded.x0, padded.y0, padded.x1, padded.y1],
                "image": "data:image/png;base64," + b64,
                "action_id": action_id,
            })
        total_replaced += len(results)

    doc.close()
    CURRENT_FILE = new_file
    return {"output_file": CURRENT_FILE, "replaced_count": total_replaced, "patches": patches}


@app.route("/unmask_manual", methods=["POST"])
def unmask_manual():
    """
    Restores a single mask/replace OCCURRENCE performed via /mask_extra or
    /replace_text (identified by action_id — never by matching text, so
    identical words elsewhere are never touched). The restored pixels are
    cropped straight from the file exactly as it existed right before that
    action, so the original font, size, weight, color and spacing come
    back unchanged.
    """
    global CURRENT_FILE

    action_id = request.form.get("action_id")
    if not action_id or action_id not in MANUAL_MASK_ACTIONS:
        return {"error": "Unknown mask action"}, 400
    if not CURRENT_FILE or not os.path.exists(CURRENT_FILE):
        return {"error": "No file loaded"}, 400

    action = MANUAL_MASK_ACTIONS.pop(action_id)

    before_doc = fitz.open(action["before_file"])
    src_page = before_doc[action["page_num"]]

    doc = fitz.open(CURRENT_FILE)
    dest_page = doc[action["page_num"]]

    patches = []
    for rect in action["rects"]:
        pix, padded = paste_patch_from_page(dest_page, src_page, fitz.Rect(rect))
        patches.append({
            "page_num": action["page_num"],
            "rect": [padded.x0, padded.y0, padded.x1, padded.y1],
            "image": "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii"),
        })

    new_file = CURRENT_FILE.replace(".pdf", "_unmaskmanual.pdf")
    doc.save(new_file, garbage=4, deflate=True)
    doc.close()
    before_doc.close()

    CURRENT_FILE = new_file
    return {
        "output_file": new_file,
        "restored": True,
        "restored_text": action["text"],
        "patches": patches,
    }


@app.route("/unmask_word", methods=["POST"])
def unmask_word():
    """
    Restores exactly ONE AI-masked field. When several entries share the
    same masked label (e.g. the same phone number redacted twice), the
    page_num/rect supplied by the frontend is used to pick the specific
    occurrence closest to what the user actually clicked, instead of
    always restoring the first match.

    The restored pixels are cropped straight from the untouched original
    upload, so font/size/weight/color come back exactly as they originally
    were.
    """
    global CURRENT_FILE

    mask_id = request.form.get("mask_id") or CURRENT_MASK_ID
    clicked_text = normalize_selected_text(request.form.get("text"))

    if not clicked_text:
        return {"error": "No text provided"}, 400
    if not mask_id or mask_id not in AI_MASK_SESSIONS:
        return {"output_file": None, "restored": False}
    if not CURRENT_FILE or not os.path.exists(CURRENT_FILE):
        return {"error": "No file loaded"}, 400

    target_page_num, target_rect = parse_position(request.form)

    session = AI_MASK_SESSIONS[mask_id]
    entries = session["entries"]

    candidate_indexes = [
        i for i, e in enumerate(entries)
        if normalize_selected_text(e["masked"]) == clicked_text
    ]
    if not candidate_indexes:
        return {"output_file": None, "restored": False}

    match_index = candidate_indexes[0]

    if target_rect is not None:
        best_dist = None
        for i in candidate_indexes:
            entry = entries[i]
            if target_page_num is not None and entry["page_num"] != target_page_num:
                continue
            entry_rect = fitz.Rect(entry["rect"])
            dist = _center_distance(entry_rect, target_rect)
            if best_dist is None or dist < best_dist:
                best_dist = dist
                match_index = i
    elif target_page_num is not None:
        for i in candidate_indexes:
            if entries[i]["page_num"] == target_page_num:
                match_index = i
                break

    entry = entries.pop(match_index)

    original_doc = fitz.open(session["original_file"])
    src_page = original_doc[entry["page_num"]]

    doc = fitz.open(CURRENT_FILE)
    dest_page = doc[entry["page_num"]]
    pix, padded = paste_patch_from_page(dest_page, src_page, fitz.Rect(entry["rect"]))

    new_file = CURRENT_FILE.replace(".pdf", "_unmaskword.pdf")
    doc.save(new_file, garbage=4, deflate=True)
    doc.close()
    original_doc.close()

    CURRENT_FILE = new_file
    return {
        "output_file": new_file,
        "restored": True,
        "restored_text": entry["original"],
        "patch": {
            "page_num": entry["page_num"],
            "rect": [padded.x0, padded.y0, padded.x1, padded.y1],
            "image": "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii"),
        },
    }


@app.route("/restore_preview", methods=["POST"])
def restore_preview():
    global CURRENT_FILE

    file_path = request.form.get("file")
    if not output_file_is_allowed(file_path):
        return {"error": "Invalid file"}, 400

    CURRENT_FILE = os.path.abspath(file_path)
    return {"output_file": CURRENT_FILE}


@app.route("/preview")
def preview():
    file_path = request.args.get("file")
    if not file_path or not os.path.exists(file_path):
        return "File not found", 404
    return send_file(file_path)


@app.route("/download")
def download():
    file_path = request.args.get("file")
    if not output_file_is_allowed(file_path):
        return "File not found", 404

    download_name = generate_private_download_name()
    return send_file(
        file_path,
        as_attachment=True,
        download_name=download_name,
        mimetype="application/pdf",
    )


if __name__ == "__main__":
    app.run(debug=True)