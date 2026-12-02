// ---------------------------------------------------------------------------
// Maps, built on Leaflet with OpenStreetMap tiles.
//
// No API key and no billing account — the tiles are free and public, so this
// keeps working without anyone topping anything up.
//
// Two jobs:
//   1. the "post a ride" form, where the driver drops two pins
//   2. the ride page, which draws the route and follows a live driver
// ---------------------------------------------------------------------------

const LEBANON = [33.92, 35.68]; // roughly between the two campuses
const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const CREDIT =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';

/** A round pin in the site's colours, rather than Leaflet's default marker
    image — which would need extra files served from somewhere. */
function pin(kind) {
  return L.divIcon({
    className: "",
    html: `<span class="map-pin map-pin-${kind}"></span>`,
    iconSize: [20, 20],
    iconAnchor: [10, 10],
  });
}

function baseMap(el, options = {}) {
  const map = L.map(el, {
    scrollWheelZoom: false, // so the page still scrolls over the map
    ...options,
  });
  L.tileLayer(TILES, { attribution: CREDIT, maxZoom: 19 }).addTo(map);
  return map;
}

// ---------------------------------------------------------------------------
// 1. Picking the two ends of a ride
// ---------------------------------------------------------------------------

function initPicker(el) {
  const fields = {
    fromLat: document.getElementById("from_lat"),
    fromLng: document.getElementById("from_lng"),
    toLat: document.getElementById("to_lat"),
    toLng: document.getElementById("to_lng"),
  };
  const status = document.getElementById("map-status");
  const clearBtn = document.getElementById("map-clear");

  const map = baseMap(el).setView(LEBANON, 10);

  let start = null;
  let end = null;
  let line = null;

  // If the form came back with an error, the pins the driver already chose
  // are still in the hidden fields — put them back on the map.
  const saved = {
    fromLat: parseFloat(fields.fromLat.value),
    fromLng: parseFloat(fields.fromLng.value),
    toLat: parseFloat(fields.toLat.value),
    toLng: parseFloat(fields.toLng.value),
  };

  function redraw() {
    if (line) {
      line.remove();
      line = null;
    }
    if (start && end) {
      line = L.polyline([start.getLatLng(), end.getLatLng()], {
        color: "#c9a24d",
        weight: 3,
        dashArray: "7 8",
      }).addTo(map);
      map.fitBounds(line.getBounds(), { padding: [40, 40] });
    }
    say();
  }

  function say() {
    if (!status) return;
    if (!start) status.textContent = "Tap the map where you set off from.";
    else if (!end) status.textContent = "Now tap where the ride ends.";
    else status.textContent = "Both pins set. Drag either one to adjust.";
    status.classList.toggle("is-done", Boolean(start && end));
  }

  function place(kind, latlng) {
    const marker = L.marker(latlng, { icon: pin(kind), draggable: true }).addTo(map);
    marker.on("dragend", () => {
      write();
      redraw();
    });
    return marker;
  }

  function write() {
    fields.fromLat.value = start ? start.getLatLng().lat.toFixed(6) : "";
    fields.fromLng.value = start ? start.getLatLng().lng.toFixed(6) : "";
    fields.toLat.value = end ? end.getLatLng().lat.toFixed(6) : "";
    fields.toLng.value = end ? end.getLatLng().lng.toFixed(6) : "";
  }

  map.on("click", (event) => {
    if (!start) start = place("start", event.latlng);
    else if (!end) end = place("end", event.latlng);
    else return; // both placed — drag them instead
    write();
    redraw();
  });

  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      if (start) start.remove();
      if (end) end.remove();
      start = end = null;
      write();
      redraw();
      map.setView(LEBANON, 10);
    });
  }

  // Campus shortcut buttons drop the destination pin for you.
  document.querySelectorAll("[data-campus-lat]").forEach((button) => {
    button.addEventListener("click", () => {
      const latlng = L.latLng(
        Number(button.dataset.campusLat),
        Number(button.dataset.campusLng)
      );
      if (end) end.remove();
      end = place("end", latlng);
      write();
      redraw();
    });
  });

  if (!Number.isNaN(saved.fromLat) && !Number.isNaN(saved.fromLng)) {
    start = place("start", L.latLng(saved.fromLat, saved.fromLng));
  }
  if (!Number.isNaN(saved.toLat) && !Number.isNaN(saved.toLng)) {
    end = place("end", L.latLng(saved.toLat, saved.toLng));
  }
  redraw();
}

