// ---------------------------------------------------------------------------
// The hero background: a field of flowing threads.
//
// Dozens of near-parallel lines drift across the hero, bending as they go.
// Where they crowd together they read as a bright ridge; where they spread
// they fade into the navy. The cursor pushes them aside and they ease back.
//
// Plain canvas and requestAnimationFrame — no library, nothing to install.
// It draws nothing at all if the student prefers reduced motion.
// ---------------------------------------------------------------------------

(function () {
  const canvas = document.getElementById("threads");
  if (!canvas) return;

  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const ctx = canvas.getContext("2d", { alpha: true });
  if (!ctx) return;

  // --- shape of the field -------------------------------------------------

  const LINES = 60; // enough to read as a surface, few enough to stay smooth
  const STEP = 12; // pixels between sample points along each line
  const SPREAD = 0.82; // how much of the hero height the band occupies

  // Three waves of different wavelength added together, so the ridges never
  // repeat on an obvious beat.
  const WAVES = [
    { length: 0.0013, height: 96, speed: 0.00016 },
    { length: 0.0027, height: 44, speed: -0.00026 },
    { length: 0.0059, height: 17, speed: 0.00041 },
  ];

  const PUSH_RADIUS = 300; // how far the cursor is felt
  const PUSH_STRENGTH = 105; // how far it shoves a line at the centre

  let width = 0;
  let height = 0;
  let dpr = 1;

  // Where the cursor is, and where the lines currently believe it is. The
  // gap between the two is what makes it ease rather than snap.
  const pointer = { x: -9999, y: -9999, on: 0 };
  const eased = { x: -9999, y: -9999, on: 0 };

  function resize() {
    const rect = canvas.getBoundingClientRect();
    dpr = Math.min(window.devicePixelRatio || 1, 2); // 2x is plenty
    width = rect.width;
    height = rect.height;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function draw(time) {
    ctx.clearRect(0, 0, width, height);

    // Ease the cursor's influence toward where it actually is.
    eased.x += (pointer.x - eased.x) * 0.08;
    eased.y += (pointer.y - eased.y) * 0.08;
    eased.on += (pointer.on - eased.on) * 0.05;

    const midY = height * 0.52;
    const gap = (height * SPREAD) / LINES;

    for (let i = 0; i < LINES; i++) {
      // -1 at the top of the band, +1 at the bottom.
      const t = i / (LINES - 1);
      const offset = (t - 0.5) * 2;
      const baseY = midY + offset * height * SPREAD * 0.5;

      // Lines near the middle of the band swing widest, which is what gives
      // the field its ribbon shape rather than looking like ruled paper.
      // The extra term makes neighbouring lines disagree slightly, so they
      // crowd into bright ridges in places and open up in others.
      const swing =
        Math.cos(offset * Math.PI * 0.5) * (0.78 + 0.22 * Math.sin(i * 0.42));

      ctx.beginPath();

      for (let x = -STEP; x <= width + STEP; x += STEP) {
        let y = baseY;

        for (const wave of WAVES) {
          y +=
            Math.sin(x * wave.length + time * wave.speed + i * 0.09) *
            wave.height *
            swing;
        }

        // The cursor pushes lines away from itself, falling off smoothly.
        if (eased.on > 0.01) {
          const dx = x - eased.x;
          const dy = baseY - eased.y;
          const dist = Math.hypot(dx, dy);
          if (dist < PUSH_RADIUS) {
            const fall = 1 - dist / PUSH_RADIUS;
            y += Math.sign(dy || 1) * fall * fall * PUSH_STRENGTH * eased.on;
          }
        }

        if (x === -STEP) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }

      // Brightest through the middle of the band, fading at both edges, with
      // a warm cast on every sixth line so the field isn't flatly monochrome.
      const fade = Math.pow(Math.max(0, swing), 1.35);
      const warm = i % 6 === 0;
      ctx.strokeStyle = warm
        ? `rgba(232, 200, 122, ${0.1 + fade * 0.42})`
        : `rgba(214, 230, 255, ${0.07 + fade * 0.3})`;
      ctx.lineWidth = warm ? 1.25 : 1;
      ctx.stroke();
    }
  }

  // --- running it ---------------------------------------------------------

  let frame = 0;
  let running = false;

  function loop(now) {
    draw(now);
    frame = requestAnimationFrame(loop);
  }

  function start() {
    if (running) return;
    running = true;
    frame = requestAnimationFrame(loop);
  }

  function stop() {
    running = false;
    cancelAnimationFrame(frame);
  }

  resize();

  if (reduced) {
    draw(0); // one still frame, no animation
  } else {
    start();

    // Don't burn a core animating a hero nobody is looking at.
    document.addEventListener("visibilitychange", () =>
      document.hidden ? stop() : start()
    );

    const hero = canvas.closest(".hero") || canvas.parentElement;
    const watcher = new IntersectionObserver(
      ([entry]) => (entry.isIntersecting ? start() : stop()),
      { threshold: 0 }
    );
    watcher.observe(hero);

    hero.addEventListener("pointermove", (event) => {
      const rect = canvas.getBoundingClientRect();
      pointer.x = event.clientX - rect.left;
      pointer.y = event.clientY - rect.top;
      pointer.on = 1;
    });

    hero.addEventListener("pointerleave", () => {
      pointer.on = 0;
    });
  }

  let resizeTimer = 0;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      resize();
      if (reduced) draw(0);
    }, 150);
  });
})();
