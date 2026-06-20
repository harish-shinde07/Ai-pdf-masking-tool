# # import fitz
# # import re

# # def mask_partial(text):
# #     text = text.strip()
# #     if len(text) <= 4:
# #         return "*" * len(text)
# #     return text[0] + "*" * (len(text) - 2) + text[-1]

# # def mask_pdf(input_pdf, output_pdf, fields):
# #     doc = fitz.open(input_pdf)

# #     for page in doc:
# #         words = page.get_text("words")  # [(x0,y0,x1,y1,word,...)]

# #         redactions = []
# #         current_field = None
# #         last_y = None

# #         # 🔁 LOOP MUST BE INSIDE PAGE LOOP
# #         for w in words:
# #             rect = fitz.Rect(w[:4])
# #             word = w[4]
# #             lower = word.lower()
# #             y = round(rect.y0, 1)

# #             # 🔥 detect new line (fix label issue)
# #             if last_y is None or abs(y - last_y) > 5:
# #                 if "name" in lower:
# #                     current_field = "Name"
# #                 elif "phone" in lower:
# #                     current_field = "Phone"
# #                 elif "email" in lower:
# #                     current_field = "Email"
# #                 elif "addre" in lower:   # handles Addre / Address
# #                     current_field = "Address"
# #                 else:
# #                     current_field = None

# #                 last_y = y
# #                 continue  # skip label

# #             masked = None

# #             # 🎯 apply masking ONLY for selected fields
# #             if current_field in fields:

# #                 if current_field == "Name":
# #                     if word.isalpha():
# #                         masked = mask_partial(word)

# #                 elif current_field == "Phone":
# #                     if re.fullmatch(r"\d{10}", word):
# #                         masked = mask_partial(word)

# #                 elif current_field == "Email":
# #                     if "@" in word:
# #                         masked = mask_partial(word)

# #             if masked:
# #                 redactions.append((rect, masked))

# #         # 🔴 Step 1: remove original text
# #         for rect, _ in redactions:
# #             page.add_redact_annot(rect, fill=(1, 1, 1))

# #         page.apply_redactions()

# #         # 🟢 Step 2: insert masked text
# #         for rect, masked in redactions:
# #             page.insert_text(
# #                 (rect.x0, rect.y1 - 2),
# #                 masked,
# #                 fontsize=10,
# #                 fontname="helv",
# #                 color=(0, 0, 0)
# #             )

# #     doc.save(output_pdf)

# import fitz
# import re

# def mask_partial(text):
#     text = text.strip()
#     if len(text) <= 4:
#         return "*" * len(text)
#     return text[0] + "*" * (len(text) - 2) + text[-1]

# def mask_pdf(input_pdf, output_pdf, fields):
#     doc = fitz.open(input_pdf)

#     for page in doc:
#         words = page.get_text("words")

#         current_field = None
#         last_y = None

#         for w in words:
#             rect = fitz.Rect(w[:4])
#             word = w[4]
#             lower = word.lower()
#             y = round(rect.y0, 1)

#             # 🔍 detect new line (label detection)
#             if last_y is None or abs(y - last_y) > 5:
#                 if "name" in lower:
#                     current_field = "Name"
#                 elif "phone" in lower:
#                     current_field = "Phone"
#                 elif "email" in lower:
#                     current_field = "Email"
#                 elif "addre" in lower:
#                     current_field = "Address"
#                 else:
#                     current_field = None

#                 last_y = y
#                 continue  # skip label

#             masked = None

#             # 🎯 mask only selected fields
#             if current_field in fields:

#                 if current_field == "Name":
#                     if word.isalpha():
#                         masked = mask_partial(word)

#                 elif current_field == "Phone":
#                     if re.fullmatch(r"\d{10}", word):
#                         masked = mask_partial(word)

#                 elif current_field == "Email":
#                     if "@" in word or "." in word:
#                         masked = mask_partial(word)

#             if masked:
#                 # 🔴 COVER TEXT WITH WHITE BOX (SAFE)
#                 page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1))

