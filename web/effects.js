/* effects.js — vanilla ports of ReactBits effects for the Zara orb UI.
   ClickSpark · TargetCursor · Antigravity · GooeyNav · ProfileCard · Strands
   (GradualBlur is pure CSS in effects.css). Each init is guarded so one
   failing effect never breaks the others. */
(function () {
  'use strict';
  const $ = s => document.querySelector(s);
  const accent = () => getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#FFB454';
  const hexToRgb = h => { h = h.replace('#', ''); if (h.length === 3) h = h.split('').map(c => c + c).join('');
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)]; };

  /* ── ClickSpark ───────────────────────────────────────────────────────── */
  function initClickSpark() {
    const cv = document.createElement('canvas');
    cv.id = 'fx-clickspark';
    Object.assign(cv.style, { position: 'fixed', inset: '0', width: '100%', height: '100%',
      pointerEvents: 'none', zIndex: 9998 });
    document.body.appendChild(cv);
    const ctx = cv.getContext('2d');
    const dpr = devicePixelRatio || 1;
    const size = () => { cv.width = innerWidth * dpr; cv.height = innerHeight * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); };
    size(); addEventListener('resize', size);
    let sparks = [], running = false;
    const R = 22, LEN = 12, N = 10, DUR = 420;
    function kick() { if (!running) { running = true; requestAnimationFrame(draw); } }
    addEventListener('click', e => {
      const now = performance.now(), col = accent();
      for (let i = 0; i < N; i++) sparks.push({ x: e.clientX, y: e.clientY, a: (2 * Math.PI * i) / N, t0: now, col });
      kick();   // only spin up the render loop when there's actually a spark to draw
    });
    function draw(now) {
      ctx.clearRect(0, 0, innerWidth, innerHeight);
      sparks = sparks.filter(s => {
        const p = (now - s.t0) / DUR; if (p >= 1) return false;
        const e = p * (2 - p), dist = e * R, ll = LEN * (1 - e);
        ctx.strokeStyle = s.col; ctx.lineWidth = 2; ctx.globalAlpha = 1 - e;
        ctx.beginPath();
        ctx.moveTo(s.x + dist * Math.cos(s.a), s.y + dist * Math.sin(s.a));
        ctx.lineTo(s.x + (dist + ll) * Math.cos(s.a), s.y + (dist + ll) * Math.sin(s.a));
        ctx.stroke(); return true;
      });
      ctx.globalAlpha = 1;
      if (sparks.length) requestAnimationFrame(draw);
      else running = false;   // idle: stop redrawing until the next click
    }
  }

  /* ── Antigravity (background particle field that swirls around cursor) ──── */
  function initAntigravity() {
    const cv = document.createElement('canvas'); cv.id = 'fx-antigravity';
    Object.assign(cv.style, { position: 'fixed', inset: '0', width: '100%', height: '100%',
      pointerEvents: 'none', zIndex: 0, opacity: '0.55' });
    document.body.appendChild(cv);
    const ctx = cv.getContext('2d'); const dpr = devicePixelRatio || 1;
    let W, H; const size = () => { W = innerWidth; H = innerHeight; cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); };
    size(); addEventListener('resize', size);
    const N = 240, RING = 120, MAG = 170;
    const P = Array.from({ length: N }, () => ({
      hx: Math.random() * innerWidth, hy: Math.random() * innerHeight,
      x: Math.random() * innerWidth, y: Math.random() * innerHeight,
      t: Math.random() * 100, sp: 0.4 + Math.random() * 0.8, off: (Math.random() - 0.5) * 2 }));
    let mx = innerWidth / 2, my = innerHeight / 2, vmx = mx, vmy = my, lastMove = 0;
    addEventListener('mousemove', e => { mx = e.clientX; my = e.clientY; lastMove = performance.now(); });
    (function draw(now) {
      // gentle auto-orbit when idle
      if (now - lastMove > 2000) { const t = now * 0.0005; mx = innerWidth / 2 + Math.cos(t) * innerWidth / 5; my = innerHeight / 2 + Math.sin(t * 1.7) * innerHeight / 5; }
      vmx += (mx - vmx) * 0.06; vmy += (my - vmy) * 0.06;
      ctx.clearRect(0, 0, W, H);
      const [r, g, b] = hexToRgb(accent());
      for (const p of P) {
        p.t += p.sp * 0.03;
        const dx = p.hx - vmx, dy = p.hy - vmy, dist = Math.hypot(dx, dy);
        let txp = p.hx, typ = p.hy;
        if (dist < MAG) {
          const ang = Math.atan2(dy, dx);
          const wave = Math.sin(p.t + ang) * 14;
          const rr = RING + wave + p.off * 8;
          txp = vmx + rr * Math.cos(ang); typ = vmy + rr * Math.sin(ang);
        }
        p.x += (txp - p.x) * 0.08; p.y += (typ - p.y) * 0.08;
        const near = Math.max(0, 1 - Math.abs(Math.hypot(p.x - vmx, p.y - vmy) - RING) / 80);
        ctx.fillStyle = `rgba(${r},${g},${b},${0.12 + near * 0.6})`;
        ctx.beginPath(); ctx.arc(p.x, p.y, 1.2 + near * 1.8, 0, 7); ctx.fill();
      }
      requestAnimationFrame(draw);
    })(performance.now());
  }

  /* ── Strands (WebGL2 fragment-shader port — replaces the orb) ──────────── */
  const STRAND_VERT = `#version 300 es
in vec2 position; void main(){ gl_Position = vec4(position,0.0,1.0); }`;
  const STRAND_FRAG = `#version 300 es
precision highp float;
uniform float uTime; uniform vec2 uResolution; uniform vec3 uColors[8];
uniform int uColorCount; uniform int uStrandCount; uniform float uSpeed;
uniform float uAmplitude; uniform float uWaviness; uniform float uThickness;
uniform float uGlow; uniform float uTaper; uniform float uSpread; uniform float uHueShift;
uniform float uIntensity; uniform float uOpacity; uniform float uScale; uniform float uSaturation;
out vec4 fragColor; const float PI=3.14159265;
vec3 samplePalette(float t){ t=fract(t); float s=t*float(uColorCount); int i=int(floor(s));
  float bl=fract(s); int n=i+1; if(n>=uColorCount) n=0; return mix(uColors[i],uColors[n],bl); }
void main(){
  vec2 uv=(gl_FragCoord.xy-0.5*uResolution)/uResolution.y; uv/=max(uScale,0.0001);
  float e=0.06+uIntensity*0.94; float env=pow(max(cos(uv.x*PI*1.3),0.0),uTaper);
  vec3 col=vec3(0.0);
  for(int i=0;i<12;i++){ if(i>=uStrandCount) break;
    float fi=float(i); float ph=fi*1.7*uSpread; float freq=(2.0+fi*0.35)*uWaviness; float spd=1.4+fi*1.2;
    float tt=uTime*uSpeed;
    float w=sin(uv.x*freq+tt*spd+ph)*0.60 + sin(uv.x*freq*1.1-tt*spd*0.7+ph*1.7)*0.40
          + sin(uv.x*freq*2.3+tt*spd*0.5+ph)*0.18;
    float amp=(0.1+0.02*e)*env*uAmplitude;
    // fan each strand into its own vertical lane; lanes converge at the tapered ends
    float spread=(fi/float(max(uStrandCount-1,1))-0.5)*0.26*env;
    float y=spread + w*amp;
    float d=abs(uv.y-y); float thick=(0.001+0.05*e)*(0.35+env)*uThickness;
    float gg=thick/(d+thick*0.45); gg=gg*gg;
    float h=fi/float(uStrandCount)+uv.x*0.30+uTime*0.04+uHueShift;
    col+=samplePalette(h)*gg*env; }
  col*=0.45+0.7*e; col=1.0-exp(-col*uGlow);
  // soft falloff so the glow fades to transparent before the (square) canvas edge
  col*=smoothstep(0.48,0.18,abs(uv.y));
  float gray=dot(col,vec3(0.2126,0.7152,0.0722)); col=max(mix(vec3(gray),col,uSaturation),0.0);
  float lum=max(max(col.r,col.g),col.b); float alpha=clamp(lum,0.0,1.0)*uOpacity;
  fragColor=vec4(col*uOpacity,alpha); }`;

  // state → strand palette + motion
  const STRAND_STATES = {
    idle:      { cols: ['#FFB454', '#FF8A3D', '#FFD27D', '#FFA94D'], speed: 0.32, count: 6, glow: 2.1 },
    listening: { cols: ['#B292FF', '#8B7BFF', '#C9B8FF', '#7C6BFF'], speed: 0.9,  count: 7, glow: 2.4 },
    talking:   { cols: ['#3DD8F5', '#46D9FF', '#7CE7FF', '#2BC0E4'], speed: 0.65, count: 7, glow: 2.5 },
    thinking:  { cols: ['#D07BFF', '#B292FF', '#8B7BFF', '#E59CFF'], speed: 0.55, count: 7, glow: 2.4 },
    error:     { cols: ['#FF6B7D', '#FF4242', '#FF9FB0'],            speed: 0.75, count: 5, glow: 2.3 },
    paused:    { cols: ['#5B5B72', '#43435A', '#6E6E88'],           speed: 0.07, count: 4, glow: 1.7 },
  };

  function initStrands(canvas, getState) {
    const gl = canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: true });
    if (!gl) return null;
    const compile = (t, s) => { const sh = gl.createShader(t); gl.shaderSource(sh, s); gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) { console.warn('strands shader', gl.getShaderInfoLog(sh)); } return sh; };
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, STRAND_VERT));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, STRAND_FRAG));
    gl.linkProgram(prog); gl.useProgram(prog);
    const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const pos = gl.getAttribLocation(prog, 'position');
    gl.enableVertexAttribArray(pos); gl.vertexAttribPointer(pos, 2, gl.FLOAT, false, 0, 0);
    gl.clearColor(0, 0, 0, 0); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    const U = n => gl.getUniformLocation(prog, n);
    const u = { time: U('uTime'), res: U('uResolution'), colors: U('uColors'), cc: U('uColorCount'),
      sc: U('uStrandCount'), speed: U('uSpeed'), amp: U('uAmplitude'), wav: U('uWaviness'),
      thick: U('uThickness'), glow: U('uGlow'), taper: U('uTaper'), spread: U('uSpread'),
      hue: U('uHueShift'), inten: U('uIntensity'), op: U('uOpacity'), scale: U('uScale'), sat: U('uSaturation') };
    gl.uniform1f(u.amp, 0.6); gl.uniform1f(u.wav, 1.6); gl.uniform1f(u.thick, 0.5);
    gl.uniform1f(u.taper, 2.0); gl.uniform1f(u.spread, 1.25); gl.uniform1f(u.hue, 0);
    gl.uniform1f(u.inten, 0.55); gl.uniform1f(u.op, 1); gl.uniform1f(u.scale, 1.15); gl.uniform1f(u.sat, 1.6);
    function size() { const r = canvas.getBoundingClientRect(); const dpr = Math.min(devicePixelRatio || 1, 2);
      const w = Math.max(2, r.width * dpr), h = Math.max(2, r.height * dpr);
      canvas.width = w; canvas.height = h; gl.viewport(0, 0, w, h); gl.uniform2f(u.res, w, h); }
    size(); addEventListener('resize', size);
    let cur = '', tStart = performance.now();
    function setState(name) {
      const s = STRAND_STATES[name] || STRAND_STATES.idle; cur = name;
      const flat = new Float32Array(24);
      for (let i = 0; i < 8; i++) { const hex = s.cols[i] || s.cols[s.cols.length - 1]; const [r, g, b] = hexToRgb(hex);
        flat[i * 3] = r / 255; flat[i * 3 + 1] = g / 255; flat[i * 3 + 2] = b / 255; }
      gl.useProgram(prog); gl.uniform3fv(u.colors, flat);
      gl.uniform1i(u.cc, Math.min(s.cols.length, 8)); gl.uniform1i(u.sc, s.count);
      gl.uniform1f(u.speed, s.speed); gl.uniform1f(u.glow, s.glow);
    }
    setState('idle');
    (function frame(now) { if (getState) { const st = getState(); if (st !== cur) setState(st); }
      gl.useProgram(prog); gl.uniform1f(u.time, (now - tStart) * 0.001);
      // keep canvas backing size in sync when the element resizes
      const r = canvas.getBoundingClientRect(); const dpr = Math.min(devicePixelRatio || 1, 2);
      if (Math.abs(canvas.width - r.width * dpr) > 2 || Math.abs(canvas.height - r.height * dpr) > 2) size();
      gl.clear(gl.COLOR_BUFFER_BIT); gl.drawArrays(gl.TRIANGLES, 0, 3); requestAnimationFrame(frame); })(performance.now());
    return { setState };
  }

  /* ── GooeyNav (enhance the existing .tabs with a sliding gooey pill) ────── */
  function initGooeyNav() {
    const tabs = $('.tabs'); if (!tabs) return;
    tabs.classList.add('gooey');
    const pill = document.createElement('span'); pill.className = 'gooey-pill'; tabs.appendChild(pill);
    function move(el, burst) {
      if (!el) return; const r = el.getBoundingClientRect(), pr = tabs.getBoundingClientRect();
      pill.style.width = r.width + 'px'; pill.style.height = r.height + 'px';
      pill.style.transform = `translate(${r.left - pr.left}px,${r.top - pr.top}px)`;
      if (burst) {
        for (let i = 0; i < 10; i++) { const d = document.createElement('span'); d.className = 'gooey-particle';
          const a = (Math.PI * 2 * i) / 10, dist = 18 + Math.random() * 16;
          d.style.setProperty('--ex', Math.cos(a) * dist + 'px'); d.style.setProperty('--ey', Math.sin(a) * dist + 'px');
          d.style.left = (r.left - pr.left + r.width / 2) + 'px'; d.style.top = (r.top - pr.top + r.height / 2) + 'px';
          tabs.appendChild(d); setTimeout(() => d.remove(), 700); }
      }
    }
    tabs.addEventListener('click', e => { const b = e.target.closest('.tab'); if (b) move(b, true); });
    const obs = new ResizeObserver(() => move(tabs.querySelector('.tab.on'), false));
    obs.observe(tabs);
    requestAnimationFrame(() => move(tabs.querySelector('.tab.on'), false));
    window.__gooeyMove = () => move(tabs.querySelector('.tab.on'), false);
  }

  /* ── ProfileCard (3D tilt holographic card — opens from the brand) ─────── */
  function initProfileCard() {
    const brand = $('.brand'); if (!brand) return;
    brand.style.cursor = 'pointer'; brand.title = 'Zara — profile';
    const overlay = document.createElement('div'); overlay.id = 'fx-pc-overlay';
    overlay.innerHTML =
      '<div class="fx-pc"><div class="fx-pc-shine"></div><div class="fx-pc-glare"></div>' +
      '<img class="fx-pc-av" src="/web/zara-logo.png" alt="Zara"/>' +
      '<div class="fx-pc-name">Zara</div>' +
      '<div class="fx-pc-title">personal AI companion</div>' +
      '<div class="fx-pc-meta"><span>Kokoro voice</span><span id="fx-pc-skills">97 skills</span><span>local-first</span></div>' +
      '<button class="fx-pc-btn" id="fx-pc-close">close</button></div>';
    document.body.appendChild(overlay);
    const card = overlay.querySelector('.fx-pc');
    const open = () => { overlay.classList.add('open');
      const n = ($('#skill-count') || {}).textContent; if (n) overlay.querySelector('#fx-pc-skills').textContent = n + ' skills'; };
    const close = () => overlay.classList.remove('open');
    brand.addEventListener('click', open);
    overlay.addEventListener('click', e => { if (e.target === overlay) close(); });
    overlay.querySelector('#fx-pc-close').addEventListener('click', close);
    card.addEventListener('mousemove', e => { const r = card.getBoundingClientRect();
      const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height;
      card.style.transform = `rotateY(${(px - 0.5) * 22}deg) rotateX(${-(py - 0.5) * 22}deg)`;
      card.style.setProperty('--mx', px * 100 + '%'); card.style.setProperty('--my', py * 100 + '%'); });
    card.addEventListener('mouseleave', () => { card.style.transform = 'rotateY(0) rotateX(0)'; });
  }

  /* ── GradualBlur (progressive blur strip at the bottom) ────────────────── */
  function initGradualBlur() {
    const d = document.createElement('div'); d.id = 'fx-gradual-blur'; document.body.appendChild(d);
  }

  /* ── boot ─────────────────────────────────────────────────────────────── */
  function boot() {
    // Antigravity (a full-screen 240-particle field redrawn every frame) was the
    // biggest always-on cost and made the rest of the app laggy — disabled. Add
    // ['antigravity', initAntigravity] back to this list to re-enable it.
    [['clickSpark', initClickSpark],
     ['gooeyNav', initGooeyNav], ['profileCard', initProfileCard]].forEach(([n, fn]) => {
      try { fn(); } catch (e) { console.warn('fx ' + n, e); } });
  }
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', boot); else boot();
  window.ZaraFX = { initStrands };
})();
