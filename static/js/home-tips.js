(() => {
  const tip = document.querySelector("[data-ball-tip]");
  const count = tip?.querySelector("[data-ball-tip-count]");
  const text = tip?.querySelector("[data-ball-tip-text]");

  if (!tip || !count || !text) {
    return;
  }

  const tips = [
    "Click on User Profile icon to select a language",
    'Select "Betting Rules" for answers on how the stuff works',
    'Tournament Groups and Teams can be viewed in "Standings"',
    'Games calendar is in "Schedules"',
    'Select "Make Bet" to play',
    '"Outcomes" shows current status of bidders\' positions',
  ];
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const visibleDuration = 7000;
  const fadeDuration = 500;
  const hiddenDuration = 1000;
  let current = 0;

  const updateTip = () => {
    current = (current + 1) % tips.length;
    count.textContent = `Tip ${current + 1} / ${tips.length}`;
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
