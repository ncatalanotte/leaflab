const modelName = "onnx-community/sam2.1-hiera-tiny-ONNX";
const revision = "b9034919d2d898944252ac8984061e0efa48ed21";
let loader;
let cachedImage;

async function modelMask({imageId, pixels, width, height, prompts}) {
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
  const {library, model, processor} = await loader;
  if (cachedImage?.id !== imageId) {
    cachedImage = {id: imageId, raw: new library.RawImage(pixels, width, height, 4)};
  }
  const input = await processor(cachedImage.raw, {
    input_points: [[prompts.map(([x, y]) => [x, y])]],
    input_labels: [[prompts.map(([, , label]) => label)]],
  });
  cachedImage.embedding ??= await model.get_image_embeddings(input);
  const prediction = await model({...input, ...cachedImage.embedding});
  const [masks] = await processor.post_process_masks(
    prediction.pred_masks, input.original_sizes, input.reshaped_input_sizes,
  );
  const scores = Array.from(prediction.iou_scores.data);
  const best = scores.indexOf(Math.max(...scores));
  return Uint8Array.from(masks.data.slice(best * width * height, (best + 1) * width * height), Number);
}

function colorMask({pixels, width, height, prompts}) {
  const area = width * height;
  const mask = new Uint8Array(area);
  const region = new Uint8Array(area);
  const queue = new Int32Array(area);
  const samples = prompts.map(([x, y, label]) => {
    const i = (y * width + x) * 4;
    return [pixels[i], pixels[i + 1], pixels[i + 2], label, x, y];
  });
  for (let i = 0; i < area; i++) {
    const x = i % width, y = Math.floor(i / width), offset = i * 4;
    let foreground = 82 ** 2, background = Infinity;
    for (const [r, g, b, label, sx, sy] of samples) {
      const distance = (pixels[offset] - r) ** 2 + (pixels[offset + 1] - g) ** 2 +
        (pixels[offset + 2] - b) ** 2 + 260 * (((x - sx) / width) ** 2 + ((y - sy) / height) ** 2);
      if (label) foreground = Math.min(foreground, distance);
      else background = Math.min(background, distance);
    }
    region[i] = Number(foreground < 82 ** 2 && foreground < background);
  }
  let end = 0;
  const add = i => {
    if (region[i] && !mask[i]) {
      mask[i] = 1;
      queue[end++] = i;
    }
  };
  for (const [x, y, label] of prompts) if (label) add(y * width + x);
  for (let start = 0; start < end; start++) {
    const i = queue[start], x = i % width;
    if (x > 0) add(i - 1);
    if (x < width - 1) add(i + 1);
    if (i >= width) add(i - width);
    if (i < area - width) add(i + width);
  }
  return mask;
}

self.addEventListener("message", async ({data}) => {
  try {
    const mask = data.lightweight ? colorMask(data) : await modelMask(data);
    self.postMessage({id: data.id, mask}, [mask.buffer]);
  } catch {
    self.postMessage({id: data.id, failed: true});
  }
});
