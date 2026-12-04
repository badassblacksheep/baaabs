import {slot} from '../../assets/model-viewer-scene.mjs?v=rev13-visible-perforations-1';

// These four finishes are painted sheet metal. The badge inlays also contain
// “enamel” in their names and keep their original red enamel.
const sheet = new Set(['Workshop_bus_Roof_enamel', 'Workshop_bus_Exterior_enamel',
  'Workshop_bus_Window_post_enamel', 'Workshop_bus_Entry_paint']);
const photograph = 'Workshop_bus_Shop_photographs';
const capHeight = 8 * .0254;
const artworkHeight = capHeight * 1.10; // the SVG has a 5% transparent margin above and below

function coat(material, isPhoto, enabled) {
  const compile = material.onBeforeCompile;
  const key = material.customProgramCacheKey;
  const previousKey = key.call(material);
  material.customProgramCacheKey = () => previousKey + '/earl-black-' + (isPhoto ? 'photo' : 'enamel');
  material.onBeforeCompile = function(shader, renderer) {
    compile.call(this, shader, renderer);
    shader.uniforms.earlBlack = enabled;
    // Use the yellow chroma in the original linear-light shop photograph as
    // the paint mask. Rubber rails, glazing and deep red reflectors retain detail.
    const mask = isPhoto ? `
      vec3 ink = diffuseColor.rgb;
      float warm = max(ink.r - ink.b, 0.0);
      float yellow = (ink.g - ink.b) / max(warm, .0001);
      float coverage = smoothstep(.10, .30, warm / max(ink.r, .001))
                     * smoothstep(.115, .24, yellow);
      float shade = .60 + .90 * dot(ink, vec3(.2126, .7152, .0722));`
      : 'float coverage = 1.0; float shade = 1.0;';
    shader.fragmentShader = 'uniform float earlBlack;\n' + shader.fragmentShader
      .replace('#include <map_fragment>', '#include <map_fragment>\n' + mask + `
        float coatMix = earlBlack * coverage;
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.010, .011, .013) * shade, coatMix);`)
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, .16, coatMix);')
      .replace('#include <metalnessmap_fragment>', '#include <metalnessmap_fragment>\nmetalnessFactor = mix(metalnessFactor, .12, coatMix);');
  };
  material.needsUpdate = true;
  return () => {
    material.onBeforeCompile = compile;
    material.customProgramCacheKey = key;
    material.needsUpdate = true;
  };
}

function signDecal(plate, front, texture, aspect) {
  const geometry = plate.geometry.clone();
  geometry.computeBoundingBox();
  const {min, max} = geometry.boundingBox;
  const centerZ = (min.z + max.z) / 2, centerY = (min.y + max.y) / 2;
  const pos = geometry.attributes.position;
  const uv = new Float32Array(pos.count * 2);
  const right = front ? 1 : -1;
  for (let i = 0; i < pos.count; ++i) {
    uv[2*i] = .5 + right * (pos.getZ(i) - centerZ) / (artworkHeight * aspect);
    uv[2*i+1] = .5 + (pos.getY(i) - centerY) / artworkHeight;
  }
  const Attribute = pos.isInterleavedBufferAttribute ? pos.clone().constructor : pos.constructor;
  geometry.setAttribute('uv', new Attribute(uv, 2));
  const decal = plate.clone(false);
  decal.geometry = geometry;
  decal.name = (front ? 'Front' : 'Rear') + '_WOOL_BUS';
  decal.material = plate.material.clone();
  decal.material.onBeforeCompile = () => {};
  decal.material.color.setRGB(.96, .96, .96);
  decal.material.map = texture;
  decal.material.metalness = 0;
  decal.material.roughness = .45;
  decal.material.opacity = 1;
  decal.material.transparent = false;
  decal.material.alphaTest = .35;
  decal.material.depthWrite = false;
  decal.castShadow = false;
  decal.raycast = () => {};
  // Use the taller front outer sign plate. Its inset stands 4 mm proud.
  decal.position.set(front ? -.005 : .0007, 0, 0);
  plate.add(decal);
  return decal;
}

export function earlFinish(viewer) {
  const scene = slot(viewer, 'scene');
  const enabled = {value: 0};
  const undo = [], decals = [], seen = new Set();
  let texture, disposed = false;
  scene.model.traverse(node => {
    const mat = node.material;
    if (!mat || seen.has(mat) || !(sheet.has(mat.name) || mat.name === photograph)) return;
    seen.add(mat);
    undo.push(coat(mat, mat.name === photograph, enabled));
  });

  // Both decals share one texture. Attach to the actual curved sign plates
  // so the camera, doors and model scale can change independently.
  const image = new Image();
  image.src = new URL('./wool-bus.svg', import.meta.url).href;
  image.decode().then(() => {
    if (disposed) return;
    const photo = [...seen].find(m => m.name === photograph);
    if (!photo?.map) return;
    texture = new photo.map.constructor(image);
    texture.needsUpdate = true;
    for (const end of ['Front', 'Rear']) {
      const front = end === 'Front';
      const sign = scene.model.getObjectByName('Bus__' + end + '_blank_destination_sign');
      let plate;
      sign?.traverse(n => {
        if (n.material?.name === (front ? 'Workshop_bus_Exterior_enamel' : 'Workshop_bus_Exterior_charcoal')) plate = n;
      });
      if (!plate) continue;
      const decal = signDecal(plate, front, texture, image.naturalWidth / image.naturalHeight);
      decal.visible = Boolean(enabled.value);
      decals.push(decal);
    }
    scene.queueRender();
  }).catch(error => console.warn('Could not load Earl’s sign lettering', error));

  return {
    show(on) {
      enabled.value = Number(on);
      for (const decal of decals) decal.visible = on;
      scene.queueRender();
    },
    dispose() {
      disposed = true;
      for (const restore of undo) restore();
      for (const decal of decals) {
        decal.removeFromParent();
        decal.geometry.dispose();
        decal.material.dispose();
      }
      texture?.dispose();
    }
  };
}
