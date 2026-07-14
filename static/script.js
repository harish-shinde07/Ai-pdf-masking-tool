pdfjsLib.GlobalWorkerOptions.workerSrc =
    "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

let pdfDoc = null;
let currentScale = 1.5;
let currentOutputFile = null;
let lastSelectionText = "";
let lastSelectionRect = null;
let maskHistory = [];
let currentMaskId = null;

// --- manual span-based selection state (replaces native window.getSelection) ---
let activeSpans = [];
let isDragging = false;
let dragAnchorSpan = null;

const canvasContainer = document.getElementById("canvasContainer");
const previewSection = document.getElementById("previewSection");
const emptyViewer = document.getElementById("emptyViewer");
const selectionToolbar = document.getElementById("selectionToolbar");
const toolbarMaskBtn = document.getElementById("toolbarMaskBtn");
const toolbarUnmaskBtn = document.getElementById("toolbarUnmaskBtn");
const toolbarReplaceBtn = document.getElementById("toolbarReplaceBtn");
const viewerState = document.getElementById("viewerState");
const viewerDot = document.getElementById("viewerDot");

function previewUrlFor(filePath) {
    return "/preview?file=" + encodeURIComponent(filePath);
}

function downloadUrlFor(filePath) {
    return "/download?file=" + encodeURIComponent(filePath);
}

function setStatus(message) {
    const status = document.getElementById("status");
    if (status) status.innerText = message;
}

function setViewerReady(isReady, message) {
    if (emptyViewer) emptyViewer.style.display = isReady ? "none" : "grid";
    if (previewSection) previewSection.style.display = isReady ? "block" : "none";
    if (viewerState) viewerState.innerText = message || (isReady ? "Ready" : "No PDF loaded");
    if (viewerDot) viewerDot.style.background = isReady ? "#087443" : "#9aa7b8";
}

function hideSelectionToolbar() {
    if (!selectionToolbar) return;
    selectionToolbar.classList.remove("show");
    selectionToolbar.setAttribute("aria-hidden", "true");
}

function showSelectionToolbar(rect) {
    if (!selectionToolbar || !rect) return;

    selectionToolbar.classList.add("show");
    selectionToolbar.setAttribute("aria-hidden", "false");

    const toolbarRect = selectionToolbar.getBoundingClientRect();
    const gap = 10;
    let left = rect.left + rect.width / 2 - toolbarRect.width / 2;
    let top = rect.top - toolbarRect.height - gap;

    left = Math.max(12, Math.min(left, window.innerWidth - toolbarRect.width - 12));
    if (top < 12) top = rect.bottom + gap;

    selectionToolbar.style.left = left + "px";
    selectionToolbar.style.top = top + "px";
}

/* ============================================================
   REPLACE POPUP — lets the user swap the selected text for
   custom text instead of just masking it.
   ============================================================ */

let replacePopup = null;

function createReplacePopup() {
    if (replacePopup) return replacePopup;

    const popup = document.createElement("div");
    popup.id = "replaceTextPopup";
    popup.style.cssText =
        "position:fixed;left:0;top:0;display:none;z-index:25;gap:8px;align-items:center;" +
        "background:#111827;border:1px solid rgba(255,255,255,0.12);" +
        "border-radius:8px;box-shadow:0 16px 32px rgba(15,23,42,0.24);padding:10px;";

    popup.innerHTML =
        '<input type="text" id="replaceTextInput" placeholder="Replacement text" ' +
        'style="min-width:180px;height:34px;padding:0 10px;border-radius:6px;border:1px solid #374151;' +
        'background:#1f2937;color:#fff;font-size:13px;outline:none;font-family:inherit;">' +
        '<button type="button" id="replaceApplyBtn" style="height:34px;padding:0 12px;border:0;' +
        'border-radius:6px;background:#2563eb;color:#fff;font-size:13px;font-weight:700;cursor:pointer;">Apply</button>' +
        '<button type="button" id="replaceCancelBtn" style="height:34px;padding:0 12px;border:0;' +
        'border-radius:6px;background:transparent;color:#9ca3af;font-size:13px;font-weight:700;cursor:pointer;">Cancel</button>';

    document.body.appendChild(popup);
    replacePopup = popup;

    popup.querySelector("#replaceApplyBtn").addEventListener("click", function () {
        const input = document.getElementById("replaceTextInput");
        const value = input.value.trim();
        hideReplacePopup();
        if (value) replaceText(lastSelectionText, value);
    });

    popup.querySelector("#replaceCancelBtn").addEventListener("click", function () {
        hideReplacePopup();
    });

    popup.querySelector("#replaceTextInput").addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
            event.preventDefault();
            popup.querySelector("#replaceApplyBtn").click();
        } else if (event.key === "Escape") {
            hideReplacePopup();
        }
    });

    // Don't let the global mousedown listener clear the selection while
    // the user is interacting with this popup.
    popup.addEventListener("mousedown", function (event) {
        event.stopPropagation();
    });

    return popup;
}

