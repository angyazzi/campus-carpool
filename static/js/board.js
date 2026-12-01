// ---------------------------------------------------------------------------
// Keeps the board up to date while it's open.
//
// Every few seconds the page asks /api/rides for the current seat counts.
// If a driver accepts somebody while you're looking at the board, the seats
// and the status badge change in front of you — no refresh needed.
//
// If this script never runs, the board is still correct; it just shows the
// numbers as they were when the page loaded.
// ---------------------------------------------------------------------------

const REFRESH_MS = 8000;

async function refreshSeats() {
  // Don't poll a tab nobody is looking at.
  if (document.hidden) return;

  let rides;
  try {
    const response = await fetch("/api/rides", { headers: { Accept: "application/json" } });
    if (!response.ok) return;
    rides = await response.json();
  } catch {
    return; // offline or server restarting — try again next time
  }

  const seen = new Set();

  for (const ride of rides) {
    seen.add(ride.id);
    updateCard(ride);
  }

  // A ride that is no longer in the list has departed or been cancelled,
  // so it drops off the board.
  document.querySelectorAll("[data-ride-card]").forEach((card) => {
    if (!seen.has(Number(card.dataset.rideCard))) card.remove();
  });
}

function updateCard(ride) {
  const seats = document.querySelector(`.seats[data-ride="${ride.id}"]`);
  if (!seats) return;

  // Did somebody just get a seat while we were looking at the board?
  const previous = seats.dataset.taken;
  const changed = previous !== undefined && previous !== String(ride.seats_taken);
  seats.dataset.taken = String(ride.seats_taken);

  // Redraw the pips: filled ones are seats already given away.
  const pips = seats.querySelector(".pips");
  if (pips) {
    let markup = "";
    for (let i = 0; i < ride.seats_total; i++) {
      markup += `<i class="pip${i < ride.seats_taken ? " pip-taken" : ""}"></i>`;
    }
    pips.innerHTML = markup;
  }

  // Give the pips a pulse so the change is noticed, not just rendered.
  if (changed) {
    seats.classList.add("just-changed");
    setTimeout(() => seats.classList.remove("just-changed"), 600);
  }

  const text = seats.querySelector(".seats-text");
  if (text) {
    const word = ride.seats_total === 1 ? "seat" : "seats";
    text.textContent = `${ride.seats_left} of ${ride.seats_total} ${word} left`;
  }

  // And the status badge next to them.
  const card = document.querySelector(`[data-ride-card="${ride.id}"]`);
  const badge = card && card.querySelector(".badge");
  if (badge && !badge.classList.contains(`badge-${ride.state}`)) {
    badge.className = `badge badge-${ride.state}`;
    badge.textContent = ride.state.charAt(0).toUpperCase() + ride.state.slice(1);
  }
}

setInterval(refreshSeats, REFRESH_MS);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refreshSeats();
});
