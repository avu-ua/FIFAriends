(() => {
  const filters = document.querySelector("[data-bet-filters]");
  const filterEmpty = document.querySelector("[data-bet-filter-empty]");

  if (filters) {
    const filterInputs = filters.querySelectorAll("[data-bet-filter]");
    const cards = document.querySelectorAll("[data-bet-card-status]");

    const applyFilters = () => {
      const selected = filters.querySelector("[data-bet-filter]:checked")?.value;
      let visibleCount = 0;

      cards.forEach((card) => {
        const isVisible =
          selected === "all" || selected === card.dataset.betCardStatus;
        card.hidden = !isVisible;
        visibleCount += Number(isVisible);
      });

      if (filterEmpty) {
        filterEmpty.hidden = visibleCount !== 0;
      }
    };

    filterInputs.forEach((input) => {
      input.addEventListener("change", applyFilters);
    });
    applyFilters();
  }

  const dialog = document.querySelector("[data-bet-dialog]");
  const dialogMessage = dialog?.querySelector("[data-dialog-message]");
  const translations = document.querySelector("[data-bet-translations]")?.dataset;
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
    const isKnockout = form.dataset.knockout === "true";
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
      const knockoutDraw =
        isKnockout && complete && home.value === away.value;
      const changed =
        home.value !== home.dataset.original ||
        away.value !== away.dataset.original;

      confirmButton.disabled = !complete || !changed || knockoutDraw;
      cancelButton.disabled = !hasBet;

      const hasInvalidValue =
        (home.value !== "" && !homeValid) ||
        (away.value !== "" && !awayValid);
      error.textContent = hasInvalidValue
        ? translations.invalidScore
        : knockoutDraw
          ? translations.knockoutDraw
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
            translations.deadlinePassed;
          return;
        }
        pendingForm = form;
        pendingAction = button.dataset.betAction;
        dialogMessage.textContent =
          pendingAction === "cancel"
            ? translations.confirmCancel
            : hasBet
              ? translations.confirmUpdate
              : translations.confirmPlace;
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