function showReplacePopup(rect) {
    if (!rect) return;
    const popup = createReplacePopup();
    popup.style.display = "flex";

    const popupRect = popup.getBoundingClientRect();
    const gap = 10;
    let left = rect.left;
    let top = rect.bottom + gap;

    left = Math.max(12, Math.min(left, window.innerWidth - popupRect.width - 12));
    if (top + popupRect.height > window.innerHeight - 12) top = rect.top - popupRect.height - gap;

    popup.style.left = left + "px";
    popup.style.top = top + "px";

    const input = document.getElementById("replaceTextInput");
    input.value = "";
    input.focus();
}

function hideReplacePopup() {
    if (replacePopup) replacePopup.style.display = "none";
}

/* ============================================================
   SELECTION ENGINE
   Instead of trusting window.getSelection() (which follows DOM
   order and breaks badly on tables / multi-column PDF text),
   we track selection ourselves using each span's actual on-screen
   position. Only spans whose box visually intersects the dragged
   area get selected — guaranteed to match what the user sees.
   ============================================================ */

(function injectSelectionStyle() {
    const style = document.createElement("style");
    style.textContent =
        ".textLayer span { user-select: none !important; -webkit-user-select: none !important; }" +
        ".textLayer span.pdf-span-selected { background: rgba(37, 99, 235, 0.35) !important; border-radius: 2px; }";
    document.head.appendChild(style);
})();

function clearSpanSelection() {
    activeSpans.forEach(function (s) { s.classList.remove("pdf-span-selected"); });
    activeSpans = [];
}

function getAllSpans() {
    return Array.prototype.slice.call(canvasContainer.querySelectorAll(".textLayer span"));
}

function rectsIntersect(a, b) {
    return !(b.left > a.right || b.right < a.left || b.top > a.bottom || b.bottom < a.top);
}

function selectSpansBetween(spanA, spanB) {
    const ra = spanA.getBoundingClientRect();
    const rb = spanB.getBoundingClientRect();

    const box = {
        left: Math.min(ra.left, rb.left),
        right: Math.max(ra.right, rb.right),
        top: Math.min(ra.top, rb.top),
        bottom: Math.max(ra.bottom, rb.bottom)
    };

    const spans = getAllSpans().filter(function (s) {
        return rectsIntersect(box, s.getBoundingClientRect());
    });

    // Reading order: top-to-bottom, then left-to-right (groups same-line spans together)
    spans.sort(function (s1, s2) {
        const r1 = s1.getBoundingClientRect();
        const r2 = s2.getBoundingClientRect();
        if (Math.abs(r1.top - r2.top) > 4) return r1.top - r2.top;
        return r1.left - r2.left;
    });

    return spans;
}

function applySpanSelection(spans) {
    clearSpanSelection();
    spans.forEach(function (s) { s.classList.add("pdf-span-selected"); });
    activeSpans = spans;
}

