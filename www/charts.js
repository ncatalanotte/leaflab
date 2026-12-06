(function () {
  const ids = ["trajectory", "velocity", "residuals", "compare_length", "compare_velocity", "width_growth", "compare_width", "compare_width_velocity"];
  let dashboardCharts = {};
  let comparisonCharts = {};
  let revision = 0;
  const painted = new WeakMap();

  function paint() {
    for (const id of ids) {
      const element = document.getElementById(id);
      if (!element) continue;
      const figure = dashboardCharts[id] ?? comparisonCharts[id];
      const width = element.clientWidth;
      const previous = painted.get(element);
      if (previous?.revision === revision && previous.width === width) continue;
      if (figure && !width) continue;
      painted.set(element, { revision, width });
      if (figure) {
        Plotly.react(
          element,
          figure.data,
          { ...figure.layout, width },
          { displaylogo: false }
        ).catch(() => {
          if (element.isConnected) {
            element.textContent = "Chart unavailable. Change the selected leaf or reopen Dashboard.";
          }
        });
      } else if (element.classList.contains("js-plotly-plot")) {
        Plotly.purge(element);
      }
    }
  }

  Shiny.addCustomMessageHandler("leaflab.charts", (message) => {
    dashboardCharts = message.charts || {};
    revision++;
    paint();
  });

  Shiny.addCustomMessageHandler("leaflab.compare", (message) => {
    comparisonCharts = message.charts || {};
    revision++;
    paint();
  });

  document.addEventListener("shown.bs.tab", paint);
  window.addEventListener("resize", paint);

  new MutationObserver((changes) => {
    if (changes.some(({ target, addedNodes }) =>
      target.id === "dashboard" ||
      Array.from(addedNodes).some((node) =>
        node.nodeType === Node.ELEMENT_NODE &&
        (ids.includes(node.id) || node.querySelector(ids.map(id => `#${id}`).join(",")))
      )
    )) paint();
  }).observe(document.body, { childList: true, subtree: true });
})();
