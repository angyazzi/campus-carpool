// ---------------------------------------------------------------------------
// Behaviour used across the site.
//
// The site works completely without JavaScript — every action is a normal
// form post, and every page renders fully on the server. Everything here is
// polish layered on top.
// ---------------------------------------------------------------------------

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------------------------------------------------------------------------
// 1. The burger menu
// ---------------------------------------------------------------------------

const burger = document.getElementById("burger");
const navMenu = document.getElementById("nav-menu");

if (burger && navMenu) {
  const setOpen = (open) => {
    burger.setAttribute("aria-expanded", String(open));
    navMenu.classList.toggle("is-open", open);
  };

  burger.addEventListener("click", () => {
    setOpen(burger.getAttribute("aria-expanded") !== "true");
  });

  // Tapping anywhere else, or pressing Escape, closes it.
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".nav")) setOpen(false);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setOpen(false);
  });
}

// ---------------------------------------------------------------------------
// 2. Two-tap confirmation for anything that can't be undone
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

  // Change your mind by waiting: the button goes back to normal.
  setTimeout(() => {
    if (button.dataset.armed === "yes") {
      button.dataset.armed = "";
      button.textContent = original;
    }
  }, 4000);
});

// ---------------------------------------------------------------------------
// 3. Cards arrive as you scroll to them
// ---------------------------------------------------------------------------

const revealables = document.querySelectorAll(".reveal");

if (revealables.length && !reducedMotion && "IntersectionObserver" in window) {
  const watcher = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("is-visible");
        watcher.unobserve(entry.target); // only ever animate in once
      });
    },
    { rootMargin: "0px 0px -40px 0px" }
  );
  revealables.forEach((el) => watcher.observe(el));
} else {
  // No observer, or the student prefers less motion: just show them.
  revealables.forEach((el) => el.classList.add("is-visible"));
}

// ---------------------------------------------------------------------------
// 4. The hero numbers count up
//
// These are real counts from the database, rendered into data-count.
// ---------------------------------------------------------------------------

document.querySelectorAll(".stat-num[data-count]").forEach((el) => {
  const target = Number(el.dataset.count) || 0;

  if (reducedMotion || target === 0) {
    el.textContent = String(target);
    return;
  }

  const duration = 900;
  const started = performance.now();

  const step = (now) => {
    const progress = Math.min(1, (now - started) / duration);
    // Ease out, so it slows as it lands on the real number.
    const eased = 1 - Math.pow(1 - progress, 3);
    el.textContent = String(Math.round(target * eased));
    if (progress < 1) requestAnimationFrame(step);
  };

  requestAnimationFrame(step);
});

// ---------------------------------------------------------------------------
// 5. Fade the confirmation messages out
// ---------------------------------------------------------------------------

document.querySelectorAll(".toast").forEach((toast) => {
  setTimeout(() => {
    toast.classList.add("is-leaving");
    setTimeout(() => toast.remove(), 250);
  }, 2800);
});