function updateToolbarFromSpanSelection() {
    if (!activeSpans.length) {
        hideSelectionToolbar();
        return;
    }

    const text = activeSpans.map(function (s) { return s.textContent; })
        .join(" ")
        .replace(/\s+/g, " ")
        .trim();

    if (!text) {
        hideSelectionToolbar();
        return;
    }

    const last = activeSpans[activeSpans.length - 1];
    const rect = last.getBoundingClientRect();

    lastSelectionText = text;
    lastSelectionRect = rect;
    showSelectionToolbar(rect);
}

/* ============================================================
   PDF-SPACE POSITION TRACKING
   Every span records its own exact position in PDF page space
   (points, top-left origin, same coordinate system PyMuPDF uses
   for page.rect / search_for results). This is what lets the
   backend tell apart multiple identical occurrences of the same
   word and act on the exact one the user selected.
   ============================================================ */

function getSelectionPdfContext() {
    if (!activeSpans.length) return null;

    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    let pageNum = null;

    activeSpans.forEach(function (s) {
        const p = parseInt(s.dataset.pageNum, 10);
        if (!isNaN(p)) pageNum = p;

        const sx0 = parseFloat(s.dataset.pdfX0);
        const sy0 = parseFloat(s.dataset.pdfY0);
        const sx1 = parseFloat(s.dataset.pdfX1);
        const sy1 = parseFloat(s.dataset.pdfY1);

        if (!isNaN(sx0) && sx0 < x0) x0 = sx0;
        if (!isNaN(sy0) && sy0 < y0) y0 = sy0;
        if (!isNaN(sx1) && sx1 > x1) x1 = sx1;
        if (!isNaN(sy1) && sy1 > y1) y1 = sy1;
    });

    if (pageNum === null || x0 === Infinity) return null;
    return { page_num: pageNum, rect: [x0, y0, x1, y1] };
}

/* Finds every rendered span whose PDF-space position overlaps a patch the
   backend just changed, and tags it with that patch's action_id so a later
   Unmask click can restore precisely that occurrence — not just any span
   with matching text. */
function tagSpansForPatches(patches) {
    if (!patches || !patches.length) return;
    const allSpans = getAllSpans();

    patches.forEach(function (patch) {
        const px0 = patch.rect[0], py0 = patch.rect[1], px1 = patch.rect[2], py1 = patch.rect[3];

        allSpans.forEach(function (s) {
            const sp = parseInt(s.dataset.pageNum, 10);
            if (sp !== patch.page_num) return;

            const sx0 = parseFloat(s.dataset.pdfX0);
            const sy0 = parseFloat(s.dataset.pdfY0);
            const sx1 = parseFloat(s.dataset.pdfX1);
            const sy1 = parseFloat(s.dataset.pdfY1);

            const overlaps = !(px1 <= sx0 || px0 >= sx1 || py1 <= sy0 || py0 >= sy1);
            if (overlaps) {
                if (!s.dataset.originalText) s.dataset.originalText = s.textContent;
                s.dataset.actionId = patch.action_id;
            }
        });
    });
}

/* Restores span text + clears the action tag for exactly the spans that
   belong to a given action_id (i.e. exactly the occurrence being undone). */
function untagSpansByActionId(actionId) {
    const allSpans = getAllSpans();
    allSpans.forEach(function (s) {
        if (s.dataset.actionId === actionId) {
            s.textContent = s.dataset.originalText || s.textContent;
            delete s.dataset.actionId;
        }
    });
}

/* ============================================================
   PDF LOADING / RENDERING (full render — only used on first
   upload and on the "undo last" fallback path)
   ============================================================ */

function loadPDF(url) {
    hideSelectionToolbar();
    clearSpanSelection();
    return pdfjsLib.getDocument(url).promise.then(function (pdf) {
        pdfDoc = pdf;
        return renderAllPages(pdf);
    });
}

