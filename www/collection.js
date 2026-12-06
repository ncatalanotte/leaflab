function downloadPlate(button) {
  const original = button.closest(".specimen-plate").querySelector("svg");
  const copy = original.cloneNode(true);
  const propertyNames = ["fill", "stroke", "stroke-dasharray", "stroke-width",
    "font-family", "font-weight", "font-size"];
  const originals = original.querySelectorAll("*");
  copy.querySelectorAll("*").forEach((element, index) => {
    const style = getComputedStyle(originals[index]);
    propertyNames.forEach(property => element.style.setProperty(property, style.getPropertyValue(property)));
  });
  copy.querySelectorAll(".plate-leaf-target").forEach(target => target.remove());
  copy.setAttribute("role", "img");
  const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
  title.textContent = original.getAttribute("aria-label");
  copy.prepend(title);
  const note = document.createElementNS("http://www.w3.org/2000/svg", "desc");
  note.textContent = button.closest("figure").querySelector("figcaption").textContent;
  copy.prepend(note);
  const source = new XMLSerializer().serializeToString(copy);
  const url = URL.createObjectURL(new Blob([source], { type: "image/svg+xml;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  const name = button.dataset.downloadPlate.replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "");
  link.download = `${name || "LeafLab"}-blade-illustration.svg`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

document.addEventListener("keydown", (event) => {
  if (event.target.matches(".plate-leaf-target") && ["Enter", " "].includes(event.key)) {
    event.preventDefault();
    if (!event.repeat) event.target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    return;
  }
  const menu = event.target.closest(".header-menu[open]");
  if (event.key === "Escape" && menu) {
    menu.open = false;
    menu.querySelector("summary").focus();
  }
});

document.addEventListener("click", (event) => {
  const headerMenu = document.querySelector(".header-menu[open]");
  if (headerMenu && !event.target.closest(".header-menu > summary")) {
    headerMenu.open = false;
    if (headerMenu.contains(event.target)) headerMenu.querySelector("summary").focus();
  }

  const plate = event.target.closest("[data-download-plate]");
  if (plate) {
    downloadPlate(plate);
    return;
  }

  const route = event.target.closest("[data-journal-route]");
  if (route) {
    if (["collection", "species", "pots", "pot", "plant", "leaf", "illustrated_leaf", "log_leaf", "propagation", "tool", "quick_measurement"].includes(route.dataset.journalRoute)) {
      showCollectionForm(null);
    }
    Shiny.setInputValue("journal_route", {
      destination: route.dataset.journalRoute,
      value: route.dataset.journalValue
    }, { priority: "event" });
    return;
  }

  const checklist = event.target.closest("[data-log-leaf]");
  if (checklist) {
    Shiny.setInputValue("checklist_log", checklist.dataset.logLeaf, { priority: "event" });
    return;
  }

  const button = event.target.closest("[data-collection-form]");
  if (!button) return;

  if (button.dataset.collectionForm === "collection_hardened") {
    Shiny.setInputValue("historical_form", crypto.randomUUID(), {priority:"event"});
  }
  if (button.dataset.collectionForm === "collection_leaf") {
    document.querySelector("[data-leaf-outline]")?.dispatchEvent(new Event("leaflab-reset-outline"));
  }
  showCollectionForm(button.dataset.collectionForm);
});

function showCollectionForm(id) {
  const menu = document.getElementById("collection_add");
  if (menu) menu.open = false;
  for (const form of document.querySelectorAll("#collection_plant, #collection_leaf, #collection_hardened, #collection_photo")) {
    const selected = form.id === id;
    form.hidden = !selected;
    form.open = selected;
    if (selected) form.querySelector("summary").focus();
  }
}

Shiny.addCustomMessageHandler("leaflab.openPlantForm", _message => showCollectionForm("collection_plant"));
Shiny.addCustomMessageHandler("leaflab.closeLeafForm", _message => {
  document.querySelector("[data-leaf-outline]")?.dispatchEvent(new Event("leaflab-reset-outline"));
  showCollectionForm(null);
});

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const menu = event.target.closest("#collection_add[open]");
  if (menu) {
    menu.open = false;
    menu.querySelector("summary").focus();
  }
});

Shiny.addCustomMessageHandler("leaflab.closePlantForm", (_message) => {
  const form = document.getElementById("collection_plant");
  if (form) {
    form.open = false;
    form.hidden = true;
  }
});


Shiny.addCustomMessageHandler("leaflab.closeHistoricalForm", (_message) => {
  const form = document.getElementById("collection_hardened");
  if (form) {
    form.open = false;
    form.hidden = true;
  }
});
