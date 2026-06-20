// // function uploadPDF() {
// //     let fileInput = document.getElementById("pdfFile");
// //     let status = document.getElementById("status");

// //     if (fileInput.files.length === 0) {
// //         status.innerText = "❌ Please select a file";
// //         return;
// //     }

// //     let formData = new FormData();
// //     formData.append("pdf", fileInput.files[0]);

// //     // ✅ Get selected checkboxes
// //     let checkboxes = document.querySelectorAll("input[type=checkbox]:checked");

// //     checkboxes.forEach(cb => {
// //         formData.append("fields", cb.value);
// //     });

// //     status.innerText = "⏳ Processing...";

// //     fetch("/mask", {
// //         method: "POST",
// //         body: formData
// //     })
// //     .then(response => response.blob())
// //     // .then(blob => {
// //     //     let url = window.URL.createObjectURL(blob);
// //     //     let a = document.createElement("a");
// //     //     a.href = url;
// //     //     a.download = "masked.pdf";
// //     //     a.click();

// //     //     status.innerText = "✅ Done!";
// //     // })
// //     .then(response => response.json())
// // .then(data => {
// //     if (!data.output_file) {
// //         status.innerText = "❌ Failed to generate preview";
// //         return;
// //     }

// //     let previewUrl = "/preview?file=" + encodeURIComponent(data.output_file);

// //     // 🔥 open preview in new tab
// //     window.open(previewUrl, "_blank");

// //     status.innerText = "✅ Preview opened";
// // })
// // }

// let pdfDoc = null;
// let currentPage = 1;

// function loadPDF(url) {
//     pdfjsLib.getDocument(url).promise.then(function(pdf) {
//         pdfDoc = pdf;
//         renderPage(currentPage);
//     });
// }

// function renderPage(num) {
//     pdfDoc.getPage(num).then(function(page) {

//         let canvas = document.getElementById("pdfCanvas");
//         let ctx = canvas.getContext("2d");

//         let viewport = page.getViewport({ scale: 1.5 });

//         canvas.height = viewport.height;
//         canvas.width = viewport.width;

//         let renderContext = {
//             canvasContext: ctx,
//             viewport: viewport
//         };

//         page.render(renderContext);
//     });
// }
// console.log("JS Loaded");

// function uploadPDF() {
//     let fileInput = document.getElementById("pdfFile");
//     let status = document.getElementById("status");

//     if (fileInput.files.length === 0) {
//         status.innerText = "❌ Please select a file";
//         return;
//     }

//     let formData = new FormData();
//     formData.append("pdf", fileInput.files[0]);

//     let checkboxes = document.querySelectorAll("input[type=checkbox]:checked");
//     checkboxes.forEach(cb => {
//         formData.append("fields", cb.value);
//     });

//     status.innerText = "⏳ Processing...";

//     fetch("/mask", {
//         method: "POST",
//         body: formData
//     })
//     .then(res => res.json())   // ✅ ONLY JSON
//     .then(data => {
//         if (!data.output_file) {
//             status.innerText = "❌ Failed";
//             return;
//         }

//         let previewUrl = "/preview?file=" + encodeURIComponent(data.output_file);

//         // 🔥 SHOW IN IFRAME
//         document.getElementById("pdfPreview").src = previewUrl;
//         //loadPDF(previewUrl);

//         // 🔥 SHOW PREVIEW SECTION
//         document.getElementById("previewSection").style.display = "block";

//         // 🔥 DOWNLOAD LINK
//         document.getElementById("downloadBtn").href = previewUrl;

//         status.innerText = "✅ Done!";
//     })
//     .catch(err => {
//         console.error(err);
//         status.innerText = "❌ Error occurred";
//     });
// }

// function maskExtra() {
//     console.log("Extra mask clicked");   // 🔥 debug

//     let text = document.getElementById("extraText").value;

//     if (!text) {
//         alert("Enter text to mask");
//         return;
//     }

//     let formData = new FormData();
//     formData.append("extra", text);

