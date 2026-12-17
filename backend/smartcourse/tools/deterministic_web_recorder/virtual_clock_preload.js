(() => {
  'use strict';
  const NativeDate = Date;
  const realTimeout = window.setTimeout.bind(window);
  const realClearTimeout = window.clearTimeout.bind(window);
  const epoch = NativeDate.UTC(2026, 0, 1);
  let now = 0, sequence = 0;
  const timers = new Map(), rafs = new Map(), animations = new WeakMap();
  const media = new WeakMap();
  class VirtualDate extends NativeDate {
    constructor(...args) { super(...(args.length ? args : [epoch + now])); }
    static now() { return epoch + now; }
  }
  window.Date = new Proxy(VirtualDate, {apply: () => new NativeDate(epoch + now).toString()});
  Object.defineProperty(performance, 'now', {value: () => now, configurable: true});
  Object.defineProperty(performance, 'timeOrigin', {value: epoch, configurable: true});
  const callbackOf = callback => typeof callback === 'function' ? callback : () => (0, eval)(String(callback));
  function schedule(callback, delay, repeat, args) {
    const id = ++sequence, interval = Math.max(1, Number(delay) || 0);
    timers.set(id, {id, due: now + interval, interval, repeat, callback: callbackOf(callback), args});
    return id;
  }
  window.setTimeout = (callback, delay = 0, ...args) => schedule(callback, delay, false, args);
  window.setInterval = (callback, delay = 0, ...args) => schedule(callback, delay, true, args);
  window.clearTimeout = window.clearInterval = id => timers.delete(Number(id));
  window.requestAnimationFrame = callback => { const id = ++sequence; rafs.set(id, callback); return id; };
  window.cancelAnimationFrame = id => rafs.delete(Number(id));
  window.__SC_CUE_LOG = [];
  window.__SC_DISPATCH_CUE = (cueId, payload = {}) => {
    const detail = {cueId, payload, timeMs: window.__SC_NEXT_FRAME_MS ?? now};
    window.__SC_CUE_LOG.push(detail);
    window.dispatchEvent(new CustomEvent('smartcourse:cue', {detail}));
  };
  const nativePause = HTMLMediaElement.prototype.pause;
  HTMLMediaElement.prototype.play = function () {
    media.set(this, {start: now, offset: this.currentTime, playing: true});
    nativePause.call(this);
    return Promise.resolve();
  };
  HTMLMediaElement.prototype.pause = function () {
    const state = media.get(this);
    if (state) { state.playing = false; state.offset = this.currentTime; state.start = now; }
    return nativePause.call(this);
  };
  async function syncMedia(video, target) {
    if (video.readyState < 2) throw new Error('Video is not decoded and ready for deterministic seeking');
    let state = media.get(video);
    if (!state) { state = {start: 0, offset: 0, playing: true}; media.set(video, state); }
    nativePause.call(video);
    let seconds = state.offset + (state.playing ? (target - state.start) / 1000 : 0);
    if (Number.isFinite(video.duration)) {
      seconds = video.loop ? seconds % video.duration : Math.min(seconds, Math.max(0, video.duration - 0.000001));
    }
    if (Math.abs(video.currentTime - seconds) < 0.000001) return {target:seconds,currentTime:video.currentTime,duration:video.duration,playing:state.playing};
    if (![...Array(video.seekable.length)].some((_, index) => video.seekable.start(index) <= seconds && video.seekable.end(index) + 0.000001 >= seconds)) {
      throw new Error(`Video cannot seek to ${seconds}s; the media server must expose the requested seekable range`);
    }
    await new Promise((resolve, reject) => {
      const timeout = realTimeout(() => { cleanup(); reject(new Error('Deterministic video seek timed out')); }, 30000);
      const done = () => {
        cleanup();
        if (Math.abs(video.currentTime - seconds) > 0.00001) reject(new Error(`Video seek returned ${video.currentTime}s, expected ${seconds}s`));
        else resolve();
      };
      const failed = () => { cleanup(); reject(new Error('Deterministic video decode failed')); };
      const cleanup = () => { realClearTimeout(timeout); video.removeEventListener('seeked', done); video.removeEventListener('error', failed); };
      video.addEventListener('seeked', done, {once: true});
      video.addEventListener('error', failed, {once: true});
      video.currentTime = seconds;
    });
    return {target:seconds,currentTime:video.currentTime,duration:video.duration,playing:state.playing};
  }
  window.__SC_STEP_TO = async target => {
    if (!Number.isFinite(target) || target < now) throw new Error('Virtual time must be finite and monotonic');
    while (true) {
      const next = [...timers.values()].filter(timer => timer.due <= target)
        .sort((a, b) => a.due - b.due || a.id - b.id)[0];
      if (!next) break;
      now = next.due;
      if (next.repeat) next.due += next.interval; else timers.delete(next.id);
      next.callback(...next.args);
      await Promise.resolve();
    }
    now = target;
    const callbacks = [...rafs.entries()];
    for (const [id, callback] of callbacks) {
      if (!rafs.has(id)) continue;
      rafs.delete(id);
      callback(now);
      await Promise.resolve();
    }
    for (const animation of document.getAnimations()) {
      if (!animations.has(animation)) animations.set(animation, {start: target === 0 ? 0 : now, rate: animation.playbackRate});
      const state = animations.get(animation);
      animation.pause();
      animation.currentTime = (target - state.start) * state.rate;
    }
    const videos = await Promise.all([...document.querySelectorAll('video')].map(video => syncMedia(video, target)));
    return {timeMs: now, cueCount: window.__SC_CUE_LOG.length,videos};
  };
})();
