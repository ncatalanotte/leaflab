(() => {
  let element;
  let widget;

  const send = token => Shiny.setInputValue("auth_captcha", token, { priority: "event" });

  function renderChallenge() {
    if (!window.turnstile) return;
    const next = document.querySelector("#auth_challenge");
    if (next === element) return;
    if (widget !== undefined) window.turnstile.remove(widget);
    element = next;
    widget = undefined;
    if (!element) return;
    widget = window.turnstile.render(element, {
      sitekey: element.dataset.sitekey,
      size: "flexible",
      callback: send,
      "expired-callback": () => send(""),
      "error-callback": () => send(""),
    });
  }

  window.leafLabTurnstileReady = renderChallenge;
  new MutationObserver(renderChallenge).observe(document.body, { childList: true, subtree: true });
  Shiny.addCustomMessageHandler("leaflab.resetCaptcha", () => {
    send("");
    if (widget !== undefined) window.turnstile.reset(widget);
  });
})();
