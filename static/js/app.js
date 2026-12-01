// ---------------------------------------------------------------------------
// Small bits of behaviour used on every page.
//
// The site works completely without JavaScript — every action is a normal
// form post. This only adds two touches of polish.
// ---------------------------------------------------------------------------

// 1. Two-tap confirmation for anything that can't be undone.
//
// A button marked data-confirm="..." has to be pressed twice. This is used
// instead of a browser pop-up, which is jarring on a phone.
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

// 2. Fade the confirmation messages out after a few seconds.
document.querySelectorAll(".toast").forEach((toast) => {
  setTimeout(() => {
    toast.classList.add("is-leaving");
    setTimeout(() => toast.remove(), 250);
  }, 2800);
});
