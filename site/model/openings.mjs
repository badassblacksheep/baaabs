import {slot} from '../assets/model-viewer-scene.mjs?v=rev15-corner-supports-1';

// Sample the GLB's authored tracks on their own clock. The eye animation can
// keep looping (or be paused) in model-viewer's main mixer.
export function openingControls(viewer, panel, clipNames) {
  const scene = slot(viewer, 'scene');
  const states = [];
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const mixer = new scene.mixer.constructor(scene);
  let frame = 0;

  function render(now) {
    frame = 0;
    for (const s of states) {
      const t = reduced.matches ? 1 : Math.max(0, Math.min((now - s.started) / s.duration, 1));
      const progress = s.from + (s.to - s.from) * t;
      s.action.time = s.clip.duration * progress;
      s.progress = progress;
      if (progress !== s.to && !frame) frame = requestAnimationFrame(render);
    }
    mixer.update(0);
    scene.queueShadowRender();
    scene.queueRender();
  }

  function move(s, open, immediate = false) {
    const now = performance.now();
    s.from = s.progress;
    s.to = Number(open);
    s.duration = Math.max(1, 1000 * s.clip.duration * Math.abs(s.to - s.from));
    s.started = immediate ? now - s.duration : now;
    s.button.textContent = open ? s.button.dataset.close : s.button.dataset.open;
    if (frame) cancelAnimationFrame(frame);
    render(now);
  }

  for (const button of panel.querySelectorAll('button[data-group]')) {
    const group = button.dataset.group;
    const clip = scene.animationsByName.get(clipNames[group]);
    button.hidden = !clip;
    if (!clip) continue;
    const action = mixer.clipAction(clip);
    action.play();
    action.paused = true;
    const s = {button, group, clip, action, progress: 0, from: 0, to: 0, started: 0, duration: 1};
    states.push(s);
    button.onclick = () => move(s, !s.to);
  }

  return {
    view(id) {
      const focus = {entry: 'entry', 'front-portal': 'entry', rear: 'exits'}[id];
      for (const s of states) {
        const shared = s.group === 'windows' || s.group === 'bays';
        s.button.hidden = !shared && id !== 'earl' && s.group !== focus;
        const reset = id === 'whole' || (!shared && !focus && id !== 'earl');
        if (reset && (s.to || s.progress)) move(s, false, true);
      }
      panel.hidden = !states.some(s => !s.button.hidden);
    },
    dispose() {
      cancelAnimationFrame(frame);
      mixer.stopAllAction();
      for (const s of states) s.button.onclick = null;
    }
  };
}
