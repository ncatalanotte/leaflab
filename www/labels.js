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

  function draw(node) {
    JsBarcode(node, node.dataset.barcode, {
      format: "CODE128", displayValue: false, width: 2, height: 48, margin: 20
    });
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
      .print-label { overflow-wrap: anywhere; }
      .label-scientific { display: block; font-size: 12pt; font-weight: bold; }
      .label-common { display: block; font-weight: normal; font-style: italic; }
      .label-line { display: block; margin-top: 1mm; }
      svg { display: block; width: 100%; max-width: 70mm; height: auto; }
      .label-code { display: block; font: 9pt monospace; }
      ${isSheet ? `
        .label-sheet { width: 4in; height: 6in; box-sizing: border-box; }
        .label-slot {
          width: 4in; height: 1.5in; box-sizing: border-box;
          display: grid; grid-template-columns: minmax(0, 1fr) 1.58in;
          gap: .10in; align-items: center; padding: .08in .12in;
          border-bottom: .35pt dashed #000; break-inside: avoid;
        }
        .label-slot:nth-child(4) { border-bottom: 0; }
        .label-slot .label-scientific { font-size: 10pt; }
        .label-slot .label-common, .label-slot .label-line { font-size: 7pt; }
        .label-slot .label-line { margin-top: .4mm; }
        .label-slot .label-code { font-size: 7pt; text-align: center; }
        .label-slot .label-text { line-height: 1.12; }
        .label-slot .label-barcode { min-width: 0; }
        @media screen { .label-sheet { outline: 1px solid #bbb; } }
      ` : `.print-label { max-width: ${width}mm; }`}
    `;
    doc.head.append(style);
    if (isSheet) {
      const sheet = doc.createElement("section");
      sheet.className = "label-sheet";
      for (let i = 0; i < sheetCapacity; i++) {
        const slot = doc.createElement("article");
        slot.className = "label-slot";
        const source = labels[i];
        if (source) {
          const text = doc.createElement("div");
          text.className = "label-text";
          const barcode = doc.createElement("div");
          barcode.className = "label-barcode";
          for (const node of source.children) {
            const target = node.matches("[data-barcode], .label-code") ? barcode : text;
            target.append(doc.importNode(node, true));
          }
          slot.append(text, barcode);
        }
        sheet.append(slot);
      }
      doc.body.append(sheet);
    } else {
      doc.body.append(doc.importNode(labels[0], true));
    }
    printWindow.focus();
    printWindow.print();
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
      const reader = new ZXingBrowser.BrowserMultiFormatOneDReader();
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
        feedback.textContent = "Hold the barcode horizontally in the camera view.";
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
      draw(label.querySelector("[data-barcode]"));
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
    document.querySelectorAll("[data-barcode]:not([data-rendered])").forEach(node => {
      node.dataset.rendered = "true";
      draw(node);
    });
  };
  new MutationObserver(render).observe(document.body, {childList: true, subtree: true});
})();
