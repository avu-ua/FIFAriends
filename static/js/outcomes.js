(() => {
  document.querySelectorAll("[data-outcome-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const detail = document.getElementById(button.dataset.outcomeToggle);
      if (!detail) {
        return;
      }
      const willOpen = detail.hidden;
      detail.hidden = !willOpen;
      button.setAttribute("aria-expanded", String(willOpen));
    });
  });
})();
