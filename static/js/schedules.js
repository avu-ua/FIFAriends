(() => {
  const userId = document.body.dataset.userId || "anonymous";
  const storageKey = `fifakumpels:open-schedule-matches:${userId}`;
  const cards = document.querySelectorAll(".schedule-mobile-card[data-match-id]");

  let openMatches = [];
  try {
    openMatches = JSON.parse(localStorage.getItem(storageKey) || "[]");
  } catch {
    openMatches = [];
  }

  cards.forEach((card) => {
    card.open = openMatches.includes(card.dataset.matchId);
    card.addEventListener("toggle", () => {
      const selected = [...cards]
        .filter((item) => item.open)
        .map((item) => item.dataset.matchId);
      try {
        localStorage.setItem(storageKey, JSON.stringify(selected));
      } catch {
        // Persistence is optional when storage is unavailable.
      }
    });
  });
})();