//     fetch("/mask_extra", {
//         method: "POST",
//         body: formData
//     })
//     .then(res => res.json())
//     .then(data => {
//         console.log(data);  // 🔥 debug

//         let previewUrl = "/preview?file=" + encodeURIComponent(data.output_file);

//         // 🔥 update preview
//         document.getElementById("pdfPreview").src = previewUrl;
//         //loadPDF(previewUrl);
//     })
//     .catch(err => console.error(err));
// }
// document.getElementById("pdfCanvas").addEventListener("click", function(event) {

//     let x = event.offsetX;
//     let y = event.offsetY;

//     console.log("Clicked at:", x, y);

//     // send to backend
//     fetch("/mask_by_position", {
//         method: "POST",
//         headers: {"Content-Type": "application/json"},
//         body: JSON.stringify({ x: x, y: y })
//     })
//     .then(res => res.json())
//     .then(data => {
//         let previewUrl = "/preview?file=" + encodeURIComponent(data.output_file);

//         loadPDF(previewUrl); // reload updated PDF
//     });
// });
// // function maskExtra() {
// //     let text = document.getElementById("extraText").value;

// //     if (!text) {
// //         alert("Enter text to mask");
// //         return;
// //     }

// //     let formData = new FormData();
// //     formData.append("extra", text);

// //     fetch("/mask_extra", {
// //         method: "POST",
// //         body: formData
// //     })
// //     .then(res => res.json())
// //     .then(data => {
// //         let previewUrl = "/preview?file=" + encodeURIComponent(data.output_file);

// //         // 🔥 UPDATE PREVIEW (not new tab)
// //         document.getElementById("pdfPreview").src = previewUrl;
// //     })
// //     .catch(err => console.error(err));
// // }

// pdfjsLib.GlobalWorkerOptions.workerSrc =
//   "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

// let pdfDoc = null;
// let currentScale = 1.5;
// let currentOutputFile = null;

// function loadPDF(url) {
//     pdfjsLib.getDocument(url).promise.then(function (pdf) {
//         pdfDoc = pdf;
//         renderAllPages(pdf);
//     });
// }

// function renderAllPages(pdf) {
//     const container = document.getElementById("canvasContainer");
//     container.innerHTML = "";

//     for (let pageNum = 1; pageNum <= pdf.numPages; pageNum++) {
//         pdf.getPage(pageNum).then(function (page) {
//             const viewport = page.getViewport({ scale: currentScale });

//             // Wrapper: exact pixel size, relative positioning
//             const wrapper = document.createElement("div");
//             wrapper.style.cssText =
//                 "position:relative;" +
//                 "width:" + viewport.width + "px;" +
//                 "height:" + viewport.height + "px;" +
//                 "margin:0 auto 8px auto;" +
//                 "display:block;";

//             // Canvas: bottom, no pointer events so text layer gets mouse
//             const canvas = document.createElement("canvas");
//             canvas.height = viewport.height;
//             canvas.width = viewport.width;
//             canvas.style.cssText =
//                 "position:absolute;top:0;left:0;z-index:1;pointer-events:none;";

//             // Text layer div: sits on top, selectable
//             const textLayerDiv = document.createElement("div");
//             textLayerDiv.className = "textLayer";
//             textLayerDiv.style.cssText =
//                 "position:absolute;" +
//                 "top:0;left:0;" +
//                 "width:" + viewport.width + "px;" +
//                 "height:" + viewport.height + "px;" +
//                 "z-index:2;";

//             wrapper.appendChild(canvas);
//             wrapper.appendChild(textLayerDiv);
//             container.appendChild(wrapper);

//             // Render PDF to canvas
//             page.render({ canvasContext: canvas.getContext("2d"), viewport });

//             // Build text layer manually for full control
//             page.getTextContent().then(function (textContent) {
//                 // Place each text item as an absolutely positioned span
//                 textContent.items.forEach(function (item) {
//                     if (!item.str || item.str.trim() === "") return;

