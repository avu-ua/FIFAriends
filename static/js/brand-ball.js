(() => {
  const container = document.querySelector("[data-brand-ball]");
  if (!container || !window.lottie) {
    return;
  }

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const animation = window.lottie.loadAnimation({
    container,
    renderer: "svg",
    loop: !reduceMotion,
    autoplay: !reduceMotion,
    path: container.dataset.animationPath,
    rendererSettings: {
      preserveAspectRatio: "xMidYMid meet",
    },
  });

  animation.addEventListener("DOMLoaded", () => {
    container.classList.add("is-ready");
    if (reduceMotion) {
      animation.goToAndStop(0, true);
    }
  });
})();
