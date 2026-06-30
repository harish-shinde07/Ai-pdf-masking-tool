import fitz
import re
import spacy


nlp = spacy.load("en_core_web_sm")
BLACKLIST = {
    "Form", "Schedule", "Part", "Section", "Department",
    "Internal", "Revenue", "Service", "Check", "Box",
    "Organization", "Business", "Income", "Tax",
    "Filed", "Data", "Return", "Number", "Resume", "Curriculum",
    "Vitae", "Profile", "Summary", "Education", "Experience",
    "Skills", "Projects", "Certification", "Certifications",
    "Software", "Engineer", "Developer", "Manager", "Analyst",
    "Designer", "Consultant", "Specialist", "Executive"
}

def is_valid_name(name):
    words = [clean_word(word) for word in name.split()]
    words = [word for word in words if word]

    if len(words) < 2 or len(words) > 4:
        return False

    for w in words:
        if not w.isalpha():
            return False

        if not w[0].isupper():
            return False

        if w in BLACKLIST:
            return False

        if len(w) < 2:
            return False

    return True

def mask_partial(text):
    text = text.strip()
    if len(text) <= 4:
        return "*" * len(text)
    return text[:2] + "*" * (len(text) - 4) + text[-2:]


def clean_number(text):
    return re.sub(r"\D", "", text)


def clean_word(text):
    return re.sub(r"[^A-Za-z]", "", text)


def is_name_word(text):
    word = clean_word(text)
    return len(word) >= 2 and word.isalpha()


def has_name_label(line_words):
    return any(clean_word(w[4]).lower() == "name" for w in line_words)


def collect_name_from_line(line_words):
    label_index = None
    for i, w in enumerate(line_words):
        if clean_word(w[4]).lower() == "name":
            label_index = i
            break

    if label_index is None:
        return []

    candidates = []
    for w in line_words[label_index + 1:]:
        word = clean_word(w[4])
        if not word:
            continue
        candidates.append(word)

    return candidates


def collect_words_from_next_line(line_words):
    candidates = []
    for w in line_words:
        word = clean_word(w[4])
        if is_name_word(word):
            candidates.append(word)
    return candidates[:4]


def grouped_lines(words):
    lines = {}
    for w in words:
        key = (w[5], w[6]) if len(w) > 6 else round(fitz.Rect(w[:4]).y0, 1)
        lines.setdefault(key, []).append(w)

    return list(lines.values())