//                     // item.transform = [scaleX, skewY, skewX, scaleY, x, y]
//                     // y in PDF space (bottom-left origin) -> flip to CSS (top-left)
//                     var tx = item.transform;
//                     var fontHeight = Math.sqrt(tx[2] * tx[2] + tx[3] * tx[3]);
//                     var angle = Math.atan2(tx[1], tx[0]);

//                     // Convert PDF coords to viewport coords
//                     var pt = viewport.convertToViewportPoint(tx[4], tx[5]);
//                     var x = pt[0];
//                     var y = pt[1];

//                     // Width in viewport space
//                     var width = item.width * currentScale;

//                     // Font size in viewport space
//                     var fontSize = fontHeight * currentScale;

//                     var span = document.createElement("span");
//                     span.textContent = item.str;

//                     var transform = "translate(" + x + "px," + y + "px)";
//                     if (angle !== 0) {
//                         transform += " rotate(" + (-angle * 180 / Math.PI) + "deg)";
//                     }

//                     // Scale span text to match actual rendered width
//                     var scaleX = 1;
//                     if (item.width > 0) {
//                         // measure natural width then scale
//                         span.style.cssText =
//                             "position:absolute;" +
//                             "top:0;left:0;" +
//                             "font-size:" + fontSize + "px;" +
//                             "font-family:sans-serif;" +
//                             "white-space:pre;" +
//                             "transform-origin:0% 0%;" +
//                             "color:transparent;" +
//                             "cursor:text;" +
//                             "pointer-events:auto;" +
//                             "user-select:text;" +
//                             "-webkit-user-select:text;";
//                         textLayerDiv.appendChild(span);

//                         var naturalWidth = span.getBoundingClientRect().width;
//                         if (naturalWidth > 0) {
//                             scaleX = width / naturalWidth;
//                         }

//                         span.style.transform =
//                             transform + " scaleX(" + scaleX + ")";
//                     } else {
//                         span.style.cssText =
//                             "position:absolute;" +
//                             "top:0;left:0;" +
//                             "font-size:" + fontSize + "px;" +
//                             "font-family:sans-serif;" +
//                             "white-space:pre;" +
//                             "transform-origin:0% 0%;" +
//                             "transform:" + transform + ";" +
//                             "color:transparent;" +
//                             "cursor:text;" +
//                             "pointer-events:auto;" +
//                             "user-select:text;" +
//                             "-webkit-user-select:text;";
//                         textLayerDiv.appendChild(span);
//                     }
//                 });
//             });
//         });
//     }
// }

// function maskSelected() {
//     const selection = window.getSelection();
//     const selectedText = selection ? selection.toString().trim() : "";

//     if (!selectedText) {
//         alert("Please highlight some text in the preview first, then click Mask Selected.");
//         return;
//     }

//     window.getSelection().removeAllRanges();

//     const formData = new FormData();
//     formData.append("extra", selectedText);

//     const status = document.getElementById("status");
//     status.innerText = "Masking: " + selectedText + " ...";

//     fetch("/mask_extra", { method: "POST", body: formData })
//         .then(function(res) { return res.json(); })
//         .then(function(data) {
//             if (data.output_file) {
//                 currentOutputFile = data.output_file;
//                 document.getElementById("downloadBtn").href =
//                     "/preview?file=" + encodeURIComponent(data.output_file);
//                 loadPDF("/preview?file=" + encodeURIComponent(data.output_file));
//                 status.innerText = "✅ Masked: " + selectedText;
//             } else {
//                 status.innerText = "❌ Masking failed";
//             }
//         })
//         .catch(function(err) {
//             console.error(err);
//             status.innerText = "❌ Error occurred";
//         });
// }

// function uploadPDF() {
//     const fileInput = document.getElementById("pdfFile");
//     const status = document.getElementById("status");

//     if (fileInput.files.length === 0) {
//         status.innerText = "Please select a file";
//         return;
//     }

//     const formData = new FormData();
//     formData.append("pdf", fileInput.files[0]);

