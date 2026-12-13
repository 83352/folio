// Day/night by Hyderabad sunrise and sunset. ?theme=day|night forces a theme for this tab.
(function () {
  "use strict";
  var LAT = 17.385, LON = 78.487, rad = Math.PI / 180;
  function sun(date) {
    // NOAA approximation; returns [sunrise, sunset] as Date for the given UTC day.
    var day = Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate());
    var n = Math.floor((day - Date.UTC(date.getUTCFullYear(), 0, 0)) / 864e5);
    var g = (2 * Math.PI / 365) * (n - 1);
    var eq = 229.18 * (0.000075 + 0.001868 * Math.cos(g) - 0.032077 * Math.sin(g) -
      0.014615 * Math.cos(2 * g) - 0.040849 * Math.sin(2 * g));
    var decl = 0.006918 - 0.399912 * Math.cos(g) + 0.070257 * Math.sin(g) -
      0.006758 * Math.cos(2 * g) + 0.000907 * Math.sin(2 * g) -
      0.002697 * Math.cos(3 * g) + 0.00148 * Math.sin(3 * g);
    var ha = Math.acos(Math.cos(90.833 * rad) / (Math.cos(LAT * rad) * Math.cos(decl)) -
      Math.tan(LAT * rad) * Math.tan(decl)) / rad;
    var noon = 720 - 4 * LON - eq;
    return [new Date(day + (noon - 4 * ha) * 6e4), new Date(day + (noon + 4 * ha) * 6e4)];
  }
  var forced = new URLSearchParams(location.search).get("theme");
  if (forced === "day" || forced === "night") sessionStorage.setItem("folio-theme", forced);
  function apply() {
    var pick = sessionStorage.getItem("folio-theme");
    if (pick !== "day" && pick !== "night") {
      var now = new Date(), t = sun(now);
      pick = now >= t[0] && now < t[1] ? "day" : "night";
    }
    var root = document.documentElement;
    root.dataset.theme = pick;
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = pick === "day" ? "#f6f4ee" : "#131514";
  }
  apply();
  setInterval(apply, 5 * 60 * 1000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) apply(); });
})();
