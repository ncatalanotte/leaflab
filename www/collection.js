document.addEventListener("click", (event) => {
  const route = event.target.closest("[data-journal-route]");
  if (route) {
    if (["collection", "species", "pot", "plant", "leaf", "log_leaf", "propagation"].includes(route.dataset.journalRoute)) {
      for (const form of document.querySelectorAll("#collection_plant, #collection_leaf, #collection_photo")) {
        form.hidden = true;
        form.open = false;
      }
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

  const menu = document.getElementById("collection_add");
  if (menu) menu.open = false;

  for (const form of document.querySelectorAll("#collection_plant, #collection_leaf, #collection_photo")) {
    const selected = form.id === button.dataset.collectionForm;
    form.hidden = !selected;
    form.open = selected;
    if (selected) form.querySelector("summary").focus();
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const menu = event.target.closest("#collection_add[open]");
  if (menu) {
    menu.open = false;
    menu.querySelector("summary").focus();
  }
});
