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
    if (["collection", "species", "pots", "pot", "plant", "plant_measurement", "plant_start_leaf", "leaf", "illustrated_leaf", "log_leaf", "propagation", "tool", "quick_measurement"].includes(route.dataset.journalRoute)) {
      showCollectionForm(null);
    }
    Shiny.setInputValue("journal_route", {
      destination: route.dataset.journalRoute,
      value: route.dataset.journalValue,
      labelAction: "labelAction" in route.dataset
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
  document.getElementById(button.dataset.collectionForm)?.querySelector("[data-leaf-outline]")
    ?.dispatchEvent(new Event("leaflab-reset-outline"));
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
Shiny.addCustomMessageHandler("leaflab.openNewLeafForm", _message => {
  document.querySelector("#collection_leaf [data-leaf-outline]")
    ?.dispatchEvent(new Event("leaflab-reset-outline"));
  showCollectionForm("collection_leaf");
});
Shiny.addCustomMessageHandler("leaflab.closeLeafForm", _message => {
  document.querySelector("#collection_leaf [data-leaf-outline]")?.dispatchEvent(new Event("leaflab-reset-outline"));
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
  document.querySelector("#collection_hardened [data-leaf-outline]")
    ?.dispatchEvent(new Event("leaflab-reset-outline"));
  const form = document.getElementById("collection_hardened");
  if (form) {
    form.open = false;
    form.hidden = true;
  }
});

function addChopPiece(form, position) {
  const list = form.querySelector("[data-chop-pieces]");
  if (list.children.length >= 30) return;
  if (position !== "Mid cut" && [...list.children].some(piece => piece.elements.position.value === position)) return;
  const piece = form.querySelector("template").content.firstElementChild.cloneNode(true);
  piece.elements.position.value = position;
  if (position === "Rooted base") {
    piece.elements.roots.value = "Original roots retained";
    piece.elements.pot.value = form.dataset.chopBasePot;
  }
  const ranks = ["Rooted base", "Mid cut", "Top cut"];
  const next = [...list.children].find(item => ranks.indexOf(item.elements.position.value) > ranks.indexOf(position));
  list.insertBefore(piece, next ?? null);
  labelChopPieces(list);
}

function labelChopPieces(list) {
  [...list.children].forEach((piece, index) => {
    piece.querySelector("[data-chop-piece-title]").textContent = `Piece ${index + 1}`;
  });
}

document.addEventListener("toggle", event => {
  if (!event.target.open) return;
  const form = event.target.querySelector?.(":scope > [data-chop-form]");
  if (!form || form.dataset.ready) return;
  form.dataset.ready = "true";
  addChopPiece(form, "Rooted base");
  addChopPiece(form, "Top cut");
}, true);

document.addEventListener("click", event => {
  const form = event.target.closest("[data-chop-form]");
  if (!form) return;
  const add = event.target.closest("[data-add-chop-piece]");
  const remove = event.target.closest("[data-remove-chop-piece]");
  if (add) addChopPiece(form, add.dataset.addChopPiece);
  if (remove) {
    remove.closest("fieldset").remove();
    labelChopPieces(form.querySelector("[data-chop-pieces]"));
  }
});

document.addEventListener("submit", event => {
  const form = event.target.closest("[data-chop-form]");
  if (!form) return;
  event.preventDefault();
  const pieces = [...form.querySelector("[data-chop-pieces]").children].map(piece => {
    const fields = [...piece.elements].filter(input => input.name && input.name !== "leaves");
    return {
      ...Object.fromEntries(fields.map(input => [input.name, input.value])),
      leaves: [...piece.querySelectorAll('input[name="leaves"]:checked')].map(input => input.value),
    };
  });
  Shiny.setInputValue("save_monstera_chop", {
    plant: form.dataset.chopPlant,
    request: form.dataset.chopRequest,
    cutOn: form.elements.cutOn.value,
    pieces,
  }, {priority: "event"});
});
