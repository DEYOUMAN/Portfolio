import * as THREE from 'three';

/**
 * House look: soft standard shading plus a gentle fresnel "peach fuzz" rim that
 * takes its colour from the surface. Keeps skin and cloth round and warm.
 */
export function soft(color, { rough = 0.75, rim = 0.35, map = null, metal = 0, ...rest } = {}) {
  const m = new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: metal, map, ...rest });
  if (rim > 0) {
    m.onBeforeCompile = (s) => {
      s.uniforms.uRim = { value: rim };
      s.fragmentShader = s.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform float uRim;')
        .replace('#include <opaque_fragment>', `
          float fr = pow(1.0 - saturate(dot(normalize(vViewPosition), normal)), 3.0);
          vec3 lit = reflectedLight.directDiffuse + reflectedLight.indirectDiffuse;
          outgoingLight += uRim * fr * (lit * 1.6 + diffuseColor.rgb * 0.10);
          #include <opaque_fragment>`);
    };
    m.customProgramCacheKey = () => 'soft';
  }
  return m;
}
export const glow = (color, k = 1) => new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(k) });
export const gold = () => soft(0xd9a441, { rough: 0.28, metal: 0.85, rim: 0.2 });