// ---------------------------------------------------------------------------
// 2. The ride map, and following a driver who is sharing
// ---------------------------------------------------------------------------

function initRideMap(el) {
  const data = el.dataset;
  const from = [Number(data.fromLat), Number(data.fromLng)];
  const to = [Number(data.toLat), Number(data.toLng)];

  const map = baseMap(el);

  L.marker(from, { icon: pin("start") })
    .addTo(map)
    .bindPopup(data.fromName || "Pick-up");
  L.marker(to, { icon: pin("end") })
    .addTo(map)
    .bindPopup(data.toName || "Destination");

  const route = L.polyline([from, to], {
    color: "#c9a24d",
    weight: 3,
    dashArray: "7 8",
  }).addTo(map);

  map.fitBounds(route.getBounds(), { padding: [40, 40] });

  // --- live driver -------------------------------------------------------

  const liveUrl = data.liveUrl;
  if (!liveUrl) return;

  const banner = document.getElementById("live-banner");
  let carMarker = null;

  async function poll() {
    let info;
    try {
      const response = await fetch(liveUrl, {
        headers: { Accept: "application/json" },
      });
      if (!response.ok) return;
      info = await response.json();
    } catch {
      return; // offline, or the server is restarting
    }

    if (!info.live) {
      if (carMarker) {
        carMarker.remove();
        carMarker = null;
      }
      if (banner) banner.hidden = true;
      return;
    }

    const where = [info.lat, info.lng];
    if (carMarker) {
      carMarker.setLatLng(where);
    } else {
      carMarker = L.marker(where, { icon: pin("car") })
        .addTo(map)
        .bindPopup("The driver, right now");
    }

    if (banner) {
      banner.hidden = false;
      const when = banner.querySelector("[data-live-age]");
      if (when) {
        when.textContent =
          info.age < 15 ? "just now" : `${info.age} seconds ago`;
      }
    }
  }

  poll();
  window.setInterval(poll, 10000);
}

// ---------------------------------------------------------------------------
// 3. A driver broadcasting their position
// ---------------------------------------------------------------------------

function initBroadcast(config) {
  if (!("geolocation" in navigator)) return;

  const note = document.getElementById("broadcast-note");

  function send(position) {
    fetch(config.pingUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        // Same token the forms use, sent as a header because this is JSON.
        "X-CSRF-Token": config.csrfToken,
      },
      body: JSON.stringify({
        lat: position.coords.latitude,
        lng: position.coords.longitude,
      }),
    }).catch(() => {
      /* a missed ping is harmless — the next one is seconds away */
    });

    if (note) note.textContent = "Sharing your position with the board.";
  }

  function failed(error) {
    if (!note) return;
    note.textContent =
      error.code === error.PERMISSION_DENIED
        ? "Location is blocked in your browser, so nothing is being shared."
        : "Can't read your location right now.";
  }

  // watchPosition fires whenever the device moves, which is kinder on the
  // battery than asking on a timer.
  navigator.geolocation.watchPosition(send, failed, {
    enableHighAccuracy: true,
    maximumAge: 8000,
    timeout: 20000,
  });
}

// ---------------------------------------------------------------------------

window.CarpoolMaps = { initPicker, initRideMap, initBroadcast };

document.addEventListener("DOMContentLoaded", () => {
  const picker = document.getElementById("pick-map");
  if (picker) initPicker(picker);

  const rideMap = document.getElementById("ride-map");
  if (rideMap) initRideMap(rideMap);

  const broadcast = document.getElementById("broadcast");
  if (broadcast) {
    initBroadcast({
      pingUrl: broadcast.dataset.pingUrl,
      csrfToken: broadcast.dataset.csrf,
    });
  }
});
