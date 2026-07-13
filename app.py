from flask import Flask, render_template, request, send_file
import os
import shutil
import base64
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
# /replace_text), keyed by action_id, so a single one can be undone later
# using a pixel-perfect copy of the page exactly as it was beforehand.
# Each entry: {before_file, after_file, page_num, rect, text}
MANUAL_MASK_ACTIONS = {}

app = Flask(__name__)

BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
OUTPUT_FOLDER = os.path.join(BASE_DIR, "outputs")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)


# ── Helpers ──────────────────────────────────────────────────────────────────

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


def find_selected_text_matches(page, selected_text):
    for variant in selected_text_variants(selected_text):
        rects = page.search_for(variant)
        if rects:
            return [(rect, variant) for rect in rects]

    target_tokens = [
        clean_search_token(token)
        for token in normalize_selected_text(selected_text).split()
        if clean_search_token(token)
    ]
    if not target_tokens:
        return []

    words = page.get_text("words")
    page_tokens = [(clean_search_token(w[4]), fitz.Rect(w[:4]), w[4]) for w in words]

    matches = []
    token_count = len(target_tokens)
    for index in range(len(page_tokens) - token_count + 1):
        current_tokens = [token for token, _, _ in page_tokens[index:index + token_count]]
        if current_tokens == target_tokens:
            matches.extend((rect, original) for _, rect, original in page_tokens[index:index + token_count])

    return matches


def redact_selected_text(doc, selected_text):
    """
    Masks every occurrence of selected_text in doc.
    Returns a list of {page_num, rect, masked} describing exactly what was
    changed, so the caller can build a pixel patch for each occurrence and
    later restore it individually.
    """
    results = []
    for page_num, page in enumerate(doc):
        matches = find_selected_text_matches(page, selected_text)
        if not matches:
            continue
        replacements = []
        for rect, original_text in matches:
            padded = fitz.Rect(rect.x0 - 1, rect.y0 - 1, rect.x1 + 1, rect.y1 + 1)
            page.add_redact_annot(padded, fill=(1, 1, 1))
            replacements.append((rect, mask_partial(original_text)))
        page.apply_redactions()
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


