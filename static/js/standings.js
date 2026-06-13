(() => {
  const userId = document.body.dataset.userId || "anonymous";
  const stageStorageKey = `fifakumpels:open-knockout-stages:${userId}`;
  const stages = document.querySelectorAll(".knockout-stage[data-stage]");

  let openStages = [];
  try {
    openStages = JSON.parse(localStorage.getItem(stageStorageKey) || "[]");
  } catch {
    openStages = [];
  }

  stages.forEach((stage) => {
    stage.open = openStages.includes(stage.dataset.stage);
    stage.addEventListener("toggle", () => {
      const selected = [...stages]
        .filter((item) => item.open)
        .map((item) => item.dataset.stage);
      try {
        localStorage.setItem(stageStorageKey, JSON.stringify(selected));
      } catch {
        // Persistence is optional when storage is unavailable.
      }
    });
  });

  document.querySelectorAll(".team-column-toggle").forEach((toggle) => {
    const table = toggle.closest("table");
    const label = toggle.querySelector(".team-toggle-label");

    toggle.addEventListener("click", () => {
      const expanded = table.classList.toggle("team-column-expanded");
      toggle.setAttribute("aria-expanded", String(expanded));
      label.textContent = expanded ? label.dataset.wide : label.dataset.short;
    });
  });
})();
