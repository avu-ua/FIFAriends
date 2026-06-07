(() => {
  document.querySelectorAll("[data-flash-message]").forEach((message) => {
    window.setTimeout(() => {
      message.classList.add("message-hiding");
      message.addEventListener("transitionend", () => message.remove(), {
        once: true,
      });
      window.setTimeout(() => message.remove(), 400);
    }, 5000);
  });
})();
