const constrainedDevice = matchMedia("(pointer: coarse)").matches ||
  navigator.maxTouchPoints > 0 || (navigator.deviceMemory ?? Infinity) <= 4;
let variegationColor = "";
Shiny.addCustomMessageHandler("leaflab.variegationColor", color => {
  variegationColor = color;
});

async function traceBitmap(file) {
  const header = new DataView(await file.slice(0, 256 * 1024).arrayBuffer());
  let shortEdge;
  if (header.byteLength >= 24 && header.getUint32(0) === 0x89504e47) {
    shortEdge = Math.min(header.getUint32(16), header.getUint32(20));
  } else if (header.byteLength >= 2 && header.getUint16(0) === 0xffd8) {
    for (let i = 2; i + 8 < header.byteLength;) {
      if (header.getUint8(i++) !== 0xff) break;
      while (i < header.byteLength && header.getUint8(i) === 0xff) i++;
      if (i + 7 >= header.byteLength) break;
      const marker = header.getUint8(i++);
      if (marker === 0xda || marker === 0xd9) break;
      const length = header.getUint16(i);
      if (length < 2) break;
      if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker) && length >= 7) {
        shortEdge = Math.min(header.getUint16(i + 3), header.getUint16(i + 5));
        break;
      }
      i += length;
    }
  }
  const limit = constrainedDevice ? 480 : 640;
  return createImageBitmap(file, {resizeWidth: Math.max(1, Math.min(shortEdge || limit, limit))});
}

// Background connected to the image boundary is exterior, including open edge splits.
function fenestrationSuggestion(mask, width, height, attachment, tip) {
  const visited = new Uint8Array(mask.length);
  const queue = new Int32Array(mask.length);
  const counts = {left: 0, right: 0, uncertain: 0};
  const [ax, ay] = attachment;
  const dx = tip[0] - ax, dy = tip[1] - ay;
  const axisLength = Math.hypot(dx, dy);
  if (axisLength < 1) return null;
  const minimumArea = Math.max(6, Math.round(6 * (Math.max(width, height) / 256) ** 2));
  for (let index = 0; index < mask.length; index++) {
    if (mask[index] || visited[index]) continue;
    let end = 1, exterior = false, offset = 0;
    queue[0] = index;
    visited[index] = 1;
    for (let start = 0; start < end; start++) {
      const pixel = queue[start];
      const x = pixel % width, y = Math.floor(pixel / width);
      exterior ||= x === 0 || x === width - 1 || y === 0 || y === height - 1;
      offset += dy * (x + .5 - ax) - dx * (y + .5 - ay);
      // Match the four-connected blade mask with eight-connected background.
      for (let j = Math.max(0, y - 1); j <= Math.min(height - 1, y + 1); j++) {
        for (let i = Math.max(0, x - 1); i <= Math.min(width - 1, x + 1); i++) {
          const neighbor = j * width + i;
          if (!mask[neighbor] && !visited[neighbor]) {
            visited[neighbor] = 1;
            queue[end++] = neighbor;
          }
        }
      }
    }
    if (!exterior && end >= minimumArea) {
      const distance = offset / (end * axisLength);
      counts[Math.abs(distance) < 2 ? "uncertain" : distance < 0 ? "left" : "right"]++;
    }
  }
  return counts;
}