#                 # 🟢 WRITE MASKED TEXT
#                 page.insert_text(
#                     (rect.x0, rect.y1 - 2),
#                     masked,
#                     fontsize=10,
#                     fontname="helv",
#                     color=(0, 0, 0)
#                 )

#     doc.save(output_pdf)

# import fitz
# import re

# def mask_partial(text):
#     text = text.strip()
#     if len(text) <= 4:
#         return "*" * len(text)
#     return text[0] + "*" * (len(text) - 2) + text[-1]

# def is_probable_name(word, next_word):
#     # detect simple names like Rahul Sharma
#     if word.istitle() and next_word and next_word.istitle():
#         return True
#     return False

# def mask_pdf(input_pdf, output_pdf, fields):
#     doc = fitz.open(input_pdf)

#     for page in doc:
#         words = page.get_text("words")

#         current_field = None
#         last_y = None

#         for i, w in enumerate(words):
#             rect = fitz.Rect(w[:4])
#             word = w[4]
#             lower = word.lower()
#             y = round(rect.y0, 1)

#             # 🔍 Detect new line (label detection)
#             if last_y is None or abs(y - last_y) > 5:
#                 if "name" in lower:
#                     current_field = "Name"
#                 elif "phone" in lower:
#                     current_field = "Phone"
#                 elif "email" in lower:
#                     current_field = "Email"
#                 elif "addre" in lower:
#                     current_field = "Address"
#                 else:
#                     current_field = None

#                 last_y = y
#                 continue

#             masked = None

#             # 🔷 1. LABEL-BASED MASKING
#             if current_field in fields:

#                 if current_field == "Name":
#                     if word.isalpha():
#                         masked = mask_partial(word)

#                 elif current_field == "Phone":
#                     if re.fullmatch(r"\d{10}", word):
#                         masked = mask_partial(word)

#                 elif current_field == "Email":
#                     if "@" in word or "." in word:
#                         masked = mask_partial(word)

#             # 🔷 2. AUTO NAME DETECTION (NO LABEL)
#             if masked is None and "Name" in fields:
#                 next_word = None
#                 if i + 1 < len(words):
#                     next_word = words[i + 1][4]

#                 if is_probable_name(word, next_word):
#                     masked = mask_partial(word)

#             # 🔷 3. AUTO PHONE DETECTION
#             if masked is None and "Phone" in fields:
#                 if re.fullmatch(r"\d{10}", word):
#                     if word.startswith(("6", "7", "8", "9")):
#                         masked = mask_partial(word)

#             # 🔷 4. AUTO EMAIL DETECTION
#             if masked is None and "Email" in fields:
#                 if "@" in word and "." in word:
#                     masked = mask_partial(word)

#             # 🔴 Apply maskinga
#             if masked:
#                 page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1))
#                 page.insert_text(
#                     (rect.x0, rect.y1 - 2),
#                     masked,
#                     fontsize=10,
#                     fontname="helv",
#                     color=(0, 0, 0)
#                 )

#     doc.save(output_pdf)
# import fitz
# import re


# def mask_partial(text):
#     text = text.strip()
#     if len(text) <= 4:
#         return "*" * len(text)
#     return text[0] + "*" * (len(text) - 2) + text[-1]


# def mask_pdf(input_pdf, output_pdf, fields):
#     doc = fitz.open(input_pdf)

#     for page in doc:

#         # 🔥 Detect phones from full text
#         full_text = page.get_text()
#         phone_matches = re.findall(r"\b[6-9]\d{9}\b", full_text)

#         words = page.get_text("words")

#         current_field = None
#         last_y = None

#         for w in words:
#             rect = fitz.Rect(w[:4])
#             word = w[4]
#             lower = word.lower()
#             y = round(rect.y0, 1)

#             if last_y is None or abs(y - last_y) > 5:
#                 if "name" in lower:
#                     current_field = "Name"
#                 elif "email" in lower or "mail" in lower:
#                     current_field = "Email"
#                 else:
#                     current_field = None

