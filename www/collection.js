document.addEventListener("click", (event) => {
  const button = event.target.closest("#collection_add button");
  if (!button) return;

  const menu = document.getElementById("collection_add");
  menu.open = false;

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