function renderAllPages(pdf) {
    if (!canvasContainer) return Promise.resolve();

    canvasContainer.innerHTML = "";
    const renderJobs = [];

    for (let pageNum = 1; pageNum <= pdf.numPages; pageNum++) {
        renderJobs.push(pdf.getPage(pageNum).then(function (page) {
            const viewport = page.getViewport({ scale: currentScale });
            const pageIndex = pageNum - 1; // 0-indexed, matches backend page_num

            const wrapper = document.createElement("div");
            wrapper.className = "pdf-page";
            wrapper.style.cssText =
                "position:relative;" +
                "width:" + viewport.width + "px;" +
                "height:" + viewport.height + "px;" +
                "margin:0 auto 22px auto;" +
                "display:block;";

            const canvas = document.createElement("canvas");
            canvas.height = viewport.height;
            canvas.width = viewport.width;
            canvas.style.cssText =
                "position:absolute;top:0;left:0;z-index:1;pointer-events:none;";

            const textLayerDiv = document.createElement("div");
            textLayerDiv.className = "textLayer";
            textLayerDiv.style.cssText =
                "position:absolute;" +
                "top:0;left:0;" +
                "width:" + viewport.width + "px;" +
                "height:" + viewport.height + "px;" +
                "z-index:2;";

            wrapper.appendChild(canvas);
            wrapper.appendChild(textLayerDiv);
            canvasContainer.appendChild(wrapper);

            const canvasJob = page.render({
                canvasContext: canvas.getContext("2d"),
                viewport: viewport
            }).promise;

            const textJob = page.getTextContent().then(function (textContent) {
                textContent.items.forEach(function (item) {
                    if (!item.str || item.str.trim() === "") return;

                    const tx = item.transform;
                    const fontHeight = Math.sqrt(tx[2] * tx[2] + tx[3] * tx[3]);
                    const angle = Math.atan2(tx[1], tx[0]);
                    const point = viewport.convertToViewportPoint(tx[4], tx[5]);
                    const fontSize = fontHeight * currentScale;
                    const width = item.width * currentScale;

                    const span = document.createElement("span");
                    span.textContent = item.str;
                    span.style.cssText =
                        "position:absolute;" +
                        "left:" + point[0] + "px;" +
                        "top:" + (point[1] - fontSize) + "px;" +
                        "font-size:" + fontSize + "px;" +
                        "font-family:sans-serif;" +
                        "white-space:pre;" +
                        "transform-origin:0% 0%;" +
                        "color:transparent;" +
                        "cursor:text;" +
                        "pointer-events:auto;";

                    // Exact PDF-space (unscaled, points, top-left origin)
                    // position — this is what makes per-occurrence mask and
                    // unmask possible instead of matching by text alone.
                    span.dataset.pageNum = String(pageIndex);
                    span.dataset.pdfX0 = String(point[0] / currentScale);
                    span.dataset.pdfY0 = String((point[1] - fontSize) / currentScale);
                    span.dataset.pdfX1 = String((point[0] + width) / currentScale);
                    span.dataset.pdfY1 = String(point[1] / currentScale);

                    textLayerDiv.appendChild(span);

                    let scaleX = 1;
                    if (item.width > 0) {
                        const naturalWidth = span.getBoundingClientRect().width;
                        if (naturalWidth > 0) scaleX = width / naturalWidth;
                    }

                    const rotation = angle !== 0
                        ? " rotate(" + (-angle * 180 / Math.PI) + "deg)"
                        : "";
                    span.style.transform = "scaleX(" + scaleX + ")" + rotation;
                });
            });

            return Promise.all([canvasJob, textJob]);
        }));
    }

    return Promise.all(renderJobs);
}

function applyPreviewFile(outputFile, message) {
    currentOutputFile = outputFile;
    document.getElementById("downloadBtn").href = downloadUrlFor(outputFile);
    setViewerReady(true, "Preview ready");
    return loadPDF(previewUrlFor(outputFile)).then(function () {
        if (message) setStatus(message);
    });
}

