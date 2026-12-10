// Use the vertical field of view at the orbit target, so optical zoom and dolly
// agree and the same framing works on a phone, a Retina screen and a desktop.
(() => {
  const states = new WeakMap();
  const attached = new WeakSet();
  function update(viewer, force = false) {
    const state = states.get(viewer);
    if (!state) return;
    if (state.settings.stockCut) return state.stock?.update();
    const { fullPerforations, opaquePanels, alphaCutoff } = state.settings;
    const height = 2 * viewer.getCameraOrbit().radius * Math.tan(viewer.getFieldOfView() * Math.PI / 360);
    const t = Math.max(0, Math.min(1, (height - fullPerforations) / (opaquePanels - fullPerforations)));
    const cutoff = alphaCutoff * Math.round(255 * (1 - t*t*(3 - 2*t))) / 255;
    if (!force && cutoff === state.last) return;
    state.last = cutoff;
    for (const sheet of state.sheets) {
      if (sheet.isLoaded !== false && sheet.getAlphaMode() === 'MASK' && sheet.getAlphaCutoff() !== cutoff)
        sheet.setAlphaCutoff(cutoff);
    }
  }
  window.updatePanelVisibility = update;
  function attach(viewer) {
    if (attached.has(viewer)) return;
    attached.add(viewer);
    async function loaded() {
      states.get(viewer)?.stock?.dispose();
      states.delete(viewer);
      const settings = viewer.originalGltfJson?.asset?.extras?.panelVisibility;
      if (!settings || !viewer.model) return;
      if (settings.stockCut) {
        const state = {settings};
        states.set(viewer, state);
        const extras = viewer.originalGltfJson.asset.extras;
        try {
          const {attachStockView} = await import('./stock-panel-view.mjs?v=rev20-fixed-floor-1&stream=1');
          if (states.get(viewer) === state) state.stock = attachStockView(viewer, extras.panelStock, extras.asset_version);
        } catch (error) { console.warn('Could not attach the panel stock viewer', error); }
        return;
      }
      states.set(viewer, { settings, sheets: viewer.model.materials.filter(m => m.name.startsWith('Panel_')) });
      update(viewer);
    }
    viewer.addEventListener('load', loaded);
    viewer.addEventListener('error', () => {
      states.get(viewer)?.stock?.dispose();
      states.delete(viewer);
    });
    viewer.addEventListener('camera-change', () => update(viewer));
    if (viewer.model) loaded();
  }
  window.attachPanelVisibility = attach;
  for (const viewer of document.querySelectorAll('model-viewer[data-animated-eyes]')) attach(viewer);
})();
