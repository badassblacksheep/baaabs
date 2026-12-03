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
  gl.uniform2f(gl.getUniformLocation(program, 'panelViewRange'),
               spec.viewHeightMeters.fullPerforations, spec.viewHeightMeters.opaquePanels);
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
uniform vec2 panelViewRange;

float panelBayer2(vec2 p) {
  vec2 bit = mod(floor(p), 2.);
  return 2. * mod(bit.x + bit.y, 2.) + bit.y;
}

bool inStockHole(vec2 stock, float viewHeight) {
  float pitch = panelPunch.x, rowStep = panelPunch.y, radius = panelPunch.z;
  float detail = 1. - smoothstep(panelViewRange.x, panelViewRange.y, viewHeight);
#ifdef STOCK_DERIVATIVES
  // Edge-on panels can be subpixel even at the full-detail camera distance.
  float span = max(length(dFdx(stock)), length(dFdy(stock)));
  detail *= 1. - smoothstep(radius, 2. * radius, span);
#endif
  // Fade subpixel coverage without changing the dimensions of a visible punch.
  float threshold = (4. * panelBayer2(gl_FragCoord.xy) + panelBayer2(.5 * gl_FragCoord.xy) + .5) / 16.;
  if (detail < threshold) return false;
  float row = clamp(floor((stock.y - panelPunch.w) / rowStep + .5), 0., panelLastRow);
  float y = stock.y - (panelPunch.w + row * rowStep);
  float x = (fract(stock.x / pitch - .5 * mod(row, 2.) + .5) - .5) * pitch;
  return x*x + y*y < radius*radius;
}`;

export const panelFragment = `
${stockCutout}
uniform vec3 panelBaseColor;
varying float panelViewHeight;
vec3 steelColor(vec2 stock, vec3 light) {
  if (inStockHole(stock, panelViewHeight)) discard;
  return pow(panelBaseColor * light, vec3(1./2.2));
}`;
