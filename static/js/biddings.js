(() => {
  const dialog = document.querySelector("[data-bet-dialog]");
  const dialogMessage = dialog?.querySelector("[data-dialog-message]");
  let pendingForm;
  let pendingAction;

  const validScore = (value) => /^[0-9]$/.test(value);

  document.querySelectorAll("[data-bet-form]").forEach((form) => {
    const home = form.elements.home_score;
    const away = form.elements.away_score;
    const confirmButton = form.querySelector('[data-bet-action="confirm"]');
    const cancelButton = form.querySelector('[data-bet-action="cancel"]');
    const error = form.querySelector("[data-bet-error]");
    const locked = form.dataset.locked === "true";
    const hasBet = form.dataset.hasBet === "true";
    const deadline = new Date(form.dataset.deadline);

    const updateState = () => {
      if (locked) {
        confirmButton.disabled = true;
        cancelButton.disabled = true;
        return;
      }

      const homeValid = validScore(home.value);
      const awayValid = validScore(away.value);
      const complete = homeValid && awayValid;
      const changed =
        home.value !== home.dataset.original ||
        away.value !== away.dataset.original;

      confirmButton.disabled = !complete || !changed;
      cancelButton.disabled = !hasBet;

      const hasInvalidValue =
        (home.value !== "" && !homeValid) ||
        (away.value !== "" && !awayValid);
      error.textContent = hasInvalidValue
        ? "Use whole numbers from 0 to 9 for both teams."
        : "";
    };

    const resetForm = () => {
      home.value = home.dataset.original;
      away.value = away.dataset.original;
      form.elements.action.value = "";
      error.textContent = "";
      updateState();
    };

    [home, away].forEach((input) => {
      input.addEventListener("input", updateState);
      input.addEventListener("change", updateState);
    });

    form.querySelectorAll("[data-bet-action]").forEach((button) => {
      button.addEventListener("click", () => {
        if (button.disabled) {
          return;
        }
        if (!Number.isNaN(deadline.valueOf()) && new Date() >= deadline) {
          home.disabled = true;
          away.disabled = true;
          confirmButton.disabled = true;
          cancelButton.disabled = true;
          error.textContent =
            "This action is no longer possible because the betting deadline has passed.";
          return;
        }
        pendingForm = form;
        pendingAction = button.dataset.betAction;
        dialogMessage.textContent =
          pendingAction === "cancel"
            ? "Are you sure you want to cancel this bet?"
            : hasBet
              ? "Are you sure you want to update this bet?"
              : "Are you sure you want to place this bet?";
        if (typeof dialog.showModal === "function") {
          dialog.returnValue = "";
          dialog.showModal();
        } else if (window.confirm(dialogMessage.textContent)) {
          form.elements.action.value = pendingAction;
          form.requestSubmit();
        }
      });
    });

    form.resetBetCard = resetForm;
    updateState();
  });

  dialog?.addEventListener("close", () => {
    if (dialog.returnValue === "confirm" && pendingForm && pendingAction) {
      pendingForm.elements.action.value = pendingAction;
      pendingForm.requestSubmit();
    } else if (pendingForm) {
      pendingForm.resetBetCard();
    }
    pendingForm = undefined;
    pendingAction = undefined;
  });
})();
