from flask import Flask, render_template, request, send_file
import os
import shutil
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
    hit_count = 0
    for page in doc:
        matches = find_selected_text_matches(page, selected_text)
        if not matches:
            continue
        replacements = []
        for rect, original_text in matches:
            padded = fitz.Rect(rect.x0 - 1, rect.y0 - 1, rect.x1 + 1, rect.y1 + 1)
            page.add_redact_annot(padded, fill=(1, 1, 1))
            replacements.append((rect, mask_partial(original_text)))
            hit_count += 1
        page.apply_redactions()
        for rect, masked_text in replacements:
            page.insert_text(
                (rect.x0, rect.y0 + rect.height * 0.75),
                masked_text,
                fontsize=max(6, rect.height * 0.7),
                fontname="helv",
                color=(0, 0, 0),
            )
    return hit_count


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
    e.g. masked_20260701_1030_84729.pdf
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    random_suffix = uuid.uuid4().hex[:6]
    return f"masked_{timestamp}_{random_suffix}.pdf"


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

        # Only used to validate the extension — the original filename is
        # NEVER written into any stored path or returned to the client,
        # so it can't leak via URLs, JSON responses, or the download.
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
    global CURRENT_FILE

    extra = normalize_selected_text(request.form.get("extra"))

    if not CURRENT_FILE or not os.path.exists(CURRENT_FILE):
        return {"error": "No file"}, 400
    if not extra:
        return {"error": "No text provided"}, 400

    doc       = fitz.open(CURRENT_FILE)
    hit_count = redact_selected_text(doc, extra)

    new_file = CURRENT_FILE.replace(".pdf", "_updated.pdf")
    doc.save(new_file, garbage=4, deflate=True)
    doc.close()

    CURRENT_FILE = new_file
    return {"output_file": CURRENT_FILE, "masked_count": hit_count}


@app.route("/unmask_word", methods=["POST"])
def unmask_word():
    """
    Restores exactly ONE AI-masked field — the one whose masked label
    matches the text the user clicked/selected — without touching any
    other masked field.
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

    doc = fitz.open(CURRENT_FILE)
    page = doc[entry["page_num"]]
    rect = fitz.Rect(entry["rect"])

    page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1))
    page.insert_text(
        (rect.x0, rect.y0 + rect.height * 0.75),
        entry["original"],
        fontsize=max(6, rect.height * 0.7),
        fontname="helv",
        color=(0, 0, 0),
    )

    new_file = CURRENT_FILE.replace(".pdf", "_unmaskword.pdf")
    doc.save(new_file, garbage=4, deflate=True)
    doc.close()

    CURRENT_FILE = new_file
    return {"output_file": new_file, "restored": True, "restored_text": entry["original"]}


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
    """
    Used ONLY for rendering the PDF inline in the browser preview (pdf.js
    fetches this URL). Served without forcing a filename, since this is
    not a user-facing download.
    """
    file_path = request.args.get("file")
    if not file_path or not os.path.exists(file_path):
        return "File not found", 404
    return send_file(file_path)


@app.route("/download")
def download():
    """
    User-facing download endpoint. Always serves the file with a
    randomized, timestamp-based filename via Content-Disposition, so the
    original uploaded filename is never exposed — regardless of what the
    internal storage path or the browser's own filename guess might be.
    """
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