/* Liquid Glass — real refraction, not frosted blur.
   Snell's-law displacement across a squircle bezel, baked to a canvas map and
   run over the backdrop via feDisplacementMap, plus a generated specular edge
   and light chromatic aberration.
   Technique after archisvaze/liquid-glass and nikdelvin/liquid-glass.
   backdrop-filter:url() is Chromium-only; everywhere else the CSS blur stands. */
(function () {
  'use strict';

  var CFG = {
    thickness: 20,     // glass depth — how far the ray travels before exiting
    bezel: 20,         // width of the curved edge band, px
    ior: 1.44,         // index of refraction (1.5 = crown glass; 3.0 is a fisheye)
    scaleRatio: 0.9,
    blur: 1.4,
    specOpacity: 0.42,
    specSaturation: 3,
    aberration: 0.028, // fraction of scale separating the R and B passes
    radius: 28
  };

  // Squircle edge: flat in the middle, rolling off sharply at the rim.
  function surface(x) { return Math.pow(1 - Math.pow(1 - x, 4), 0.25); }

  function refractionProfile(thickness, bezel, ior, samples) {
    var eta = 1 / ior, profile = new Float64Array(samples);
    for (var i = 0; i < samples; i++) {
      var x = i / samples, y = surface(x);
      var dx = x < 1 ? 1e-4 : -1e-4;
      var deriv = (surface(x + dx) - y) / dx;
      var mag = Math.sqrt(deriv * deriv + 1);
      var nx = -deriv / mag, ny = -1 / mag;
      var k = 1 - eta * eta * (1 - ny * ny);
      if (k < 0) { profile[i] = 0; continue; }        // total internal reflection
      var sq = Math.sqrt(k);
      var rx = -(eta * ny + sq) * nx, ry = eta - (eta * ny + sq) * ny;
      profile[i] = ry === 0 ? 0 : rx * ((y * bezel + thickness) / ry);
    }
    return profile;
  }

  /* Walk the rim; write per-pixel displacement into R (x) and G (y),
     128 being "no shift". The interior stays neutral so only edges bend. */
  function displacementMap(w, h, radius, bezel, profile, maxDisp) {
    var c = document.createElement('canvas'); c.width = w; c.height = h;
    var ctx = c.getContext('2d'), img = ctx.createImageData(w, h), d = img.data;
    for (var i = 0; i < d.length; i += 4) { d[i] = 128; d[i + 1] = 128; d[i + 2] = 0; d[i + 3] = 255; }

    var r = radius, rSq = r * r, r1Sq = (r + 1) * (r + 1);
    var rBSq = Math.max(r - bezel, 0) * Math.max(r - bezel, 0);
    var wB = w - r * 2, hB = h - r * 2, S = profile.length;

    for (var y1 = 0; y1 < h; y1++) {
      for (var x1 = 0; x1 < w; x1++) {
        var x = x1 < r ? x1 - r : (x1 >= w - r ? x1 - r - wB : 0);
        var y = y1 < r ? y1 - r : (y1 >= h - r ? y1 - r - hB : 0);
        var dSq = x * x + y * y;
        if (dSq > r1Sq || dSq < rBSq) continue;
        var dist = Math.sqrt(dSq);
        if (dist === 0) continue;
        var op = dSq < rSq ? 1 : 1 - (dist - r) / ((r + 1) - r);
        if (op <= 0) continue;
        var bi = Math.min(((r - dist) / bezel * S) | 0, S - 1);
        var disp = profile[bi] || 0;
        var idx = (y1 * w + x1) * 4;
        d[idx] = (128 + (-(x / dist) * disp) / maxDisp * 127 * op + 0.5) | 0;
        d[idx + 1] = (128 + (-(y / dist) * disp) / maxDisp * 127 * op + 0.5) | 0;
      }
    }
    ctx.putImageData(img, 0, 0);
    return c.toDataURL();
  }

  /* Specular: brightest where the rim normal faces the light. */
  function specularMap(w, h, radius, bezel, angle) {
    var c = document.createElement('canvas'); c.width = w; c.height = h;
    var ctx = c.getContext('2d'), img = ctx.createImageData(w, h), d = img.data;
    var r = radius, rSq = r * r, r1Sq = (r + 1) * (r + 1);
    var rBSq = Math.max(r - bezel, 0) * Math.max(r - bezel, 0);
    var wB = w - r * 2, hB = h - r * 2;
    var lx = Math.cos(angle), ly = Math.sin(angle);

    for (var y1 = 0; y1 < h; y1++) {
      for (var x1 = 0; x1 < w; x1++) {
        var x = x1 < r ? x1 - r : (x1 >= w - r ? x1 - r - wB : 0);
        var y = y1 < r ? y1 - r : (y1 >= h - r ? y1 - r - hB : 0);
        var dSq = x * x + y * y;
        if (dSq > r1Sq || dSq < rBSq) continue;
        var dist = Math.sqrt(dSq);
        if (dist === 0) continue;
        var op = dSq < rSq ? 1 : 1 - (dist - r);
        if (op <= 0) continue;
        var fromSide = r - dist;
        var dot = Math.abs((x / dist) * lx + (-y / dist) * ly);
        var coeff = dot * Math.sqrt(Math.max(0, 1 - (1 - fromSide) * (1 - fromSide)));
        var col = (255 * coeff) | 0;
        var idx = (y1 * w + x1) * 4;
        d[idx] = col; d[idx + 1] = col; d[idx + 2] = col;
        d[idx + 3] = (col * coeff * op) | 0;
      }
    }
    ctx.putImageData(img, 0, 0);
    return c.toDataURL();
  }

  var defs, cache = {}, seq = 0;

  function filterFor(w, h, radius) {
    var key = w + 'x' + h + 'r' + radius;
    if (cache[key]) return cache[key];

    var bezel = Math.min(CFG.bezel, radius - 1, Math.min(w, h) / 2 - 1);
    if (bezel < 2) return null;

    var profile = refractionProfile(CFG.thickness, bezel, CFG.ior, 128);
    var maxDisp = 1;
    for (var i = 0; i < profile.length; i++) maxDisp = Math.max(maxDisp, Math.abs(profile[i]));
    var disp = displacementMap(w, h, radius, bezel, profile, maxDisp);
    var spec = specularMap(w, h, radius, bezel * 2.4, Math.PI / 3);
    var s = maxDisp * CFG.scaleRatio;
    var id = 'lg' + (seq++);

    /* Three displacement passes at slightly different scales, recombined by
       channel — that split is what reads as glass rather than as a smudge. */
    var a = CFG.aberration;
    defs.insertAdjacentHTML('beforeend',
      '<filter id="' + id + '" x="0%" y="0%" width="100%" height="100%" color-interpolation-filters="sRGB">' +
        '<feGaussianBlur in="SourceGraphic" stdDeviation="' + CFG.blur + '" result="src"/>' +
        '<feImage href="' + disp + '" x="0" y="0" width="' + w + '" height="' + h + '" result="map"/>' +

        '<feDisplacementMap in="src" in2="map" scale="' + (s * (1 + a)) + '" xChannelSelector="R" yChannelSelector="G" result="dR"/>' +
        '<feDisplacementMap in="src" in2="map" scale="' + s + '" xChannelSelector="R" yChannelSelector="G" result="dG"/>' +
        '<feDisplacementMap in="src" in2="map" scale="' + (s * (1 - a)) + '" xChannelSelector="R" yChannelSelector="G" result="dB"/>' +

        '<feColorMatrix in="dR" type="matrix" values="1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0" result="cR"/>' +
        '<feColorMatrix in="dG" type="matrix" values="0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0" result="cG"/>' +
        '<feColorMatrix in="dB" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0" result="cB"/>' +
        '<feComposite in="cR" in2="cG" operator="arithmetic" k2="1" k3="1" result="cRG"/>' +
        '<feComposite in="cRG" in2="cB" operator="arithmetic" k2="1" k3="1" result="displaced"/>' +

        '<feColorMatrix in="displaced" type="saturate" values="' + CFG.specSaturation + '" result="sat"/>' +
        '<feImage href="' + spec + '" x="0" y="0" width="' + w + '" height="' + h + '" result="specLayer"/>' +
        '<feComposite in="sat" in2="specLayer" operator="in" result="specMasked"/>' +
        '<feComponentTransfer in="specLayer" result="specFaded">' +
          '<feFuncA type="linear" slope="' + CFG.specOpacity + '"/>' +
        '</feComponentTransfer>' +
        '<feBlend in="specMasked" in2="displaced" mode="normal" result="lit"/>' +
        '<feBlend in="specFaded" in2="lit" mode="normal"/>' +
      '</filter>');

    cache[key] = id;
    return id;
  }

  function supported() {
    if (!window.CSS || !CSS.supports) return false;
    if (!CSS.supports('backdrop-filter', 'blur(1px)')) return false;
    var b = (navigator.userAgentData && navigator.userAgentData.brands) || [];
    var chromium = b.some(function (x) { return /Chromium/i.test(x.brand); });
    if (!chromium && !/Chrome\/\d+/.test(navigator.userAgent)) return false;
    return !/\bEdg\/|OPR\//.test(navigator.userAgent) || true;
  }

  function apply() {
    var els = document.querySelectorAll('[data-glass]');
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      var w = Math.round(el.offsetWidth), h = Math.round(el.offsetHeight);
      if (w < 8 || h < 8) continue;
      var radius = Math.round(parseFloat(getComputedStyle(el).borderTopLeftRadius)) || CFG.radius;
      var id = filterFor(w, h, Math.min(radius, Math.min(w, h) / 2 - 1));
      if (!id) continue;
      el.style.backdropFilter = 'url(#' + id + ') saturate(150%)';
      el.style.webkitBackdropFilter = 'url(#' + id + ') saturate(150%)';
      el.classList.add('refracted');
    }
  }

  function init() {
    if (!supported()) return;                 // CSS frosted-glass fallback stands
    var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('width', '0'); svg.setAttribute('height', '0');
    svg.style.cssText = 'position:absolute;width:0;height:0;overflow:hidden';
    defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
    svg.appendChild(defs); document.body.appendChild(svg);
    requestAnimationFrame(function () { requestAnimationFrame(apply); });

    var t;
    addEventListener('resize', function () {
      clearTimeout(t);
      t = setTimeout(function () { cache = {}; defs.innerHTML = ''; seq = 0; apply(); }, 180);
    });
  }

  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', init);
  else init();
})();