/* ============================================================
   INSTANT PATCH RENDERING
   The backend returns small base64 PNG crops for exactly the
   rect(s) that changed. We paint them straight onto the existing
   <canvas> for that page — no reload, no re-render, no lost
   scroll position.
   ============================================================ */

function pageWrapperAt(pageNum) {
    return canvasContainer.children[pageNum];
}

function drawPatchOnCanvas(patch) {
    return new Promise(function (resolve) {
        const wrapper = pageWrapperAt(patch.page_num);
        const canvas = wrapper && wrapper.querySelector("canvas");
        if (!canvas) { resolve(); return; }
        const ctx = canvas.getContext("2d");

        const x = patch.rect[0] * currentScale;
        const y = patch.rect[1] * currentScale;
        const w = (patch.rect[2] - patch.rect[0]) * currentScale;
        const h = (patch.rect[3] - patch.rect[1]) * currentScale;

        const img = new Image();
        img.onload = function () {
            ctx.drawImage(img, x, y, w, h);
            resolve();
        };
        img.onerror = function () { resolve(); };
        img.src = patch.image;
    });
}

function applyPatches(patches) {
    if (!patches || !patches.length) return Promise.resolve();
    return Promise.all(patches.map(drawPatchOnCanvas));
}

function setOutputFile(outputFile) {
    currentOutputFile = outputFile;
    document.getElementById("downloadBtn").href = downloadUrlFor(outputFile);
}

/* ============================================================
   MASK / REPLACE / UNMASK — all instant, patch-based, and
   scoped to the exact occurrence the user selected.
   ============================================================ */

function maskText(text, context) {
    const selectedText = (text || "").replace(/\s+/g, " ").trim();
    if (!selectedText) {
        setStatus("Select text in the preview first.");
        return Promise.resolve();
    }

    // Capture the selected occurrence's exact page/position BEFORE we clear
    // the selection below. Passing `null` explicitly (e.g. from the manual
    // sidebar text box) skips position targeting and masks every match.
    const ctx = context !== undefined ? context : getSelectionPdfContext();

    const formData = new FormData();
    formData.append("extra", selectedText);
    if (ctx) {
        formData.append("page_num", String(ctx.page_num));
        formData.append("rect", JSON.stringify(ctx.rect));
    }

    hideSelectionToolbar();
    clearSpanSelection();
    setStatus("Masking: " + selectedText + " ...");

    return fetch("/mask_extra", { method: "POST", body: formData })
        .then(function (res) { return res.json(); })
        .then(function (data) {
            if (!data.output_file) {
                setStatus("Masking failed.");
                return;
            }

            setOutputFile(data.output_file);
            tagSpansForPatches(data.patches);

            return applyPatches(data.patches).then(function () {
                setStatus(data.masked_count > 0
                    ? "Masked: " + selectedText
                    : "No matching text found: " + selectedText);
            });
        })
        .catch(function (err) {
            console.error(err);
            setStatus("Error occurred while masking.");
        });
}

function maskSelected() {
    return maskText(lastSelectionText);
}

function replaceText(original, replacement, context) {
    const target = (original || "").replace(/\s+/g, " ").trim();
    const newText = (replacement || "").trim();

    if (!target) {
        setStatus("Select text in the preview first.");
        return Promise.resolve();
    }
    if (!newText) {
        setStatus("Type a replacement first.");
        return Promise.resolve();
    }

    const ctx = context !== undefined ? context : getSelectionPdfContext();

    hideSelectionToolbar();
    clearSpanSelection();
    setStatus("Replacing: " + target + " -> " + newText + " ...");

    const formData = new FormData();
    formData.append("target", target);
    formData.append("replacement", newText);
    if (ctx) {
        formData.append("page_num", String(ctx.page_num));
        formData.append("rect", JSON.stringify(ctx.rect));
    }

    return fetch("/replace_text", { method: "POST", body: formData })
        .then(function (res) { return res.json(); })
        .then(function (data) {
            if (!data.output_file) {
                setStatus("Replace failed.");
                return;
            }

            setOutputFile(data.output_file);
            tagSpansForPatches(data.patches);

            return applyPatches(data.patches).then(function () {
                setStatus(data.replaced_count > 0
                    ? "Replaced: " + target + " -> " + newText
                    : "No matching text found: " + target);
            });
        })
        .catch(function (err) {
            console.error(err);
            setStatus("Error occurred while replacing.");
        });
}

