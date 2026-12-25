document.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey ||
      event.target.closest("input, select, textarea, button, [contenteditable]")) return;
  const choice = {a: "accept", r: "reject", e: "repair"}[event.key.toLowerCase()];
  const field = document.getElementById("decision");
  if (choice && field) {
    event.preventDefault();
    field.value = choice;
    field.focus();
  }
});
