pdfjsLib.GlobalWorkerOptions.workerSrc =
    "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

let pdfDoc = null;
let currentScale = 1.5;
let currentOutputFile = null;
let lastSelectionText = "";
let lastSelectionRect = null;
let maskHistory = [];
let currentMaskId = null;

// --- NEW: manual span-based selection state (replaces native window.getSelection) ---
let activeSpans = [];
let isDragging = false;
let dragAnchorSpan = null;

const canvasContainer = document.getElementById("canvasContainer");
const previewSection = document.getElementById("previewSection");
const emptyViewer = document.getElementById("emptyViewer");
const selectionToolbar = document.getElementById("selectionToolbar");
const toolbarMaskBtn = document.getElementById("toolbarMaskBtn");
const toolbarUnmaskBtn = document.getElementById("toolbarUnmaskBtn");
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
   NEW SELECTION ENGINE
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

/* ============================================================ */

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
    // Download button uses /download so the file is served with a private,
    // randomized filename — never the original uploaded filename.
    document.getElementById("downloadBtn").href = downloadUrlFor(outputFile);
    setViewerReady(true, "Preview ready");
    return loadPDF(previewUrlFor(outputFile)).then(function () {
        if (message) setStatus(message);
    });
}

function maskText(text, options) {
    const selectedText = (text || "").replace(/\s+/g, " ").trim();
    if (!selectedText) {
        setStatus("Select text in the preview first.");
        return Promise.resolve();
    }

    const previousFile = currentOutputFile;
    const formData = new FormData();
    formData.append("extra", selectedText);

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

            if (previousFile && data.masked_count > 0) {
                maskHistory.push({
                    beforeFile: previousFile,
                    afterFile: data.output_file,
                    text: selectedText
                });
            }

            const message = data.masked_count > 0
                ? "Masked: " + selectedText
                : "No matching text found: " + selectedText;

            return applyPreviewFile(data.output_file, message);
        })
        .catch(function (err) {
            console.error(err);
            setStatus("Error occurred while masking.");
        });
}

function maskSelected() {
    return maskText(lastSelectionText);
}

function unmaskSelectedWord(text) {
    const selectedText = (text || "").replace(/\s+/g, " ").trim();
    if (!selectedText) {
        setStatus("Select a masked word first.");
        return Promise.resolve();
    }

    hideSelectionToolbar();
    clearSpanSelection();
    setStatus("Unmasking: " + selectedText + " ...");

    const formData = new FormData();
    formData.append("text", selectedText);
    if (currentMaskId) formData.append("mask_id", currentMaskId);

    return fetch("/unmask_word", { method: "POST", body: formData })
        .then(function (res) { return res.json(); })
        .then(function (data) {
            if (data.output_file) {
                // Restored just this one AI-masked word.
                return applyPreviewFile(data.output_file, "Unmasked: " + (data.restored_text || selectedText));
            }
            // Not an AI-masked field (likely a manual mask) — fall back
            // to undoing the last manual mask action instead.
            return unmaskLast();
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

    maskText(text).then(function () {
        textInput.value = "";
    });
}

/* ---- Mouse handlers driving the new manual selection engine ---- */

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
    if (canvasContainer && canvasContainer.contains(event.target)) return;
    clearSpanSelection();
    hideSelectionToolbar();
});

if (toolbarMaskBtn) {
    toolbarMaskBtn.addEventListener("mousedown", function (event) {
        event.preventDefault();
    });
    toolbarMaskBtn.addEventListener("click", function () {
        maskText(lastSelectionText);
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