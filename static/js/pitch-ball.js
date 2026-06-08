(() => {
  const ball = document.querySelector(".pitch-ball");
  const follower = document.querySelector("[data-ball-tip]");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  if (!ball || reduceMotion.matches) {
    return;
  }

  let x = window.innerWidth * 0.12;
  let y = window.innerHeight * 0.22;
  let velocityX = 72;
  let velocityY = 58;
  let rotation = 0;
  let previousTime;
  let animationFrame;
  let ballWidth = ball.offsetWidth;
  let ballHeight = ball.offsetHeight;

  const positionFollower = () => {
    if (!follower) {
      return;
    }

    const gap = 14;
    const padding = 12;
    const followerWidth = follower.offsetWidth;
    const followerHeight = follower.offsetHeight;
    const roomOnRight =
      x + ballWidth + gap + followerWidth <= window.innerWidth - padding;
    let followerX = roomOnRight
      ? x + ballWidth + gap
      : x - followerWidth - gap;
    let followerY = y + (ballHeight - followerHeight) / 2;

    followerX = Math.min(
      Math.max(followerX, padding),
      Math.max(padding, window.innerWidth - followerWidth - padding),
    );
    followerY = Math.min(
      Math.max(followerY, padding),
      Math.max(padding, window.innerHeight - followerHeight - padding),
    );
    follower.style.transform = `translate3d(${followerX}px, ${followerY}px, 0)`;
  };

  const draw = () => {
    ball.style.transform = `translate3d(${x}px, ${y}px, 0) rotate(${rotation}deg)`;
    positionFollower();
  };

  const animate = (time) => {
    if (previousTime === undefined) {
      previousTime = time;
    }

    const elapsed = Math.min((time - previousTime) / 1000, 0.05);
    const maxX = Math.max(0, window.innerWidth - ballWidth);
    const maxY = Math.max(0, window.innerHeight - ballHeight);

    x += velocityX * elapsed;
    y += velocityY * elapsed;

    if (x <= 0 || x >= maxX) {
      x = Math.min(Math.max(x, 0), maxX);
      velocityX *= -1;
    }
    if (y <= 0 || y >= maxY) {
      y = Math.min(Math.max(y, 0), maxY);
      velocityY *= -1;
    }

    rotation += (velocityX / Math.max(ballWidth, 1)) * elapsed * 45;
    draw();
    previousTime = time;
    animationFrame = requestAnimationFrame(animate);
  };

  const updateAnimation = () => {
    cancelAnimationFrame(animationFrame);
    previousTime = undefined;
    if (!document.hidden) {
      animationFrame = requestAnimationFrame(animate);
    }
  };

  window.addEventListener("resize", () => {
    ballWidth = ball.offsetWidth;
    ballHeight = ball.offsetHeight;
    x = Math.min(x, Math.max(0, window.innerWidth - ballWidth));
    y = Math.min(y, Math.max(0, window.innerHeight - ballHeight));
    draw();
  });
  document.addEventListener("visibilitychange", updateAnimation);

  draw();
  updateAnimation();
})();
