/* Meta Pixel (dataset "TRENO", ID 757334425020200) for measuring and optimizing Meta ads.
   Kept in its own file because the Content-Security-Policy blocks inline scripts.
   app.js reports shop events through window.trenoTrack(name, params). */
(function () {
  var PIXEL_ID = '757334425020200';
  if (window.fbq) return;
  var fbq = window.fbq = function () {
    if (fbq.callMethod) fbq.callMethod.apply(fbq, arguments);
    else fbq.queue.push(arguments);
  };
  if (!window._fbq) window._fbq = fbq;
  fbq.push = fbq;
  fbq.loaded = true;
  fbq.version = '2.0';
  fbq.queue = [];
  var script = document.createElement('script');
  script.async = true;
  script.src = 'https://connect.facebook.net/en_US/fbevents.js';
  document.head.appendChild(script);

  fbq('init', PIXEL_ID);
  fbq('track', 'PageView');

  window.trenoTrack = function (name, params) {
    try { fbq('track', name, params || {}); } catch (e) { /* never break the shop */ }
  };

  // Any WhatsApp link the visitor opens counts as a contact.
  document.addEventListener('click', function (event) {
    var link = event.target.closest && event.target.closest('a[href*="wa.me/"]');
    if (link) window.trenoTrack('Contact', { content_name: 'WhatsApp' });
  }, true);
})();
