(() => {
  document.querySelectorAll("[data-outcome-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const details = document.querySelectorAll(
        `[data-detail-group="${button.dataset.outcomeToggle}"]`
      );
      if (!details.length) {
        return;
      }
      const willOpen = details[0].hidden;
      details.forEach((detail) => {
        detail.hidden = !willOpen;
      });
      button.setAttribute("aria-expanded", String(willOpen));
    });
  });

  document.querySelectorAll("[data-outcome-dialog]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = document.getElementById(button.dataset.outcomeDialog);
      if (dialog?.showModal) {
        dialog.showModal();
      }
    });
  });

  document.querySelectorAll(".outcome-dialog").forEach((dialog) => {
    dialog.querySelector("[data-dialog-close]")?.addEventListener("click", () => {
      dialog.close();
    });
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) {
        dialog.close();
      }
    });
  });
})();
