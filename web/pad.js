// Virtual Xbox pad injected into the Remote Play page.
// Three sources are merged: keyboard (user), a real controller paired to the
// Mac (user), and the bot. Bot input expires on its own (dead-man switch), so
// a crashed bot can never leave a stick held down.
(() => {
  if (window.__wk) return;
  const realGet = navigator.getGamepads.bind(navigator);
  const N = 17;
  const B = {A:0,B:1,X:2,Y:3,LB:4,RB:5,LT:6,RT:7,VIEW:8,MENU:9,LS:10,RS:11,UP:12,DOWN:13,LEFT:14,RIGHT:15,HOME:16};
  const KEYS = {Space:B.A,KeyL:B.B,KeyJ:B.X,KeyK:B.Y,KeyU:B.LB,KeyO:B.RB,KeyQ:B.LT,KeyE:B.RT,Tab:B.VIEW,Enter:B.MENU,
    KeyF:B.LS,KeyR:B.RS,Digit1:B.UP,Digit2:B.DOWN,Digit3:B.LEFT,Digit4:B.RIGHT};
  const AXES = {KeyW:[1,-1],KeyS:[1,1],KeyA:[0,-1],KeyD:[0,1],ArrowUp:[3,-1],ArrowDown:[3,1],ArrowLeft:[2,-1],ArrowRight:[2,1]};
  const held = new Set();
  const bot = {buttons:new Array(N).fill(0), axes:[0,0,0,0], until:0};
  const wk = window.__wk = {version:1, polls:0, lastPoll:0, stop:false, userKeys:true, B};

  const user = () => {
    const buttons = new Array(N).fill(0), axes = [0,0,0,0];
    for (const c of held) {
      if (c in KEYS) buttons[KEYS[c]] = 1;
      if (c in AXES) axes[AXES[c][0]] += AXES[c][1];
    }
    for (const g of realGet()) {
      if (!g || !g.connected || g.mapping !== 'standard') continue;
      g.buttons.forEach((b,i) => { if (i < N && b.value > buttons[i]) buttons[i] = b.value; });
      g.axes.forEach((a,i) => { if (i < 4 && Math.abs(a) > 0.12 && Math.abs(a) > Math.abs(axes[i])) axes[i] = a; });
    }
    return {buttons, axes};
  };
  wk.user = user;

  const merged = () => {
    const u = user();
    if (performance.now() < bot.until && !wk.stop) {
      bot.buttons.forEach((v,i) => { if (v > u.buttons[i]) u.buttons[i] = v; });
      bot.axes.forEach((v,i) => { if (Math.abs(v) > Math.abs(u.axes[i])) u.axes[i] = v; });
    }
    return u;
  };
  wk.merged = merged;

  const proto = window.Gamepad ? Gamepad.prototype : Object.prototype;
  const pad = () => {
    const s = merged(), p = Object.create(proto);
    const def = {id:'Xbox 360 Controller (XInput STANDARD GAMEPAD)', index:0, connected:true, mapping:'standard',
      timestamp:performance.now(), axes:s.axes.map(a => Math.max(-1, Math.min(1, a))),
      buttons:s.buttons.map(v => ({pressed:v > 0.1, touched:v > 0, value:v})), vibrationActuator:null, hapticActuators:[]};
    for (const k in def) Object.defineProperty(p, k, {value:def[k], enumerable:true});
    return p;
  };
  navigator.getGamepads = () => { wk.polls++; wk.lastPoll = performance.now(); return [pad(), null, null, null]; };
  wk.announce = () => {
    const e = new Event('gamepadconnected');
    Object.defineProperty(e, 'gamepad', {value: pad()});
    window.dispatchEvent(e);
  };

  // Bot side: state is valid for ttl ms only.
  wk.set = (buttons, axes, ttl) => {
    bot.buttons = new Array(N).fill(0);
    for (const k in buttons) bot.buttons[B[k]] = buttons[k];
    bot.axes = axes; bot.until = performance.now() + ttl;
  };
  wk.release = () => { bot.until = 0; held.clear(); };

  const onKey = (e, down) => {
    if (!e.isTrusted) return;
    if (e.code === 'Escape' && down) { wk.stop = true; wk.release(); return; }
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const t = e.target;
    if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) return;
    if (!wk.userKeys || !wk.video()) return;
    if (!(e.code in KEYS) && !(e.code in AXES)) return;
    down ? held.add(e.code) : held.delete(e.code);
    e.preventDefault(); e.stopImmediatePropagation();
  };
  window.addEventListener('keydown', e => onKey(e, true), true);
  window.addEventListener('keyup', e => onKey(e, false), true);
  window.addEventListener('blur', () => held.clear(), true);

  // Video side.
  let vid = null;
  wk.video = () => {
    if (vid && vid.isConnected && vid.videoWidth) return vid;
    vid = [...document.querySelectorAll('video')].filter(v => v.videoWidth).sort((a,b) => b.videoWidth - a.videoWidth)[0] || null;
    return vid;
  };
  const cv = document.createElement('canvas'), cx = cv.getContext('2d', {alpha:false, willReadFrequently:false});
  const shot = (v, w, h, r, q) => {
    cv.width = w; cv.height = h;
    const [x,y,rw,rh] = r || [0,0,1,1];
    cx.drawImage(v, x*v.videoWidth, y*v.videoHeight, rw*v.videoWidth, rh*v.videoHeight, 0, 0, w, h);
    return new Promise(ok => cv.toBlob(b => { const f = new FileReader(); f.onload = () => ok(f.result.split(',')[1]); f.readAsDataURL(b); }, 'image/jpeg', q));
  };
  // Overlay text belonging to the site itself (pause, disconnect), from the DOM.
  wk.siteText = () => {
    const v = wk.video(); if (!v) return document.body ? document.body.innerText.slice(0, 600) : '';
    const r = v.getBoundingClientRect(), el = document.elementFromPoint(r.x + r.width/2, r.y + r.height/2);
    return el && el !== v ? (el.innerText || '').slice(0, 300) : '';
  };
  wk.tick = async (cmd) => {
    if (cmd.pad) wk.set(cmd.pad.b, cmd.pad.a, cmd.ttl || 350);
    const v = wk.video(), out = {t:performance.now(), stop:wk.stop, polls:wk.polls, user:user(), video:null, site:wk.siteText()};
    if (v) {
      out.video = [v.videoWidth, v.videoHeight]; out.vt = v.currentTime;
      if (cmd.size) out.img = await shot(v, cmd.size[0], cmd.size[1], cmd.roi, cmd.q || 0.85);
    }
    return out;
  };
})();
