// ---------------------------------------------------------------------------
// Behaviour used across the site.
//
// The site works completely without JavaScript — every page renders on the
// server and every action is a normal form post. Everything here is polish.
// ---------------------------------------------------------------------------

const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------------------------------------------------------------------------
// 1. The landing sequence
//
// The car drives in from the right. When it parks, the headline rises a line
// at a time, then the lede, then the search bar. One timeline, so the order
// can never fall out of step.
// ---------------------------------------------------------------------------

function runHeroSequence() {
  const hero = document.querySelector(".hero");
  if (!hero) return false;

  const steps = [...hero.querySelectorAll("[data-step]")].sort(
    (a, b) => Number(a.dataset.step) - Number(b.dataset.step)
  );

  // Reduced motion: no drive-in, no stagger. Everything is simply there.
  if (reduced) {
    document.body.classList.add("parked");
    steps.forEach((el) => el.classList.add("in"));
    hero.querySelectorAll(".hero-title .line > span").forEach((l) =>
      l.style.setProperty("background-position", "-80% 0")
    );
    return true;
  }

  requestAnimationFrame(() => {
    // Next frame, so the browser has the start position before it animates.
    document.body.classList.add("parked");
  });

  const DRIVE_MS = 1750; // matches the transition in the stylesheet
  const GAP_MS = 110;

  // The car slides into place and then keeps driving: wheels turning, road
  // running underneath it. Only its position on screen settles.
  const lines = [...hero.querySelectorAll(".hero-title .line > span")];

  window.setTimeout(() => {
    steps.forEach((el, i) => {
      window.setTimeout(() => el.classList.add("in"), i * GAP_MS);
    });

    // Once the sentence is up, a band of light runs along it, one line
    // after the next, so it reads first word to last.
    window.setTimeout(() => {
      lines.forEach((line, i) => {
        line.style.setProperty("--l", i);
        line.classList.add("shine");
      });
    }, steps.length * GAP_MS + 240);
  }, DRIVE_MS - 500); // the text starts as the car arrives, not after

  return true;
}

// ---------------------------------------------------------------------------
// 2. The nav turns solid once it leaves the hero
//
// Over the dark hero the pill is glass. Scroll onto a white section and that
// same glass would make the links unreadable, so it goes solid navy.
// ---------------------------------------------------------------------------

function wireNavTone() {
  const hero = document.querySelector(".hero");
  const nav = document.querySelector(".nav-over");
  if (!hero || !nav) return;

  const update = () => {
    // Solid as soon as the bottom of the hero passes under the pill.
    const past = hero.getBoundingClientRect().bottom < 90;
    nav.classList.toggle("is-solid", past);
  };

  update();
  window.addEventListener("scroll", update, { passive: true });
  window.addEventListener("resize", update);
}

// ---------------------------------------------------------------------------
// 3. Everything else with .r reveals on scroll
// ---------------------------------------------------------------------------

function revealOnScroll() {
  // Anything in the hero is handled by the sequence above.
  const items = [...document.querySelectorAll(".r, .reveal")].filter(
    (el) => !el.closest(".hero")
  );
  if (!items.length) return;

  if (reduced || !("IntersectionObserver" in window)) {
    items.forEach((el) => el.classList.add("in", "is-visible"));
    return;
  }

  const watcher = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;

        // Stagger anything that shares a parent, so a row of cards arrives
        // one after another rather than all at once.
        const siblings = [...entry.target.parentElement.children].filter((el) =>
          el.classList.contains("r") || el.classList.contains("reveal")
        );
        const place = Math.max(0, siblings.indexOf(entry.target));

        window.setTimeout(
          () => entry.target.classList.add("in", "is-visible"),
          place * 85
        );
        watcher.unobserve(entry.target);
      });
    },
    { rootMargin: "0px 0px -60px 0px", threshold: 0.08 }
  );

  items.forEach((el) => watcher.observe(el));
}

// ---------------------------------------------------------------------------
// 4. The burger menu
// ---------------------------------------------------------------------------

function wireBurger() {
  const burger = document.getElementById("burger");
  const menu = document.getElementById("nav-menu");
  if (!burger || !menu) return;

  const setOpen = (open) => {
    burger.setAttribute("aria-expanded", String(open));
    menu.classList.toggle("is-open", open);
  };

  burger.addEventListener("click", () =>
    setOpen(burger.getAttribute("aria-expanded") !== "true")
  );

  document.addEventListener("click", (event) => {
    if (!event.target.closest(".nav")) setOpen(false);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setOpen(false);
  });
}

// ---------------------------------------------------------------------------
// 5. Two-tap confirmation for anything that can't be undone
//
// Used instead of a browser pop-up, which is jarring on a phone.
// ---------------------------------------------------------------------------

document.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-confirm]");
  if (!button) return;
  if (button.dataset.armed === "yes") return; // second tap: let it through

  event.preventDefault();

  const original = button.textContent;
  button.dataset.armed = "yes";
  button.textContent = "Tap again to confirm";

  window.setTimeout(() => {
    if (button.dataset.armed === "yes") {
      button.dataset.armed = "";
      button.textContent = original;
    }
  }, 4000);
});

// ---------------------------------------------------------------------------
// 6. Numbers count up when they come into view
// ---------------------------------------------------------------------------

function countUp(el) {
  const target = Number(el.dataset.count) || 0;

  if (reduced || target === 0) {
    el.textContent = String(target);
    return;
  }

  const duration = 1000;
  const started = performance.now();

  const step = (now) => {
    const progress = Math.min(1, (now - started) / duration);
    const eased = 1 - Math.pow(1 - progress, 3); // slows as it lands
    el.textContent = String(Math.round(target * eased));
    if (progress < 1) requestAnimationFrame(step);
  };

  requestAnimationFrame(step);
}

function wireCounters() {
  const numbers = document.querySelectorAll("[data-count]");
  if (!numbers.length) return;

  if (!("IntersectionObserver" in window)) {
    numbers.forEach(countUp);
    return;
  }

  const watcher = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      countUp(entry.target);
      watcher.unobserve(entry.target);
    });
  });

  numbers.forEach((el) => watcher.observe(el));
}

// ---------------------------------------------------------------------------
// 7. The footer book draws itself
//
// Four strokes, in the order the logo builds them: the left page, then the
// three leaves stacked to its right. Started when the footer comes into
// view so it is never missed, and never replayed.
// ---------------------------------------------------------------------------

function wireFooterBook() {
  const footer = document.querySelector(".footer");
  if (!footer) return;

  if (reduced || !("IntersectionObserver" in window)) {
    footer.classList.add("is-open");
    return;
  }

  const watcher = new IntersectionObserver(
    ([entry]) => {
      if (!entry.isIntersecting) return;
      footer.classList.add("is-open");
      watcher.disconnect();
    },
    { threshold: 0.25 }
  );
  watcher.observe(footer);
}

// ---------------------------------------------------------------------------
// 8. Toasts fade out
// ---------------------------------------------------------------------------

function wireToasts() {
  document.querySelectorAll(".toast").forEach((toast) => {
    window.setTimeout(() => {
      toast.classList.add("is-leaving");
      window.setTimeout(() => toast.remove(), 250);
    }, 3000);
  });
}

// ---------------------------------------------------------------------------

runHeroSequence();
wireNavTone();
revealOnScroll();
wireBurger();
wireCounters();
wireFooterBook();
wireToasts();
