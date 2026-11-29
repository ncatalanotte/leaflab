(() => {
  function attach(canvas) {
    if (canvas.dataset.ready) return;
    canvas.dataset.ready = "true";
    const container = canvas.parentElement;
    const status = container.querySelector("[data-trace-status]");
    const painter = canvas.getContext("2d");
    const source = canvas.dataset.leafTrace;
    const photo = new Image();
    const marks = [];
    const trace = [];
    const instructions = ["First ruler end", "Second ruler end", "Blade tip", "Sinus", "Left lobe", "Right lobe"];

    function draw() {
      if (!photo.naturalWidth) return;
      painter.drawImage(photo, 0, 0, canvas.width, canvas.height);
      painter.strokeStyle = "#ffffff";
      painter.lineWidth = 2;
      if (trace.length) {
        painter.beginPath();
        trace.forEach(([x, y], i) => i ? painter.lineTo(x * canvas.width, y * canvas.height) :
          painter.moveTo(x * canvas.width, y * canvas.height));
        if (trace.length >= 5) painter.closePath();
        painter.stroke();
      }
      painter.fillStyle = "#ffcf60";
      marks.forEach(([x, y]) => {
        painter.beginPath();
        painter.arc(x * canvas.width, y * canvas.height, 5, 0, 2 * Math.PI);
        painter.fill();
      });
      status.textContent = marks.length < 6 ? instructions[marks.length] : `Outline points: ${trace.length} (minimum 5)`;
      window.Shiny?.setInputValue("field_trace", {
        source, aspect: canvas.height / canvas.width, marks, trace
      }, {priority: "event"});
    }
    photo.onload = () => {
      canvas.width = Math.min(900, photo.naturalWidth);
      canvas.height = Math.round(canvas.width * photo.naturalHeight / photo.naturalWidth);
      draw();
    };
    photo.onerror = () => { status.textContent = "Photo unavailable. Choose another photo or retry."; };
    photo.src = source;
    canvas.addEventListener("click", event => {
      if (!photo.naturalWidth) return;
      const box = canvas.getBoundingClientRect();
      const point = [(event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height];
      if (marks.length < 6) marks.push(point);
      else if (trace.length < 120) trace.push(point);
      draw();
    });
    container.querySelector("[data-trace-undo]").onclick = () => {
      (trace.length ? trace : marks).pop();
      draw();
    };
    container.querySelector("[data-trace-reset]").onclick = () => {
      marks.length = trace.length = 0;
      draw();
    };
  }
  new MutationObserver(() => document.querySelectorAll("[data-leaf-trace]").forEach(attach))
    .observe(document.documentElement, {childList: true, subtree: true});
})();