#                 last_y = y
#                 continue

#             masked = None

#             # NAME
#             if current_field == "Name" and "Name" in fields:
#                 if word.isalpha():
#                     masked = mask_partial(word)

#             # EMAIL
#             elif current_field == "Email" and "Email" in fields:
#                 if "@" in word:
#                     masked = mask_partial(word)

#             if masked:
#                 page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1))

#                 # 🔥 ALWAYS visible text (no textbox)
#                 page.insert_text(
#                     (rect.x0, rect.y0 + rect.height * 0.8),
#                     masked,
#                     fontsize=rect.height * 0.8,
#                     fontname="helv",
#                     color=(0, 0, 0)
#                 )

#         # 🔥 PHONE MASKING (BEST METHOD)
#         if "Phone" in fields:
#             for number in phone_matches:

#                 masked = mask_partial(number)
#                 areas = page.search_for(number)

#                 for rect in areas:
#                     page.draw_rect(rect, color=(1, 1, 1), fill=(1, 1, 1))

#                     # 🔥 FORCE TEXT DRAW (NO textbox)
#                     page.insert_text(
#                         (rect.x0, rect.y0 + rect.height * 0.8),
#                         masked,
#                         fontsize=rect.height * 0.8,
#                         fontname="helv",
#                         color=(0, 0, 0)
#                     )

#     doc.save(output_pdf)
#     print(f"✅ Masked PDF saved as: {output_pdf}")


# # RUN
# if __name__ == "__main__":
#     mask_pdf("input.pdf", "output_fixed.pdf", ["Name", "Phone", "Email"])
import fitz
import re
import spacy

nlp = spacy.load("en_core_web_sm")


def mask_partial(text):
    text = text.strip()
    if len(text) <= 4:
        return "*" * len(text)
    return text[0] + "*" * (len(text) - 2) + text[-1]


def clean_number(text):
    return re.sub(r"\D", "", text)


def mask_pdf(input_pdf, output_pdf, fields):
    doc = fitz.open(input_pdf)

    for page in doc:
        text = page.get_text()
        mask_items = []

        # =========================
        #  PHONE (always regex)
        # =========================
        if "Phone" in fields:
            phones = re.findall(r"(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}", text)
            for p in phones:
                cleaned = clean_number(p)
                mask_items.append((p, mask_partial(cleaned)))

        # =========================
        # EMAIL (always regex)
        # =========================
        if "Email" in fields:
            emails = re.findall(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text)
            for e in emails:
                mask_items.append((e, mask_partial(e)))

        # =========================
        #  NAME (HYBRID)
        # =========================
        if "Name" in fields:

            # 🔹 1. Label-based
            words = page.get_text("words")
            current_field = None
            last_y = None

            for w in words:
                rect = fitz.Rect(w[:4])
                word = w[4]
                lower = word.lower()
                y = round(rect.y0, 1)

                if last_y is None or abs(y - last_y) > 5:
                    if "name" in lower:
                        current_field = "Name"
                    else:
                        current_field = None

                    last_y = y
                    continue

                if current_field == "Name" and word.isalpha():
                    mask_items.append((word, mask_partial(word)))

            # 🔹 2. AI fallback
            doc_nlp = nlp(text)
            for ent in doc_nlp.ents:
                if ent.label_ == "PERSON" and len(ent.text.split()) >= 2:
                    masked = " ".join([mask_partial(w) for w in ent.text.split()])
                    mask_items.append((ent.text, masked))

        # =========================
        # 🔥 REMOVE DUPLICATES (SAFE)
        # =========================
        seen = set()
        clean_items = []

        for item in mask_items:
            if item[0] not in seen:
                clean_items.append(item)
                seen.add(item[0])

        mask_items = clean_items

        # =========================
        # 🔥 APPLY MASKING
        # =========================
        for original, masked in mask_items:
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

                except Exception as e:
                    print("Skip:", e)

    doc.save(output_pdf, garbage=4, deflate=True)
    doc.close()

    print(f"✅ Masked PDF saved: {output_pdf}")