def probable_resume_name_lines(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []

    line = lines[0]
    if "@" in line or re.search(r"\d", line):
        return []
    if any(mark in line for mark in ("|", "/", "\\", ":")):
        return []

    words = [clean_word(word) for word in line.split()]
    words = [word for word in words if word]
    if len(words) < 2 or len(words) > 4:
        return []
    if not is_valid_name(" ".join(words)):
        return []

    return [" ".join(words)]


def find_mask_items(input_pdf, fields):
    """
    Scans the PDF and decides what *should* be masked, WITHOUT modifying
    anything. Returns: { page_num: [ {"original": str, "masked": str}, ... ] }

    Keeping detection separate from application is what makes per-word
    undo possible later: we can re-apply this exact list minus one entry.
    """
    selected_fields = {field.lower() for field in fields}
    doc = fitz.open(input_pdf)
    items_by_page = {}

    for page_num, page in enumerate(doc):
        text = page.get_text("text")
        mask_items = []

        # =========================
        #  PHONE (always regex)
        # =========================
        if "phone" in selected_fields:
            phones = re.findall(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}", text)
            for p in phones:
                cleaned = clean_number(p)
                mask_items.append((p, mask_partial(cleaned)))

        # =========================
        # EMAIL (always regex)
        # =========================
        def mask_email(email):
            parts = email.split("@")
            name = mask_partial(parts[0])
            return name + "@" + parts[1]

        if "email" in selected_fields:
            emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
            for e in emails:
                mask_items.append((e, mask_email(e)))

        # =========================
        # SSN (Ass No)
        # =========================
        if "ssn" in selected_fields:
            ssn_nums = re.findall(r"\b\d{3}-\d{2}-\d{4}\b", text)
            for s in ssn_nums:
                mask_items.append((s, mask_partial(clean_number(s))))

        # =========================
        # BANK ACCOUNT NUMBER
        # =========================
        if "bank" in selected_fields:
            bank_nums = re.findall(r"\b\d{10,18}\b", text)
            for b in bank_nums:
                if len(b) == 16:
                    continue
                if len(b) < 10:
                    continue
                mask_items.append((b, mask_partial(b)))

        # =========================
        # CREDIT / DEBIT CARD
        # =========================
        if "card" in selected_fields:
            card_nums = re.findall(r"\b(?:\d{4}[-\s]?){3}\d{4}\b", text)
            for c in card_nums:
                clean = clean_number(c)
                if len(clean) == 16:
                    mask_items.append((c, mask_partial(clean)))

        # =========================
        #  NAME (HYBRID)
        # =========================
        if "name" in selected_fields:

            # 1. Label-based
            words = page.get_text("words")
            lines = grouped_lines(words)

            for index, line_words in enumerate(lines):
                if not has_name_label(line_words):
                    continue

                name_words = collect_name_from_line(line_words)
                if not name_words and index + 1 < len(lines):
                    name_words = collect_words_from_next_line(lines[index + 1])

                if name_words:
                    original_name = " ".join(name_words)
                    masked_name = " ".join(mask_partial(word) for word in name_words)
                    mask_items.append((original_name, masked_name))

            # 2. Resume-header fallback
            for name in probable_resume_name_lines(text):
                masked = " ".join(mask_partial(w) for w in name.split())
                mask_items.append((name, masked))

            # 3. AI fallback
            doc_nlp = nlp(text)

            for ent in doc_nlp.ents:
                if ent.label_ != "PERSON":
                    continue

                if not is_valid_name(ent.text):
                    continue

                if len(ent.text.split()) < 2:
                    continue

                masked = " ".join([mask_partial(w) for w in ent.text.split()])
                mask_items.append((ent.text, masked))

        # =========================
        # REMOVE DUPLICATES
        # =========================
        seen = set()
        clean_items = []
        for original, masked in mask_items:
            key = original.lower()
            if key not in seen:
                clean_items.append((original, masked))
                seen.add(key)

        clean_items.sort(key=lambda x: len(x[0]), reverse=True)
        items_by_page[page_num] = [{"original": o, "masked": m} for o, m in clean_items]

    doc.close()
    return items_by_page


def apply_mask_items(input_pdf, output_pdf, items_by_page):
    """
    Applies a given set of {original, masked} items onto a fresh copy of
    input_pdf. Returns the list of entries that were actually applied,
    each tagged with its page number and exact rect, so a single entry
    can later be restored on its own (word-level undo).
    """
    doc = fitz.open(input_pdf)
    applied = []

    for page_num in range(len(doc)):
        page = doc[page_num]
        for item in items_by_page.get(page_num, []):
            original = item["original"]
            masked = item["masked"]
            areas = page.search_for(original)

            for rect in areas:
                try:
                    page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1))
                    page.insert_text(
                        (rect.x0, rect.y0 + rect.height * 0.75),
                        masked,
                        fontsize=max(6, rect.height * 0.7),
                        fontname="helv",
                        color=(0, 0, 0)
                    )
                    applied.append({
                        "page_num": page_num,
                        "rect": (rect.x0, rect.y0, rect.x1, rect.y1),
                        "original": original,
                        "masked": masked
                    })
                except Exception as e:
                    print("Skip:", e)

    doc.save(output_pdf, garbage=4, deflate=True)
    doc.close()
    return applied


def mask_pdf(input_pdf, output_pdf, fields):
    """Backward-compatible convenience wrapper: find + apply in one go."""
    items_by_page = find_mask_items(input_pdf, fields)
    apply_mask_items(input_pdf, output_pdf, items_by_page)
    print(f"Masked PDF saved: {output_pdf}")