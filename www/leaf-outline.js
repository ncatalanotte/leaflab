const modelName = "onnx-community/sam2.1-hiera-tiny-ONNX";
const revision = "b9034919d2d898944252ac8984061e0efa48ed21";
let loader;

function loadModel() {
  loader ??= import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2")
    .then(async library => {
      library.env.allowLocalModels = false;
      library.env.backends.onnx.wasm.numThreads = 1;
      const [model, processor] = await Promise.all([
        library.Sam2Model.from_pretrained(modelName, {revision, device: "wasm", dtype: "q8"}),
        library.AutoProcessor.from_pretrained(modelName, {revision}),
      ]);
      return {library, model, processor};
    }).catch(error => { loader = null; throw error; });
  return loader;
}

function initialize(editor) {
  const canvas = editor.querySelector("canvas");
  const context = canvas.getContext("2d");
  // Keep the photo picker outside Shiny's automatic file-upload binding.
  const file = document.createElement("input");
  file.type = "file";
  file.accept = "image/jpeg,image/png,image/webp";
  file.hidden = true;
  editor.querySelector("[data-outline-file-host]").attachShadow({mode: "open"}).append(file);
  editor.querySelector("[data-choose-outline-photo]").addEventListener("click", () => file.click());
  const mode = editor.querySelector("select");
  const status = editor.querySelector("[role=status]");
  const confirm = editor.querySelector("[data-confirm-outline]");
  const reset = editor.querySelector("[data-reset-outline]");
  const brush = editor.querySelector("input[type=range]");
  const shade = document.createElement("canvas");
  let image, mask, raw, embedding, attachment, tip, prompts, generation = 0, drawing = false, busy = false;

  function clearConfirmation() {
    Shiny.setInputValue("confirmed_leaf_trace", null, {priority: "event"});
  }

  function render() {
    confirm.disabled = busy || !mask || !attachment || !tip;
    if (!image) return;
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    if (mask) {
      const overlay = new ImageData(canvas.width, canvas.height);
      mask.forEach((value, i) => {
        if (value) overlay.data.set([54, 218, 159, 100], i * 4);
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
    for (const [x, y, label] of prompts) mark([x, y], label ? "#a7f0cf" : "#ff956d");
    if (attachment) mark(attachment, "#ffe6a8");
    if (tip) mark(tip, "#a6dcff");
  }

  function clear() {
    generation++;
    image = mask = raw = embedding = attachment = tip = null;
    prompts = [];
    busy = drawing = false;
    canvas.hidden = true;
    mode.value = "keep";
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
      bitmap = await createImageBitmap(chosen);
      if (token !== generation) return;
      const ratio = Math.min(1, 640 / Math.max(bitmap.width, bitmap.height));
      canvas.width = shade.width = Math.max(1, Math.round(bitmap.width * ratio));
      canvas.height = shade.height = Math.max(1, Math.round(bitmap.height * ratio));
      image = document.createElement("canvas");
      image.width = canvas.width;
      image.height = canvas.height;
      image.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      canvas.hidden = false;
      status.textContent = "Tap the blade to start tracing.";
      render();
    } catch {
      if (token === generation) status.textContent = "Choose a JPEG or PNG photo under 25 MB.";
    } finally {
      bitmap?.close();
    }
  });

  async function segment() {
    const token = generation;
    busy = true;
    status.textContent = "Tracing… The first run downloads the model.";
    render();
    try {
      const {library, model, processor} = await loadModel();
      if (token !== generation) return;
      if (!raw) {
        const pixels = image.getContext("2d").getImageData(0, 0, image.width, image.height);
        raw = new library.RawImage(pixels.data, image.width, image.height, 4);
      }
      const input = await processor(raw, {
        input_points: [[prompts.map(([x, y]) => [x, y])]],
        input_labels: [[prompts.map(([, , label]) => label)]],
      });
      if (token !== generation) return;
      const embeddings = embedding ?? await model.get_image_embeddings(input);
      if (token !== generation) return;
      embedding = embeddings;
      const prediction = await model({...input, ...embeddings});
      const [masks] = await processor.post_process_masks(
        prediction.pred_masks, input.original_sizes, input.reshaped_input_sizes,
      );
      if (token !== generation) return;
      const scores = Array.from(prediction.iou_scores.data);
      const best = scores.indexOf(Math.max(...scores));
      const area = canvas.width * canvas.height;
      mask = Uint8Array.from(masks.data.slice(best * area, (best + 1) * area), Number);
      status.textContent = "Review the green area. Correct the mask, then mark the attachment and tip.";
    } catch (error) {
      if (token === generation) {
        prompts.pop();
        status.textContent = "Automatic tracing could not run. Try again or use Paint leaf to draw the mask.";
        console.warn("Leaf outline inference failed", error);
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
    for (let j = Math.max(0, y - radius); j <= Math.min(canvas.height - 1, y + radius); j++) {
      for (let i = Math.max(0, x - radius); i <= Math.min(canvas.width - 1, x + radius); i++) {
        if ((i - x) ** 2 + (j - y) ** 2 <= radius ** 2) mask[j * canvas.width + i] = Number(mode.value === "paint");
      }
    }
    render();
  }

  canvas.addEventListener("pointerdown", event => {
    if (!image || busy) return;
    clearConfirmation();
    const point = position(event);
    if (mode.value === "paint" || mode.value === "erase") {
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
  canvas.addEventListener("pointermove", event => { if (drawing) paint(position(event)); });
  canvas.addEventListener("lostpointercapture", () => { drawing = false; });
  reset.addEventListener("click", clear);
  confirm.addEventListener("click", () => {
    if (!mask || !attachment || !tip || busy) return;
    const ratio = Math.min(1, 256 / Math.max(canvas.width, canvas.height));
    const width = Math.max(1, Math.round(canvas.width * ratio));
    const height = Math.max(1, Math.round(canvas.height * ratio));
    const sampled = new Uint8Array(width * height);
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        sampled[y * width + x] = mask[
          Math.floor((y + .5) * canvas.height / height) * canvas.width +
          Math.floor((x + .5) * canvas.width / width)
        ];
      }
    }
    const scale = ([x, y]) => [x * width / canvas.width, y * height / canvas.height];
    Shiny.setInputValue("confirmed_leaf_trace", {
      width, height, mask: btoa(String.fromCharCode(...sampled)),
      attachment: scale(attachment), tip: scale(tip),
    }, {priority: "event"});
    status.textContent = "Outline confirmed. Save the new leaf to keep it.";
  });
  clear();
  editor.addEventListener("leaflab-reset-outline", clear);
}

function bindEditors() {
  document.querySelectorAll("[data-leaf-outline]:not([data-bound])").forEach(editor => {
    editor.dataset.bound = "true";
    initialize(editor);
  });
}
new MutationObserver(bindEditors).observe(document.body, {childList: true, subtree: true});
bindEditors();
