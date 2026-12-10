// ---------------------------------------------------------------------------
// The hero background: a field of flowing threads.
//
// A still field of near-parallel lines across the hero. Nothing drifts on
// its own: the lines only move where the cursor pushes them, and they ease
// back once it leaves.
//
// Plain canvas and requestAnimationFrame, no library. Because the field is
// static, the loop only runs while the cursor is actually doing something,
// so an idle page costs nothing.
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

  // Three wavelengths added together, so the ridges never repeat on an
  // obvious beat. The phases are fixed: this is a shape, not an animation.
  const WAVES = [
    { length: 0.0013, height: 62, phase: 0 },
    { length: 0.0027, height: 26, phase: 2.1 },
    { length: 0.0059, height: 9, phase: 4.3 },
  ];

  const REACH = 275;     // how far the cursor is felt
  const SWELL = 26;      // how far it lifts a line at the very centre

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

  let ripple = 0;

  function draw() {
    ctx.clearRect(0, 0, width, height);

    // The ripple only advances while the cursor is over the hero.
    ripple += 0.035 * Math.max(eased.on, 0);

    // Ease the cursor's influence toward where it actually is.
    eased.x += (pointer.x - eased.x) * 0.1;
    eased.y += (pointer.y - eased.y) * 0.1;
    eased.on += (pointer.on - eased.on) * 0.07;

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
          y += Math.sin(x * wave.length + wave.phase + i * 0.09) * wave.height * swing;
        }

        // The cursor pushes lines away from itself, falling off smoothly.
        // A ripple spreading out from the cursor. Every line near it moves
        // the same way at the same distance, so the field undulates rather
        // than splitting open around the pointer.
        if (eased.on > 0.01) {
          const dist = Math.hypot(x - eased.x, baseY - eased.y);
          if (dist < REACH) {
            const fall = 1 - dist / REACH;
            y +=
              Math.sin(dist * 0.022 - ripple) * fall * fall * SWELL * eased.on;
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

  /** Has the field finished easing back to where it belongs? */
  function settled() {
    return (
      Math.abs(pointer.x - eased.x) < 0.5 &&
      Math.abs(pointer.y - eased.y) < 0.5 &&
      Math.abs(pointer.on - eased.on) < 0.002
    );
  }

  function loop() {
    draw();
    if (settled() && pointer.on < 0.01) {
      running = false; // nothing left to move; stop until the cursor returns
      return;
    }
    frame = requestAnimationFrame(loop);
  }

  function wake() {
    if (running) return;
    running = true;
    frame = requestAnimationFrame(loop);
  }

  resize();
  draw(); // the still field, drawn once

  if (!reduced) {
    const hero = canvas.closest(".hero") || canvas.parentElement;

    hero.addEventListener("pointermove", (event) => {
      const rect = canvas.getBoundingClientRect();
      pointer.x = event.clientX - rect.left;
      pointer.y = event.clientY - rect.top;
      pointer.on = 1;
      wake();
    });

    hero.addEventListener("pointerleave", () => {
      pointer.on = 0;
      wake(); // let the lines ease back
    });
  }

  let resizeTimer = 0;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      resize();
      draw();
    }, 150);
  });
})();