function initialize(editor) {
  const prefix = editor.dataset.leafOutline;
  const canvas = editor.querySelector("canvas");
  const context = canvas.getContext("2d");
  const saved = editor.dataset.savedTrace ? JSON.parse(editor.dataset.savedTrace) : null;
  const view = editor.querySelector("[data-trace-view]");
  const viewport = view.querySelector(".trace-viewport");
  const zoomControl = view.querySelector("[data-trace-zoom]");
  const zoomLabel = view.querySelector("[data-trace-zoom-label]");
  const panButton = view.querySelector("[data-trace-pan]");
  const previewButton = view.querySelector("[data-trace-preview]");
  let outlineOnly = false, panning = false, panStart;

  function setPan(enabled) {
    panning = enabled;
    viewport.classList.toggle("trace-panning", enabled);
    panButton.setAttribute("aria-pressed", String(enabled));
  }

  function setPreview(enabled) {
    outlineOnly = enabled;
    if (!previewButton) return;
    previewButton.setAttribute("aria-pressed", String(enabled));
    previewButton.textContent = enabled ? "Show photo" : "Only show outline";
  }

  zoomControl.addEventListener("input", () => {
    const {clientWidth, clientHeight, scrollLeft, scrollTop} = viewport;
    const before = canvas.getBoundingClientRect();
    const x = (scrollLeft + clientWidth / 2) / before.width;
    const y = (scrollTop + clientHeight / 2) / before.height;
    viewport.style.setProperty("--trace-zoom", Number(zoomControl.value) / 100);
    zoomLabel.value = `${zoomControl.value}%`;
    const after = canvas.getBoundingClientRect();
    viewport.scrollLeft = x * after.width - clientWidth / 2;
    viewport.scrollTop = y * after.height - clientHeight / 2;
  });
  panButton.addEventListener("click", () => setPan(!panning));
  previewButton?.addEventListener("click", () => {
    setPreview(!outlineOnly);
    render();
  });
  // Keep the photo picker outside Shiny's automatic file-upload binding.
  const file = document.createElement("input");
  file.type = "file";
  file.accept = "image/jpeg,image/png,image/webp";
  file.hidden = true;
  editor.querySelector("[data-outline-file-host]")?.attachShadow({mode: "open"}).append(file);
  editor.querySelector("[data-choose-outline-photo]")?.addEventListener("click", () => file.click());
  const mode = editor.querySelector(`#${prefix}-outline-tool`);
  const status = editor.querySelector("[role=status]");
  const confirm = editor.querySelector("[data-confirm-outline]");
  const reset = editor.querySelector("[data-reset-outline]");
  const brush = editor.querySelector("input[type=range]");
  const shade = document.createElement("canvas");
  const paintTools = editor.querySelector("[data-variegation-tools]");
  const paintMode = paintTools.querySelector("[data-paint-mode]");
  const paintOptions = Array.from(paintMode.options, option => ({
    style: option.value,
    value: Number(option.dataset.paintValue),
    density: Number(option.value.split("_")[1]) / 5,
  }));
  const densityByValue = Object.fromEntries(paintOptions.map(option => [option.value, option.density]));
  const colorChoice = paintTools.querySelector("[data-paint-color]");
  colorChoice.addEventListener("change", () => {
    if (!saved) clearConfirmation();
    render();
  });
  const edit = editor.querySelector("[data-edit-outline]");
  const modeLabel = editor.querySelector(`label[for="${prefix}-outline-tool"]`);
  const suggestion = editor.querySelector("[data-fenestration-suggestion]");
  const hint = editor.querySelector("[data-fenestration-hint]");
  let suggestedCounts;
  let painted, previousPoint;

  function hideSuggestion() {
    suggestion.hidden = true;
    suggestedCounts = null;
  }

  editor.querySelector("[data-use-fenestrations]")?.addEventListener("click", () => {
    if (!suggestedCounts) return;
    const fields = document.getElementById(`${prefix}_fenestration_fields`);
    fields.open = true;
    for (const side of ["left", "right"]) {
      const field = fields.querySelector(`#${prefix}_fenestrations_${side}`);
      field.value = suggestedCounts[side];
      field.dispatchEvent(new Event("change", {bubbles: true}));
    }
    fields.querySelector("input").focus();
  });
  let image, mask, attachment, tip, prompts, generation = 0, drawing = false, busy = false;
  let worker, cancelRequest, requestId = 0, lightweight = constrainedDevice;
  let tracedImageId;

  function stopWorker() {
    cancelRequest?.();
    worker?.terminate();
    worker = null;
  }

  function requestMask() {
    worker ??= new Worker(new URL("./leaf-segmentation.js", import.meta.url), {type: "module"});
    const id = ++requestId;
    const {width, height} = image;
    const pixels = image.getContext("2d").getImageData(0, 0, width, height).data;
    return new Promise((resolve, reject) => {
      const settle = (result, error) => {
        clearTimeout(timeout);
        worker?.removeEventListener("message", onMessage);
        worker?.removeEventListener("error", onError);
        cancelRequest = null;
        if (error) reject(error);
        else resolve(result);
      };
      const onMessage = ({data}) => {
        if (data.id === id) settle(data.mask, data.failed && new Error("Trace failed"));
      };
      const onError = () => settle(null, new Error("Trace worker unavailable"));
      const timeout = setTimeout(onError, lightweight ? 5000 : 25000);
      cancelRequest = onError;
      worker.addEventListener("message", onMessage);
      worker.addEventListener("error", onError);
      worker.postMessage({id, imageId: tracedImageId, pixels, width, height, prompts, lightweight}, [pixels.buffer]);
    });
  }

  function clearConfirmation() {
    Shiny.setInputValue(`${prefix}_confirmed_leaf_trace`, null, {priority: "event"});
  }

  function render() {
    confirm.disabled = busy || !mask || (!saved && (!attachment || !tip));
    const painting = painted != null;
    if (mode) mode.hidden = modeLabel.hidden = painting;
    paintTools.hidden = !painting;
    paintMode.disabled = !colorChoice.value;
    if (edit) edit.hidden = !painting;
    confirm.textContent = saved ? "Save variegation" : painting ? "Confirm variegation" : "Confirm outline";
    if (previewButton) previewButton.disabled = !mask;
    if (!image) return;
    const {width, height} = canvas;
    context.clearRect(0, 0, width, height);
    if (!outlineOnly) context.drawImage(image, 0, 0, width, height);
    if (mask) {
      const overlay = new ImageData(width, height);
      const color = colorChoice.value.match(/[a-f0-9]{2}/gi)?.map(hex => parseInt(hex, 16)) ?? [244, 239, 215];
      const paintColor = [...color, 242];
      const edgeColor = [244, 61, 74, 255];
      const fillColor = [244, 61, 74, painting ? 35 : 78];
      mask.forEach((value, i) => {
        if (!value) return;
        const x = i % width, y = Math.floor(i / width);
        const paintValue = painted?.[i];
        const classicFleck = (x + 3 * Math.floor(y / 7)) % 9 < 3 && y % 7 < 3;
        const cell = Math.floor(x / 2) % 4 + 4 * (Math.floor(y / 2) % 5);
        const speckle = paintValue === 2 ? classicFleck : (cell * 7 + 3) % 20 < densityByValue[paintValue];
        const edge = x === 0 || x === width - 1 || !mask[i - 1] || !mask[i + 1]
          || !mask[i - width] || !mask[i + width];
        if (!saved && edge) overlay.data.set(edgeColor, i * 4);
        else if (colorChoice.value && (paintValue === 1 || speckle)) overlay.data.set(paintColor, i * 4);
        else if (!saved && !outlineOnly) overlay.data.set(fillColor, i * 4);
      });
      shade.getContext("2d").putImageData(overlay, 0, 0);
      context.drawImage(shade, 0, 0);
    }
    const mark = ([x, y], color) => {
      context.beginPath();
      context.arc(x, y, 5, 0, 2 * Math.PI);
      context.fillStyle = color;
      context.fill();
      context.strokeStyle = "#183e33";
      context.stroke();
    };
    if (painting || outlineOnly) return;
    for (const [x, y, label] of prompts) mark([x, y], label ? "#ff5365" : "#fffefa");
    if (attachment) mark(attachment, "#ffe6a8");
    if (tip) mark(tip, "#fa253f");
  }

  function showCanvas() {
    viewport.style.setProperty("--trace-native-width", `${canvas.width}px`);
    view.hidden = false;
  }

  function loadSavedTrace() {
    const top = -saved.lobe_height;
    const span = 1 + (saved.tip_overhang ?? 0) - top;
    const aspect = saved.width_ratio / span;
    canvas.width = shade.width = Math.max(1, Math.round(256 * Math.min(1, aspect)));
    canvas.height = shade.height = Math.max(1, Math.round(256 * Math.min(1, 1 / aspect)));
    image = document.createElement("canvas");
    image.width = canvas.width;
    image.height = canvas.height;
    const raster = image.getContext("2d", {willReadFrequently: true});
    const rasterize = path => {
      raster.resetTransform();
      raster.clearRect(0, 0, canvas.width, canvas.height);
      const scaleY = canvas.height / span;
      raster.setTransform(canvas.width, 0, 0, scaleY, 0, -top * scaleY);
      raster.fillStyle = "#427254";
      raster.fill(new Path2D(path), "evenodd");
      return raster.getImageData(0, 0, canvas.width, canvas.height).data;
    };
    const blade = rasterize(saved.path);
    const layer = saved.variegation ?? {};
    mask = Uint8Array.from({length: canvas.width * canvas.height}, (_, i) => Number(blade[i * 4 + 3] > 90));
    painted = new Uint8Array(mask.length);
    for (const {style, value} of paintOptions) {
      if (!value || !layer[style]) continue;
      const pixels = rasterize(layer[style]);
      mask.forEach((inside, i) => {
        if (inside && pixels[i * 4 + 3] > 90) painted[i] = value;
      });
    }
    rasterize(saved.path);
    colorChoice.value = layer.color || "";
    showCanvas();
    render();
  }

  function clear() {
    generation++;
    stopWorker();
    lightweight = constrainedDevice;
    hideSuggestion();
    image = mask = attachment = tip = null;
    painted = previousPoint = null;
    paintMode.value = "solid";
    prompts = [];
    busy = drawing = false;
    view.hidden = true;
    setPreview(false);
    setPan(false);
    zoomControl.value = "100";
    zoomLabel.value = "100%";
    viewport.style.setProperty("--trace-zoom", 1);
    viewport.scrollLeft = viewport.scrollTop = 0;
    mode.value = "keep";
    colorChoice.value = "";
    file.value = "";
    clearConfirmation();
    status.textContent = "Choose a photo showing the full leaf.";
    render();
  }

  file.addEventListener("change", async () => {
    const chosen = file.files[0];
    clear();
    if (!chosen) return;
    const token = generation;
    let bitmap;
    try {
      if (chosen.size > 25 * 1024 * 1024) throw new Error("large image");
      bitmap = await traceBitmap(chosen);
      if (token !== generation) return;
      const ratio = Math.min(1, (constrainedDevice ? 480 : 640) / Math.max(bitmap.width, bitmap.height));
      canvas.width = shade.width = Math.max(1, Math.round(bitmap.width * ratio));
      canvas.height = shade.height = Math.max(1, Math.round(bitmap.height * ratio));
      image = document.createElement("canvas");
      image.width = canvas.width;
      image.height = canvas.height;
      image.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      showCanvas();
      tracedImageId = token;
      status.textContent = "Tap the blade to start tracing.";
      render();
    } catch {
      if (token === generation) status.textContent = "Choose a JPEG, PNG, or WebP photo under 25 MB.";
    } finally {
      bitmap?.close();
    }
  });

  async function segment() {
    const token = generation;
    busy = true;
    status.textContent = lightweight ? "Tracing on this device…" : "Tracing… The first run downloads the model.";
    render();
    try {
      let result;
      try {
        result = await requestMask();
      } catch (error) {
        if (token !== generation || lightweight) throw error;
        stopWorker();
        lightweight = true;
        status.textContent = "Trying a lighter trace…";
        result = await requestMask();
      }
      if (token !== generation) return;
      mask = result;
      status.textContent = "Review the red outline. Add leaf or background points, or use the brush to correct it.";
    } catch {
      if (token === generation) {
        stopWorker();
        prompts.pop();
        status.textContent = "Automatic tracing could not run. Try again or use Paint leaf to draw the mask.";
      }
    } finally {
      if (token === generation) { busy = false; render(); }
    }
  }

  function position(event) {
    const rect = canvas.getBoundingClientRect();
    return [
      Math.min(canvas.width - 1, Math.max(0, Math.round((event.clientX - rect.left) * canvas.width / rect.width))),
      Math.min(canvas.height - 1, Math.max(0, Math.round((event.clientY - rect.top) * canvas.height / rect.height))),
    ];
  }

  function paint([x, y]) {
    mask ??= new Uint8Array(canvas.width * canvas.height);
    const radius = Number(brush.value);
    const start = previousPoint ?? [x, y];
    const distance = Math.hypot(x - start[0], y - start[1]);
    const steps = Math.max(1, Math.ceil(distance / Math.max(1, radius / 2)));
    const layer = painted ?? mask;
    const value = painted
      ? Number(paintMode.selectedOptions[0].dataset.paintValue)
      : Number(mode.value === "paint");
    for (let step = 1; step <= steps; step++) {
      const cx = Math.round(start[0] + (x - start[0]) * step / steps);
      const cy = Math.round(start[1] + (y - start[1]) * step / steps);
      for (let j = Math.max(0, cy - radius); j <= Math.min(canvas.height - 1, cy + radius); j++) {
        for (let i = Math.max(0, cx - radius); i <= Math.min(canvas.width - 1, cx + radius); i++) {
          const index = j * canvas.width + i;
          if ((!painted || mask[index]) && (i - cx) ** 2 + (j - cy) ** 2 <= radius ** 2) {
            layer[index] = value;
          }
        }
      }
    }
    previousPoint = [x, y];
    render();
  }

  canvas.addEventListener("pointerdown", event => {
    if (!image || busy || drawing) return;
    if (panning) {
      if (event.pointerType === "mouse") {
        panStart = {x: event.clientX, y: event.clientY, left: viewport.scrollLeft,
                    top: viewport.scrollTop, id: event.pointerId};
        canvas.setPointerCapture(event.pointerId);
      }
      return;
    }
    if (painted && !colorChoice.value) {
      status.textContent = "Choose a variegation color before painting.";
      return;
    }
    if (!saved) clearConfirmation();
    if (!painted) hideSuggestion();
    const point = position(event);
    if (painted || mode.value === "paint" || mode.value === "erase") {
      drawing = true;
      canvas.setPointerCapture(event.pointerId);
      paint(point);
    } else if (mode.value === "attachment" || mode.value === "tip") {
      if (mode.value === "attachment") attachment = point;
      else tip = point;
      render();
    } else if (prompts.length < 24) {
      prompts.push([...point, Number(mode.value === "keep")]);
      void segment();
    }
  });
  canvas.addEventListener("pointermove", event => {
    if (panStart?.id === event.pointerId) {
      viewport.scrollLeft = panStart.left + panStart.x - event.clientX;
      viewport.scrollTop = panStart.top + panStart.y - event.clientY;
    } else if (drawing && canvas.hasPointerCapture(event.pointerId)) {
      paint(position(event));
    }
  });
  canvas.addEventListener("lostpointercapture", () => {
    drawing = false;
    panStart = previousPoint = null;
  });
  edit?.addEventListener("click", () => {
    painted = null;
    setPreview(false);
    hideSuggestion();
    clearConfirmation();
    status.textContent = "Review the outline and confirm it again to repaint variegation.";
    render();
  });
  reset?.addEventListener("click", clear);
  confirm.addEventListener("click", () => {
    if (!mask || busy) return;
    if (saved) {
      Shiny.setInputValue(`${prefix}_confirmed_leaf_trace`, {
        leaf: editor.dataset.leafId,
        width: canvas.width,
        height: canvas.height,
        color: colorChoice.value,
        variegation: btoa(String.fromCharCode(...painted)),
      }, {priority: "event"});
      return;
    }
    if (!attachment || !tip) return;
    if (!painted) {
      suggestedCounts = fenestrationSuggestion(mask, canvas.width, canvas.height, attachment, tip);
      if (suggestedCounts) {
        const {left, right, uncertain} = suggestedCounts;
        hint.textContent = `Trace suggests ${left} left and ${right} right inner fenestrations. Review against your photo before saving.`;
        if (uncertain) hint.textContent += ` Check ${uncertain} near the midrib and assign by hand.`;
        suggestion.hidden = false;
      }
    }
    if (!painted) {
      stopWorker();
      colorChoice.value = variegationColor;
      painted = new Uint8Array(mask.length);
      status.textContent = "Choose a color, then paint with Solid or Speckled. You can confirm without painting.";
      render();
      colorChoice.focus();
      return;
    }
    const ratio = Math.min(1, 256 / Math.max(canvas.width, canvas.height));
    const width = Math.max(1, Math.round(canvas.width * ratio));
    const height = Math.max(1, Math.round(canvas.height * ratio));
    const sampled = new Uint8Array(width * height);
    const sampledPaint = painted ? new Uint8Array(width * height) : null;
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        const source =
          Math.floor((y + .5) * canvas.height / height) * canvas.width +
          Math.floor((x + .5) * canvas.width / width);
        sampled[y * width + x] = mask[source];
        if (sampledPaint) sampledPaint[y * width + x] = painted[source];
      }
    }
    const scale = ([x, y]) => [x * width / canvas.width, y * height / canvas.height];
    Shiny.setInputValue(`${prefix}_confirmed_leaf_trace`, {
      width, height, color: colorChoice.value, mask: btoa(String.fromCharCode(...sampled)),
      attachment: scale(attachment), tip: scale(tip),
      ...(sampledPaint && {variegation: btoa(String.fromCharCode(...sampledPaint))}),
    }, {priority: "event"});
    status.textContent = painted
      ? "Variegation confirmed. Save the leaf to keep it."
      : "Outline confirmed. Save the leaf to keep it.";
  });
  if (saved) {
    const disclosure = editor.closest("details");
    const load = () => {
      if (disclosure.open && !image) loadSavedTrace();
    };
    disclosure.addEventListener("toggle", load);
    load();
  } else {
    clear();
    editor.addEventListener("leaflab-reset-outline", clear);
  }
}

function bindEditors() {
  document.querySelectorAll("[data-leaf-outline]:not([data-bound])").forEach(editor => {
    editor.dataset.bound = "true";
    initialize(editor);
  });
}
new MutationObserver(bindEditors).observe(document.body, {childList: true, subtree: true});
bindEditors();