//     document.querySelectorAll("input[type=checkbox]:checked").forEach(function(cb) {
//         formData.append("fields", cb.value);
//     });

//     status.innerText = "⏳ Processing...";

//     fetch("/mask", { method: "POST", body: formData })
//         .then(function(res) { return res.json(); })
//         .then(function(data) {
//             if (!data.output_file) {
//                 status.innerText = "❌ Failed";
//                 return;
//             }

//             currentOutputFile = data.output_file;
//             var previewUrl = "/preview?file=" + encodeURIComponent(data.output_file);

//             document.getElementById("previewSection").style.display = "block";
//             document.getElementById("downloadBtn").href = previewUrl;
//             loadPDF(previewUrl);

//             status.innerText = "✅ Done! Drag to highlight text, then click Mask Selected.";
//         })
//         .catch(function(err) {
//             console.error(err);
//             status.innerText = "❌ Error occurred";
//         });
// }

// function maskExtra() {
//     const text = document.getElementById("extraText").value.trim();
//     if (!text) {
//         alert("Enter text to mask");
//         return;
//     }

//     const formData = new FormData();
//     formData.append("extra", text);

//     const status = document.getElementById("status");
//     status.innerText = "Masking: " + text + " ...";

//     fetch("/mask_extra", { method: "POST", body: formData })
//         .then(function(res) { return res.json(); })
//         .then(function(data) {
//             if (data.output_file) {
//                 currentOutputFile = data.output_file;
//                 document.getElementById("downloadBtn").href =
//                     "/preview?file=" + encodeURIComponent(data.output_file);
//                 loadPDF("/preview?file=" + encodeURIComponent(data.output_file));
//                 document.getElementById("extraText").value = "";
//                 status.innerText = "✅ Masked: " + text;
//             }
//         })
//         .catch(function(err) { console.error(err); });
// }


pdfjsLib.GlobalWorkerOptions.workerSrc =
  "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

let pdfDoc = null;
let currentScale = 1.5;
let currentOutputFile = null;

function loadPDF(url) {
    pdfjsLib.getDocument(url).promise.then(function (pdf) {
        pdfDoc = pdf;
        renderAllPages(pdf);
    });
}

function renderAllPages(pdf) {
    const container = document.getElementById("canvasContainer");
    container.innerHTML = "";

    for (let pageNum = 1; pageNum <= pdf.numPages; pageNum++) {
        pdf.getPage(pageNum).then(function (page) {
            const viewport = page.getViewport({ scale: currentScale });

            const wrapper = document.createElement("div");
            wrapper.style.cssText =
                "position:relative;" +
                "width:" + viewport.width + "px;" +
                "height:" + viewport.height + "px;" +
                "margin:0 auto 8px auto;" +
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
            container.appendChild(wrapper);

            page.render({ canvasContext: canvas.getContext("2d"), viewport });

            page.getTextContent().then(function (textContent) {
                textContent.items.forEach(function (item) {
                    if (!item.str || item.str.trim() === "") return;

                    var tx = item.transform;
                    var fontHeight = Math.sqrt(tx[2] * tx[2] + tx[3] * tx[3]);
                    var angle = Math.atan2(tx[1], tx[0]);

                    // ✅ FIX 1: subtract fontSize to go from baseline → glyph top
                    var pt = viewport.convertToViewportPoint(tx[4], tx[5]);
                    var fontSize = fontHeight * currentScale;
                    var x = pt[0];
                    var y = pt[1] - fontSize;

                    var width = item.width * currentScale;

                    var span = document.createElement("span");
                    span.textContent = item.str;

                    // ✅ FIX 2: position with left/top, NOT translate()
                    span.style.cssText =
                        "position:absolute;" +
                        "left:" + x + "px;" +
                        "top:"  + y + "px;" +
                        "font-size:" + fontSize + "px;" +
                        "font-family:sans-serif;" +
                        "white-space:pre;" +
                        "transform-origin:0% 0%;" +
                        "color:transparent;" +
                        "cursor:text;" +
                        "pointer-events:auto;" +
                        "user-select:text;" +
                        "-webkit-user-select:text;";

                    textLayerDiv.appendChild(span);

                    // ✅ FIX 3: scaleX only in transform, no translate mixed in
                    var scaleX = 1;
                    if (item.width > 0) {
                        var naturalWidth = span.getBoundingClientRect().width;
                        if (naturalWidth > 0) scaleX = width / naturalWidth;
                    }

                    var rot = angle !== 0
                        ? " rotate(" + (-angle * 180 / Math.PI) + "deg)"
                        : "";

                    span.style.transform = "scaleX(" + scaleX + ")" + rot;
                });
            });
        });
    }
}