function unmaskSelectedWord(text) {
    const selectedText = (text || "").replace(/\s+/g, " ").trim();
    const span = activeSpans[0];

    if (!selectedText && !span) {
        setStatus("Select a masked word first.");
        return Promise.resolve();
    }

    // Capture position before clearing, in case we need to disambiguate an
    // AI-masked field below.
    const context = getSelectionPdfContext();

    hideSelectionToolbar();

    // Case 1: this exact occurrence was masked/replaced earlier in this
    // session (toolbar or manual text box) — we know its action_id, so we
    // restore precisely that occurrence, not any other span with the same
    // text.
    if (span && span.dataset.actionId) {
        const actionId = span.dataset.actionId;
        clearSpanSelection();
        setStatus("Unmasking: " + selectedText + " ...");

        const formData = new FormData();
        formData.append("action_id", actionId);

        return fetch("/unmask_manual", { method: "POST", body: formData })
            .then(function (res) { return res.json(); })
            .then(function (data) {
                if (!data.output_file) {
                    setStatus("Unmask failed.");
                    return;
                }

                setOutputFile(data.output_file);
                untagSpansByActionId(actionId);

                return applyPatches(data.patches).then(function () {
                    setStatus("Unmasked: " + (data.restored_text || selectedText));
                });
            })
            .catch(function (err) {
                console.error(err);
                setStatus("Error occurred while unmasking.");
            });
    }

    // Case 2: this text was masked automatically during the initial AI
    // upload pass. Send along the exact page/position so the backend can
    // pick the correct occurrence among any duplicates instead of always
    // restoring the first match.
    clearSpanSelection();
    setStatus("Unmasking: " + selectedText + " ...");

    const formData = new FormData();
    formData.append("text", selectedText);
    if (currentMaskId) formData.append("mask_id", currentMaskId);
    if (context) {
        formData.append("page_num", String(context.page_num));
        formData.append("rect", JSON.stringify(context.rect));
    }

    return fetch("/unmask_word", { method: "POST", body: formData })
        .then(function (res) { return res.json(); })
        .then(function (data) {
            if (!data.output_file) {
                setStatus("Nothing to unmask for: " + selectedText);
                return;
            }

            setOutputFile(data.output_file);

            return applyPatches([data.patch]).then(function () {
                setStatus("Unmasked: " + (data.restored_text || selectedText));
            });
        })
        .catch(function (err) {
            console.error(err);
            setStatus("Error occurred while unmasking.");
        });
}

function unmaskLast() {
    const lastMask = maskHistory.pop();
    if (!lastMask) {
        setStatus("Nothing to unmask yet.");
        hideSelectionToolbar();
        return Promise.resolve();
    }

    hideSelectionToolbar();
    clearSpanSelection();
    setStatus("Restoring: " + lastMask.text + " ...");

    const formData = new FormData();
    formData.append("file", lastMask.beforeFile);

    return fetch("/restore_preview", { method: "POST", body: formData })
        .then(function (res) { return res.json(); })
        .then(function (data) {
            if (!data.output_file) {
                setStatus("Unmask failed.");
                return;
            }
            return applyPreviewFile(data.output_file, "Unmasked: " + lastMask.text);
        })
        .catch(function (err) {
            console.error(err);
            setStatus("Error occurred while unmasking.");
        });
}

