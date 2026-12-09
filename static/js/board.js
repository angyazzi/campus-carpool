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

// ---------------------------------------------------------------------------
// The map view
//
// Every pinned ride as a route on one map, so you can see at a glance which
// ones actually come past your corner. Built the first time it is asked for
// and kept after that, so the page costs nothing until someone wants it.
// ---------------------------------------------------------------------------

(function () {
  const toggle = document.getElementById("view-toggle");
  const mapEl = document.getElementById("board-map");
  const list = document.getElementById("board-list");
  if (!toggle || !mapEl || !list) return;

  let map = null;

  function build() {
    const rides = JSON.parse(mapEl.dataset.rides || "[]");

    map = L.map(mapEl, { scrollWheelZoom: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
    }).addTo(map);

    const pin = (kind) =>
      L.divIcon({
        className: "",
        html: `<span class="map-pin map-pin-${kind}"></span>`,
        iconSize: [20, 20],
        iconAnchor: [10, 10],
      });

    const everything = [];

    rides.forEach((ride) => {
      const from = [ride.from_lat, ride.from_lng];
      const to = [ride.to_lat, ride.to_lng];

      const label =
        `<strong>${ride.from} → ${ride.to}</strong><br>` +
        `${ride.when} · ${ride.driver} · ${ride.seats} ` +
        `seat${ride.seats === 1 ? "" : "s"} left<br>` +
        `<a href="/ride/${ride.id}">Open this ride</a>`;

      L.polyline([from, to], {
        color: "#c9a24d",
        weight: 3,
        dashArray: "7 8",
      })
        .addTo(map)
        .bindPopup(label);

      L.marker(from, { icon: pin("start") }).addTo(map).bindPopup(label);
      L.marker(to, { icon: pin("end") }).addTo(map).bindPopup(label);

      everything.push(from, to);
    });

    if (everything.length) {
      map.fitBounds(L.latLngBounds(everything), { padding: [40, 40] });
    }
  }

  toggle.addEventListener("click", () => {
    const showingMap = mapEl.hidden === false;

    if (showingMap) {
      mapEl.hidden = true;
      list.hidden = false;
      toggle.textContent = "Map";
      return;
    }

    mapEl.hidden = false;
    list.hidden = true;
    toggle.textContent = "List";

    if (!map) build();
    // Leaflet measures the container, so it has to be visible first.
    requestAnimationFrame(() => map.invalidateSize());
  });
})();
