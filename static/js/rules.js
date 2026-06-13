(() => {
  const userId = document.body.dataset.userId || "anonymous";
  const storageKey = `fifakumpels:open-rules:${userId}`;
  const items = document.querySelectorAll(".rules-item[data-rule-id]");

  let openRules = [];
  try {
    openRules = JSON.parse(localStorage.getItem(storageKey) || "[]");
  } catch {
    openRules = [];
  }

  items.forEach((item) => {
    item.open = openRules.includes(item.dataset.ruleId);
    item.addEventListener("toggle", () => {
      const selected = [...items]
        .filter((rule) => rule.open)
        .map((rule) => rule.dataset.ruleId);
      try {
        localStorage.setItem(storageKey, JSON.stringify(selected));
      } catch {
        // Persistence is optional when storage is unavailable.
      }
    });
  });
})();
