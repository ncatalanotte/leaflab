(() => {
  let scanner;
  let attempt = 0;
  const sheetLabels = [];
  const sheetCapacity = 4;
  function stop() {
    attempt++;
    scanner?.stop();
    scanner = undefined;
    const video = document.getElementById("label-video");
    video?.srcObject?.getTracks().forEach(track => track.stop());
    if (video) video.hidden = true;
  }

  function setPanel(open) {
    const panel = document.getElementById("label-scanner");
    if (!panel || panel.hidden === !open) return;
    if (!open) stop();
    panel.hidden = !open;
    document.getElementById("collection_scan")?.setAttribute("aria-expanded", String(open));
    if (open) panel.querySelector("[data-label-camera]").focus();
  }

  const svgNamespace = "http://www.w3.org/2000/svg";

  function draw(node) {
    if (node.dataset.rendered) return;
    const qr = new ZXingBrowser.BrowserQRCodeSvgWriter().write(node.dataset.qrCode, 116, 116);
    node.setAttribute("viewBox", "0 0 116 116");
    node.setAttribute("width", "116");
    node.setAttribute("height", "116");
    node.setAttribute("shape-rendering", "crispEdges");
    const paper = document.createElementNS(svgNamespace, "rect");
    paper.setAttribute("width", "116");
    paper.setAttribute("height", "116");
    paper.setAttribute("fill", "#fff");
    node.replaceChildren(paper, ...qr.children);
    node.dataset.rendered = "true";
  }

  function printSheet(doc, labels) {
    const element = (tag, attrs, value) => {
      const node = doc.createElementNS(svgNamespace, tag);
      Object.entries(attrs).forEach(([key, attr]) => node.setAttribute(key, attr));
      if (value) node.textContent = value;
      return node;
    };
    const sheet = element("svg", {viewBox: "0 0 288 432", class: "label-sheet", role: "img",
      "aria-label": "Four stacked label slots"});
    const measure = document.createElement("canvas").getContext("2d");
    const wrap = (text, size, weight) => {
      measure.font = `${weight} ${size}px Arial`;
      const rows = [""];
      for (const word of text.split(/\s+/)) {
        const last = rows.length - 1;
        const combined = [rows[last], word].filter(Boolean).join(" ");
        if (measure.measureText(combined).width <= 201) {
          rows[last] = combined;
        } else if (measure.measureText(word).width <= 201) {
          rows.push(word);
        } else {
          for (const glyph of word) {
            const row = rows.length - 1;
            if (measure.measureText(rows[row] + glyph).width > 201) rows.push(glyph);
            else rows[row] += glyph;
          }
        }
      }
      return rows.filter(Boolean);
    };
    for (let i = 0; i < sheetCapacity; i++) {
      const group = element("g", {class: "label-slot", transform: `translate(0 ${i * 108})`});
      sheet.append(group);
      if (i < sheetCapacity - 1) {
        group.append(element("path", {d: "M8 107.5H280", stroke: "#111", "stroke-width": ".35", "stroke-dasharray": "2 3"}));
      }
      const label = labels[i];
      if (!label) continue;
      let y = 15;
      for (const node of label.querySelectorAll(".label-scientific, .label-common, .label-line")) {
        const major = node.matches(".label-scientific");
        const weight = major ? "bold" : "normal";
        const size = major ? 10 : 7;
        for (const row of wrap(node.textContent, size, weight)) {
          if (y > 98) break;
          group.append(element("text", {x: 9, y, "font-size": size, "font-weight": weight,
            "font-family": "Arial, sans-serif", "font-style": node.matches(".label-common") ? "italic" : "normal"}, row));
          y += size + 2;
        }
      }
      const qr = doc.importNode(label.querySelector("[data-qr-code]"), true);
      qr.setAttribute("x", "216");
      qr.setAttribute("y", "12");
      qr.setAttribute("width", "62");
      qr.setAttribute("height", "62");
      group.append(qr, element("text", {x: 247, y: 83, "font-size": 5.8,
        "font-family": "monospace", "text-anchor": "middle"}, label.querySelector(".label-code").textContent));
    }
    doc.body.append(sheet);
  }

  function printLabels(labels, width) {
    const isSheet = width === undefined;
    const printWindow = window.open("", "_blank", "width=550,height=650");
    if (!printWindow) {
      window.alert("Allow pop-ups to open the label print preview.");
      return;
    }
    const doc = printWindow.document;
    doc.title = isSheet ? "LeafLab 4 × 6 label sheet" : "LeafLab label";
    const style = doc.createElement("style");
    style.textContent = `
      @page { ${isSheet ? "size: 4in 6in; margin: 0;" : "margin: 2mm;"} }
      body { color: #000; background: #fff; font: 10pt/1.2 Arial, sans-serif; margin: 0; }
      .label-sheet { display: block; width: 4in; height: 6in; }
      .print-label { max-width: ${width ?? 102}mm; overflow-wrap: anywhere; display: grid;
        grid-template-columns: minmax(0, 1fr) 34%; column-gap: 1mm; align-items: start; }
      .print-label > :not(svg, .label-code) { grid-column: 1; }
      .label-scientific { font-size: 12pt; font-weight: bold; }
      .label-common { font-weight: normal; font-style: italic; }
      .label-line { margin-top: 1mm; }
      .print-label svg { grid-column: 2; grid-row: 1 / span 3; width: 100%; height: auto; }
      .label-code { grid-column: 2; text-align: center; font: 6pt monospace; }
      @media screen { .label-sheet { outline: 1px solid #bbb; } }
      @media print { .print-again { display: none; } }
    `;
    doc.head.append(style);
    if (isSheet) printSheet(doc, labels);
    else doc.body.append(doc.importNode(labels[0], true));
    const retry = doc.createElement("button");
    retry.textContent = "Open print dialog";
    retry.className = "print-again";
    retry.addEventListener("click", () => printWindow.print());
    doc.body.append(retry);
    // Safari can snapshot a newly opened document before its first layout.
    printWindow.focus();
    window.requestAnimationFrame(() => window.requestAnimationFrame(() => {
      if (!printWindow.closed) printWindow.print();
    }));
  }

  function updateSheetControls() {
    const count = sheetLabels.length;
    const message = `${count} of ${sheetCapacity} labels`;
    document.querySelectorAll("[data-label-sheet-status]").forEach(status => {
      if (status.textContent !== message) status.textContent = message;
    });
    document.querySelectorAll("[data-add-label-sheet]").forEach(button => {
      button.disabled = count >= sheetCapacity;
    });
    document.querySelectorAll("[data-print-label-sheet], [data-clear-label-sheet]").forEach(button => {
      button.disabled = count === 0;
    });
    document.querySelectorAll("[data-label-slot]").forEach(slot => {
      const label = sheetLabels[Number(slot.dataset.labelSlot)];
      const scientific = label?.querySelector(".label-scientific")?.textContent;
      const line = label?.querySelector(".label-line")?.textContent;
      const name = scientific && line && line !== scientific ? `${scientific} · ${line}` : scientific;
      const title = slot.querySelector("[data-queue-name]");
      const code = slot.querySelector("[data-queue-code]");
      const remove = slot.querySelector("[data-remove-label]");
      const text = name ?? "Empty slot";
      const value = label?.querySelector(".label-code")?.textContent ?? "";
      if (title.textContent !== text) title.textContent = text;
      if (code.textContent !== value) code.textContent = value;
      code.hidden = remove.hidden = !label;
    });
  }

  async function startCamera() {
    stop();
    const currentAttempt = attempt;
    const video = document.getElementById("label-video");
    const feedback = document.getElementById("label-camera-feedback");
    feedback.textContent = "Waiting for camera permission…";
    video.hidden = false;
    try {
      const reader = new ZXingBrowser.BrowserMultiFormatReader();
      const controls = await reader.decodeFromVideoDevice(undefined, video, (result, error, control) => {
        if (!result || currentAttempt !== attempt) return;
        const code = result.getText();
        if (!/^(PLT|POT|PRO)-[0-9A-F]{12}$/i.test(code)) return;
        control.stop();
        stop();
        feedback.textContent = "Label scanned.";
        Shiny.setInputValue("camera_label", code, { priority: "event" });
      });
      if (currentAttempt !== attempt) controls.stop();
      else {
        scanner = controls;
        feedback.textContent = "Center the QR code in the camera view.";
      }
    } catch {
      if (currentAttempt === attempt) {
        stop();
        feedback.textContent = "Camera unavailable. Enter the printed ID below.";
      }
    }
  }

  document.addEventListener("click", async event => {
    if (event.target.closest("#logout")) {
      sheetLabels.length = 0;
      updateSheetControls();
    }
    const toggle = event.target.closest("#collection_scan");
    if (toggle) {
      const open = toggle.getAttribute("aria-expanded") === "false";
      if (open) {
        const add = document.getElementById("collection_add");
        if (add) add.open = false;
      }
      setPanel(open);
      if (open) await startCamera();
      return;
    }
    if (event.target.closest("[data-journal-route], [data-collection-form], [data-log-leaf], #logout, #collection_add > summary")) {
      setPanel(false);
    }

    const button = event.target.closest("[data-print-label], [data-add-label-sheet], [data-print-label-sheet], [data-clear-label-sheet], [data-remove-label], [data-label-camera], [data-label-stop]");
    if (!button) return;
    if ("printLabelSheet" in button.dataset) {
      if (sheetLabels.length) printLabels(sheetLabels);
    } else if ("clearLabelSheet" in button.dataset) {
      sheetLabels.length = 0;
      updateSheetControls();
    } else if ("removeLabel" in button.dataset) {
      sheetLabels.splice(Number(button.dataset.removeLabel), 1);
      updateSheetControls();
      document.querySelector("[data-print-label-sheet]")?.focus();
    } else if ("printLabel" in button.dataset || "addLabelSheet" in button.dataset) {
      const preview = button.closest(".label-preview");
      const label = preview.querySelector(".print-label");
      draw(label.querySelector("[data-qr-code]"));
      if ("addLabelSheet" in button.dataset) {
        if (sheetLabels.length < sheetCapacity) sheetLabels.push(label.cloneNode(true));
        updateSheetControls();
      } else {
        const width = Number(preview.querySelector("[data-label-width]").value);
        printLabels([label], [38, 50, 62, 76].includes(width) ? width : 62);
      }
    } else if ("labelStop" in button.dataset) {
      stop();
    } else {
      await startCamera();
    }
  });

  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && event.target.closest("#label-scanner, #collection_scan")) {
      setPanel(false);
      document.getElementById("collection_scan")?.focus();
    }
  });
  Shiny.addCustomMessageHandler("leaflab.closeScanner", _message => setPanel(false));
  document.addEventListener("hide.bs.tab", () => setPanel(false));
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  window.addEventListener("pagehide", stop);
  const render = () => {
    if (!document.getElementById("print-label-queue")) sheetLabels.length = 0;
    updateSheetControls();
    if (scanner && !document.getElementById("label-video")) stop();
    document.querySelectorAll("[data-qr-code]:not([data-rendered])").forEach(node => {
      draw(node);
    });
  };
  new MutationObserver(render).observe(document.body, {childList: true, subtree: true});
})();
