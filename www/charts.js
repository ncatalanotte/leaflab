(function () {
  const ids = ["trajectory", "velocity", "residuals", "compare_length", "compare_velocity", "width_growth", "compare_width", "compare_width_velocity"];
  let dashboardCharts = {};
  let comparisonCharts = {};
  let revision = 0;
  const painted = new WeakMap();

  const scheme = window.matchMedia("(prefers-color-scheme: dark)");
  const darkSeries = {
    "#6b527f": "#cda6e8", "#376c8a": "#89c8ef", "#966529": "#e9b36f",
    "#436b54": "#a0d6ad", "#579174": "#8fcdae", "#276649": "#80c99d",
    "#838984": "#aab9ac", "#999e9a": "#bdcbc1", "#777d78": "#a0afa5",
    "#79598b": "#cba8e7",
  };

  function styleSeries(style) {
    if (!style) return style;
    const color = value => darkSeries[value] ?? value;
    return {
      ...style,
      ...(style.color !== undefined ? {
        color: Array.isArray(style.color) ? style.color.map(color) : color(style.color),
      } : {}),
      ...(style.line ? { line: styleSeries(style.line) } : {}),
    };
  }

  function theme(figure) {
    if (!scheme.matches) return figure;
    const { layout } = figure;
    const foreground = "#e5ede2";
    const surface = "#202e26";
    const axis = original => ({
      ...original, gridcolor: "#3b5044", zerolinecolor: "#597063", linecolor: "#597063",
    });
    return {
      data: figure.data.map(trace => ({
        ...trace,
        ...(trace.line ? { line: styleSeries(trace.line) } : {}),
        ...(trace.marker ? { marker: styleSeries(trace.marker) } : {}),
      })),
      layout: {
        ...layout,
        paper_bgcolor: surface,
        plot_bgcolor: surface,
        font: { ...layout.font, color: foreground },
        xaxis: axis(layout.xaxis),
        yaxis: axis(layout.yaxis),
        modebar: { bgcolor: surface, color: "#aab9ac", activecolor: foreground },
        hoverlabel: { bgcolor: "#2a3b30", font: { color: foreground } },
      },
    };
  }

  scheme.addEventListener("change", () => {
    revision++;
    paint();
  });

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
        const view = theme(figure);
        Plotly.react(
          element,
          view.data,
          { ...view.layout, width },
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
