// Developed coordinates use metres on one physical stock blank. Its sheared end is u=0.
export function panelPunchDimensions(spec) {
  const pitch = spec.nearestCenterInches * .0254;
  const radius = spec.holeDiameterInches * .0254 / 2;
  const width = spec.stock.widthInches * .0254;
  const margin = (spec.stock.sideMarginInches ?? 0) * .0254;
  const rowStep = Math.sqrt(3) / 2 * pitch;
  const lastRow = Math.floor((width - 2 * (radius + margin)) / rowStep);
  if (!(pitch > 2 * radius && radius > 0 && Number.isFinite(lastRow) && lastRow >= 0)) {
    throw Error('Invalid panel stock dimensions');
  }
  return {pitch, rowStep, radius, firstCenter: (width - lastRow * rowStep) / 2, lastRow};
}

export async function loadPanelSkin(gl, program, current = () => true) {
  const configURL = new URL('panel-skin.json', import.meta.url);
  configURL.search = new URL(import.meta.url).search;
  const response = await fetch(configURL);
  if (!response.ok) throw Error('Could not load the panel stock specification');
  const spec = await response.json();
  const {pitch, rowStep, radius, firstCenter, lastRow} = panelPunchDimensions(spec);
  if (!current() || gl.isContextLost()) return;
  gl.useProgram(program);
  gl.uniform4f(gl.getUniformLocation(program, 'panelPunch'), pitch, rowStep, radius, firstCenter);
  gl.uniform1f(gl.getUniformLocation(program, 'panelLastRow'), lastRow);
  gl.uniform1f(gl.getUniformLocation(program, 'minimumPitchPixels'), spec.minimumDisplayPitchPixels);
  gl.uniform3fv(gl.getUniformLocation(program, 'panelBaseColor'), spec.baseColorFactor.slice(0, 3));
  return spec.viewHeightMeters;
}

export function panelShader(gl, source) {
  return gl.getExtension('OES_standard_derivatives')
    ? '#extension GL_OES_standard_derivatives : enable\n#define STOCK_DERIVATIVES\n' + source
    : source;
}

export const stockCutout = `
uniform vec4 panelPunch;
uniform float panelLastRow;
uniform float minimumPitchPixels;
#ifndef STOCK_DERIVATIVES
uniform vec2 viewport;
#endif

// Sample a staggered lattice in blank coordinates. A scale of one is the
// catalog pattern. Wider representations keep complete rows centered on the blank.
float punchCoverage(vec2 stock, float scale, float pixelSpan) {
  float pitch = panelPunch.x * scale, stepY = panelPunch.y * scale;
  float last = floor(panelLastRow / scale);
  float first = panelPunch.w + .5 * (panelLastRow - scale * last) * panelPunch.y;
  float row = clamp(floor((stock.y - first) / stepY + .5), 0., last);
  float y = stock.y - (first + row * stepY);
  float x = (fract(stock.x / pitch - .5 * mod(row, 2.) + .5) - .5) * pitch;
  // Retain more black web around the representative holes in the whole-sheep view.
  float radius = panelPunch.z * scale * mix(.68, 1., 1. / scale);
  float width = min(.5 * pixelSpan, .45 * radius);
  return 1. - smoothstep(radius - width, radius + width, length(vec2(x,y)));
}

float stockWeb(vec2 stock, float viewHeight) {
#ifdef STOCK_DERIVATIVES
  vec2 dx = dFdx(stock), dy = dFdy(stock);
  float pixelSpan = sqrt(abs(dx.x * dy.y - dx.y * dy.x));
#else
  float pixelSpan = viewHeight / max(1., viewport.y);
#endif
  pixelSpan = max(pixelSpan, .000001);
  // Crossfade between two fixed sheet-space grids. Scaling the UVs continuously
  // would make rows slide across the sheet as the camera moves.
  float level = log2(max(1., minimumPitchPixels * pixelSpan / panelPunch.x));
  float scale = exp2(floor(level));
  float coverage = punchCoverage(stock, scale, pixelSpan);
  coverage = mix(coverage, punchCoverage(stock, scale * 2., pixelSpan),
                 smoothstep(0., 1., fract(level)));
  float width = 2. * panelPunch.w + panelLastRow * panelPunch.y;
  float margin = panelPunch.w - panelPunch.z;
  coverage *= smoothstep(margin, margin + pixelSpan, min(stock.y, width - stock.y));
  if (coverage > .5) discard;
  return 1. - coverage * 1.6;
}`;

export const panelFragment = `
${stockCutout}
uniform vec3 panelBaseColor;
varying float panelViewHeight;
vec3 steelColor(vec2 stock, vec3 light) {
  return pow(panelBaseColor * light * stockWeb(stock, panelViewHeight), vec3(1./2.2));
}`;