function uploadPDF() {
    const fileInput = document.getElementById("pdfFile");

    if (fileInput.files.length === 0) {
        setStatus("Please select a PDF file.");
        return;
    }

    const formData = new FormData();
    formData.append("pdf", fileInput.files[0]);

    document.querySelectorAll("input[type=checkbox]:checked").forEach(function (cb) {
        formData.append("fields", cb.value);
    });

    setStatus("Processing PDF...");
    setViewerReady(false, "Processing");
    maskHistory = [];

    fetch("/mask", { method: "POST", body: formData })
        .then(function (res) { return res.json(); })
        .then(function (data) {
            if (!data.output_file) {
                setStatus("Failed to process PDF.");
                setViewerReady(false, "No PDF loaded");
                return;
            }

            // Track this upload's mask session so individual AI-masked
            // words can be restored one at a time via /unmask_word.
            currentMaskId = data.mask_id || null;

            applyPreviewFile(data.output_file, "Done. Select text in the preview to mask or unmask.");
        })
        .catch(function (err) {
            console.error(err);
            setStatus("Error occurred while processing.");
            setViewerReady(false, "No PDF loaded");
        });
}

function maskExtra() {
    const textInput = document.getElementById("extraText");
    const text = textInput.value.replace(/\s+/g, " ").trim();

    if (!text) {
        setStatus("Type text to mask first.");
        return;
    }

    // Explicitly pass null: this box has no canvas selection behind it, so
    // every occurrence in the document should be masked (each still gets
    // its own independent undo action on the backend).
    maskText(text, null).then(function () {
        textInput.value = "";
    });
}

/* ---- Mouse handlers driving the manual selection engine ---- */

if (canvasContainer) {
    canvasContainer.addEventListener("mousedown", function (event) {
        const span = event.target.closest(".textLayer span");
        if (!span) {
            clearSpanSelection();
            hideSelectionToolbar();
            return;
        }
        isDragging = true;
        dragAnchorSpan = span;
        applySpanSelection([span]); // selecting just this one word/span so far
        hideSelectionToolbar();
        event.preventDefault();
    });

    canvasContainer.addEventListener("mousemove", function (event) {
        if (!isDragging || !dragAnchorSpan) return;
        const hovered = event.target.closest(".textLayer span");
        const currentSpan = hovered || dragAnchorSpan;
        const spans = selectSpansBetween(dragAnchorSpan, currentSpan);
        applySpanSelection(spans.length ? spans : [dragAnchorSpan]);
    });

    canvasContainer.addEventListener("mouseup", function () {
        isDragging = false;
        dragAnchorSpan = null;
        window.setTimeout(updateToolbarFromSpanSelection, 0);
    });

    canvasContainer.addEventListener("scroll", function () {
        if (selectionToolbar && selectionToolbar.classList.contains("show") && activeSpans.length) {
            updateToolbarFromSpanSelection();
        }
    });
}

document.addEventListener("mousedown", function (event) {
    if (selectionToolbar && selectionToolbar.contains(event.target)) return;
    if (replacePopup && replacePopup.contains(event.target)) return;
    if (canvasContainer && canvasContainer.contains(event.target)) return;
    clearSpanSelection();
    hideSelectionToolbar();
    hideReplacePopup();
});

if (toolbarMaskBtn) {
    toolbarMaskBtn.addEventListener("mousedown", function (event) {
        event.preventDefault();
    });
    toolbarMaskBtn.addEventListener("click", function () {
        maskText(lastSelectionText);
    });
}

if (toolbarReplaceBtn) {
    toolbarReplaceBtn.addEventListener("mousedown", function (event) {
        event.preventDefault();
    });
    toolbarReplaceBtn.addEventListener("click", function () {
        if (!lastSelectionText) return;
        showReplacePopup(lastSelectionRect);
    });
}

if (toolbarUnmaskBtn) {
    toolbarUnmaskBtn.addEventListener("mousedown", function (event) {
        event.preventDefault();
    });
    toolbarUnmaskBtn.addEventListener("click", function () {
        unmaskSelectedWord(lastSelectionText);
    });
}