def replace_selected_text(doc, selected_text, replacement_text):
    """
    Same redaction technique as masking (add_redact_annot + apply_redactions
    to truly remove the original content), but inserts the user's own
    replacement text instead of a masked/asterisked version.
    Returns a list of {page_num, rect, masked} like redact_selected_text.
    """
    results = []
    for page_num, page in enumerate(doc):
        matches = find_selected_text_matches(page, selected_text)
        if not matches:
            continue
        replacements = []
        for rect, _original_text in matches:
            padded = fitz.Rect(rect.x0 - 1, rect.y0 - 1, rect.x1 + 1, rect.y1 + 1)
            page.add_redact_annot(padded, fill=(1, 1, 1))
            replacements.append(rect)
        page.apply_redactions()
        for rect in replacements:
            page.insert_text(
                (rect.x0, rect.y0 + rect.height * 0.75),
                replacement_text,
                fontsize=max(6, rect.height * 0.7),
                fontname="helv",
                color=(0, 0, 0),
            )
            results.append({
                "page_num": page_num,
                "rect": (rect.x0, rect.y0, rect.x1, rect.y1),
                "masked": replacement_text,
            })
    return results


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
    Masks the given text and, instead of forcing the frontend to reload the
    whole PDF, returns a small base64 PNG "patch" per occurrence that the
    frontend can paint directly onto the existing canvas for an instant,
    seamless update.
    """
    global CURRENT_FILE

    extra = normalize_selected_text(request.form.get("extra"))

    if not CURRENT_FILE or not os.path.exists(CURRENT_FILE):
        return {"error": "No file"}, 400
    if not extra:
        return {"error": "No text provided"}, 400

    before_file = CURRENT_FILE

    doc = fitz.open(CURRENT_FILE)
    results = redact_selected_text(doc, extra)

    new_file = CURRENT_FILE.replace(".pdf", "_updated.pdf")
    doc.save(new_file, garbage=4, deflate=True)

    patches = []
    for r in results:
        page = doc[r["page_num"]]
        b64, padded = render_patch(page, fitz.Rect(r["rect"]))
        action_id = str(uuid.uuid4())
        MANUAL_MASK_ACTIONS[action_id] = {
            "before_file": before_file,
            "after_file": new_file,
            "page_num": r["page_num"],
            "rect": (padded.x0, padded.y0, padded.x1, padded.y1),
            "text": extra,
        }
        patches.append({
            "page_num": r["page_num"],
            "rect": [padded.x0, padded.y0, padded.x1, padded.y1],
            "image": "data:image/png;base64," + b64,
            "action_id": action_id,
        })

    doc.close()
    CURRENT_FILE = new_file
    return {"output_file": CURRENT_FILE, "masked_count": len(results), "patches": patches}


@app.route("/replace_text", methods=["POST"])
def replace_text():
    """
    Replaces the exact selected text with custom user-provided text
    (e.g. swap a real name for "Client A"), using the same true-redaction
    technique as masking so the original content is fully removed. Returns
    PNG patches for instant on-canvas updates, same as /mask_extra.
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

    before_file = CURRENT_FILE

    doc = fitz.open(CURRENT_FILE)
    results = replace_selected_text(doc, target, replacement)

    new_file = CURRENT_FILE.replace(".pdf", "_replaced.pdf")
    doc.save(new_file, garbage=4, deflate=True)

    patches = []
    for r in results:
        page = doc[r["page_num"]]
        b64, padded = render_patch(page, fitz.Rect(r["rect"]))
        action_id = str(uuid.uuid4())
        MANUAL_MASK_ACTIONS[action_id] = {
            "before_file": before_file,
            "after_file": new_file,
            "page_num": r["page_num"],
            "rect": (padded.x0, padded.y0, padded.x1, padded.y1),
            "text": target,
        }
        patches.append({
            "page_num": r["page_num"],
            "rect": [padded.x0, padded.y0, padded.x1, padded.y1],
            "image": "data:image/png;base64," + b64,
            "action_id": action_id,
        })

    doc.close()
    CURRENT_FILE = new_file
    return {"output_file": CURRENT_FILE, "replaced_count": len(results), "patches": patches}


@app.route("/unmask_manual", methods=["POST"])
def unmask_manual():
    """
    Restores a single mask/replace action performed via /mask_extra or
    /replace_text. The restored pixels are cropped straight from the file
    exactly as it existed right before that action (before_file), so the
    original font, size, weight, color and spacing come back unchanged —
    nothing is redrawn or synthesized.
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
    pix, padded = paste_patch_from_page(dest_page, src_page, fitz.Rect(action["rect"]))

    new_file = CURRENT_FILE.replace(".pdf", "_unmaskmanual.pdf")
    doc.save(new_file, garbage=4, deflate=True)
    doc.close()
    before_doc.close()

    CURRENT_FILE = new_file
    return {
        "output_file": new_file,
        "restored": True,
        "restored_text": action["text"],
        "patch": {
            "page_num": action["page_num"],
            "rect": [padded.x0, padded.y0, padded.x1, padded.y1],
            "image": "data:image/png;base64," + base64.b64encode(pix.tobytes("png")).decode("ascii"),
        },
    }


@app.route("/unmask_word", methods=["POST"])
def unmask_word():
    """
    Restores exactly ONE AI-masked field — the one whose masked label
    matches the text the user clicked/selected — without touching any
    other masked field. The restored pixels are cropped straight from the
    untouched original upload, so font/size/weight/color come back exactly
    as they originally were.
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

    session = AI_MASK_SESSIONS[mask_id]
    entries = session["entries"]

    match_index = None
    for i, entry in enumerate(entries):
        if normalize_selected_text(entry["masked"]) == clicked_text:
            match_index = i
            break

    if match_index is None:
        return {"output_file": None, "restored": False}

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