function maskSelected() {
    const selection = window.getSelection();
    const selectedText = selection
        ? selection.toString().replace(/\s+/g, " ").trim()
        : "";

    if (!selectedText) {
        alert("Please highlight some text in the preview first, then click Mask Selected.");
        return;
    }

    window.getSelection().removeAllRanges();

    const formData = new FormData();
    formData.append("extra", selectedText);

    const status = document.getElementById("status");
    status.innerText = "Masking: " + selectedText + " ...";

    fetch("/mask_extra", { method: "POST", body: formData })
        .then(function(res) { return res.json(); })
        .then(function(data) {
            if (data.output_file) {
                currentOutputFile = data.output_file;
                document.getElementById("downloadBtn").href =
                    "/preview?file=" + encodeURIComponent(data.output_file);
                loadPDF("/preview?file=" + encodeURIComponent(data.output_file));
                if (data.masked_count > 0) {
                    status.innerText = "Masked: " + selectedText;
                } else {
                    status.innerText = "No matching text found in PDF: " + selectedText;
                }
            } else {
                status.innerText = "❌ Masking failed";
            }
        })
        .catch(function(err) {
            console.error(err);
            status.innerText = "❌ Error occurred";
        });
}

function uploadPDF() {
    const fileInput = document.getElementById("pdfFile");
    const status = document.getElementById("status");

    if (fileInput.files.length === 0) {
        status.innerText = "Please select a file";
        return;
    }

    const formData = new FormData();
    formData.append("pdf", fileInput.files[0]);

    document.querySelectorAll("input[type=checkbox]:checked").forEach(function(cb) {
        formData.append("fields", cb.value);
    });

    status.innerText = "⏳ Processing...";

    fetch("/mask", { method: "POST", body: formData })
        .then(function(res) { return res.json(); })
        .then(function(data) {
            if (!data.output_file) {
                status.innerText = "❌ Failed";
                return;
            }

            currentOutputFile = data.output_file;
            var previewUrl = "/preview?file=" + encodeURIComponent(data.output_file);

            document.getElementById("previewSection").style.display = "block";
            document.getElementById("downloadBtn").href = previewUrl;
            loadPDF(previewUrl);

            status.innerText = "✅ Done! Drag to highlight text, then click Mask Selected.";
        })
        .catch(function(err) {
            console.error(err);
            status.innerText = "❌ Error occurred";
        });
}

function maskExtra() {
    const text = document.getElementById("extraText").value.replace(/\s+/g, " ").trim();
    if (!text) {
        alert("Enter text to mask");
        return;
    }

    const formData = new FormData();
    formData.append("extra", text);

    const status = document.getElementById("status");
    status.innerText = "Masking: " + text + " ...";

    fetch("/mask_extra", { method: "POST", body: formData })
        .then(function(res) { return res.json(); })
        .then(function(data) {
            if (data.output_file) {
                currentOutputFile = data.output_file;
                document.getElementById("downloadBtn").href =
                    "/preview?file=" + encodeURIComponent(data.output_file);
                loadPDF("/preview?file=" + encodeURIComponent(data.output_file));
                document.getElementById("extraText").value = "";
                if (data.masked_count > 0) {
                    status.innerText = "Masked: " + text;
                } else {
                    status.innerText = "No matching text found in PDF: " + text;
                }
            }
        })
        .catch(function(err) { console.error(err); });
}
