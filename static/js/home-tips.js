(() => {
  const tip = document.querySelector("[data-ball-tip]");
  const count = tip?.querySelector("[data-ball-tip-count]");
  const text = tip?.querySelector("[data-ball-tip-text]");

  if (!tip || !count || !text) {
    return;
  }

  const tips = JSON.parse(
    document.querySelector("[data-home-tips]")?.textContent || "[]",
  );
  if (!tips.length) {
    return;
  }
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const tipLabel = tip.dataset.tipLabel;
  const visibleDuration = 7000;
  const fadeDuration = 500;
  const hiddenDuration = 1000;
  let current = 0;

  const updateTip = () => {
    current = (current + 1) % tips.length;
    count.textContent = `${tipLabel} ${current + 1} / ${tips.length}`;
    text.textContent = tips[current];
  };

  const scheduleNextTip = () => {
    window.setTimeout(() => {
      if (reduceMotion.matches) {
        updateTip();
        scheduleNextTip();
        return;
      }

      tip.classList.add("ball-tip-changing");
      window.setTimeout(() => {
        updateTip();
        window.setTimeout(() => {
          tip.classList.remove("ball-tip-changing");
          window.setTimeout(scheduleNextTip, fadeDuration);
        }, hiddenDuration);
      }, fadeDuration);
    }, visibleDuration);
  };

  scheduleNextTip();
})();
