import spec from './earl-finish.json?v=rev13-solid-hooves-black-earl-1' with {type:'json'};

export {spec};
const linear = byte => {
  const c = parseInt(byte, 16) / 255;
  return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
};
export const bodyColor = 'vec3(' + spec.bodyLinear.join(',') + ')';
export const rimColor = 'vec3(' + spec.rimSrgb.slice(1).match(/../g).map(byte => linear(byte).toFixed(6)).join(',') + ')';

// In linear light, isolate yellow enamel in the registered side photograph.
// Preserve glass, rubber, the dark rails and the red reflectors.
export const photoMask = `
float earlYellow(vec3 ink) {
  float warm = max(ink.r - ink.b, 0.);
  float yellow = (ink.g - ink.b) / max(warm, .0001);
  return smoothstep(${spec.photoWarmRange.join(", ")}, warm / max(ink.r, .001)) * smoothstep(${spec.photoYellowRange.join(", ")}, yellow);
}
vec3 earlPhotoCoat(vec3 ink) {
  return ` + bodyColor + ` * (${spec.photoShade[0]} + ${spec.photoShade[1]} * dot(ink, vec3(.2126, .7152, .0722)));
}`;
