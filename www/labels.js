(() => {
  let scanner;
  let attempt = 0;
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

  function print(label, width) {
    draw(label.querySelector("[data-barcode]"));
    const printWindow = window.open("", "_blank", "width=550,height=450");
    if (!printWindow) {
      window.alert("Allow pop-ups to open the label print preview.");
      return;
    }
    const doc = printWindow.document;
    doc.title = "LeafLab label";
    const style = doc.createElement("style");
    style.textContent = `@page { margin: 2mm; }
      body { color: #000; background: #fff; font: 10pt/1.2 Arial, sans-serif; margin: 0; }
      .print-label { max-width: ${width}mm; overflow-wrap: anywhere; }
      .label-scientific { display: block; font-size: 12pt; font-weight: bold; }
      .label-common { display: block; font-weight: normal; font-style: italic; }
      .label-line { display: block; margin-top: 1mm; }
      svg { display: block; width: 100%; max-width: 70mm; height: auto; }
      .label-code { display: block; font: 9pt monospace; }`;
    doc.head.append(style);
    doc.body.append(doc.importNode(label, true));
    printWindow.focus();
    printWindow.print();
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

    const button = event.target.closest("[data-print-label], [data-label-camera], [data-label-stop]");
    if (!button) return;
    if ("printLabel" in button.dataset) {
      const preview = button.closest(".label-preview");
      const width = Number(preview.querySelector("[data-label-width]").value);
      print(preview.querySelector(".print-label"), [38, 50, 62, 76].includes(width) ? width : 62);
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
    if (scanner && !document.getElementById("label-video")) stop();
    document.querySelectorAll("[data-barcode]:not([data-rendered])").forEach(node => {
      node.dataset.rendered = "true";
      draw(node);
    });
  };
  new MutationObserver(render).observe(document.body, {childList: true, subtree: true});
})();
