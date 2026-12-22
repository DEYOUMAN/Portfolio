import * as THREE from 'three';

/** Grid surface from fn(u, v, out) with u, v in [0,1]. Call .rebuild() to animate. */
export function paramSurface(nu, nv, fn, { closeU = false } = {}) {
  const g = new THREE.BufferGeometry();
  const pos = new Float32Array((nu + 1) * (nv + 1) * 3);
  const uv = new Float32Array((nu + 1) * (nv + 1) * 2);
  const idx = [];
  for (let j = 0; j <= nv; j++) for (let i = 0; i <= nu; i++) {
    const k = j * (nu + 1) + i;
    uv[k * 2] = i / nu; uv[k * 2 + 1] = j / nv;
    if (i < nu && j < nv) { const a = k, b = k + 1, c = k + nu + 1, d = c + 1; idx.push(a, b, d, a, d, c); }
  }
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  g.setIndex(idx);
  const p = new THREE.Vector3();
  g.rebuild = () => {
    for (let j = 0; j <= nv; j++) for (let i = 0; i <= nu; i++) {
      fn(i / nu, j / nv, p);
      p.toArray(pos, (j * (nu + 1) + i) * 3);
    }
    g.attributes.position.needsUpdate = true;
    g.computeVertexNormals();
    if (closeU) { // average normals across the seam
      const n = g.attributes.normal.array;
      for (let j = 0; j <= nv; j++) {
        const a = j * (nu + 1) * 3, b = a + nu * 3;
        const v = new THREE.Vector3(n[a] + n[b], n[a + 1] + n[b + 1], n[a + 2] + n[b + 2]).normalize();
        v.toArray(n, a); v.toArray(n, b);
      }
    }
    return g;
  };
  return g.rebuild();
}

/** Tube along points with per-ring radius; both ends taper closed if radii do. */
export function tube(points, radius, radial = 12, flatten = 1) {
  const n = points.length - 1;
  const { frames, pts } = tubeFrames(points);
  const g = paramSurface(radial, n, (u, v, out) => {
    const i = Math.round(v * n), a = u * Math.PI * 2, r = radius(v);
    out.copy(pts[i]).addScaledVector(frames[i].n, Math.cos(a) * r).addScaledVector(frames[i].b, Math.sin(a) * r * flatten);
  }, { closeU: true });
  return g;
}
export function tubeFrames(points) {
  const n = points.length, frames = [];
  let nrm = null;
  for (let i = 0; i < n; i++) {
    const t = points[Math.min(i + 1, n - 1)].clone().sub(points[Math.max(i - 1, 0)]).normalize();
    if (!nrm) nrm = Math.abs(t.x) < 0.9 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 0, 1);
    nrm = nrm.clone().addScaledVector(t, -nrm.dot(t)).normalize();
    frames.push({ n: nrm, b: t.clone().cross(nrm) });
  }
  return { frames, pts: points };
}

export function roundedBox(w, h, d, r = 0.02, seg = 3) {
  r = Math.min(r, w / 2 - 1e-4, h / 2 - 1e-4, d / 2 - 1e-4);
  const g = new THREE.BoxGeometry(w, h, d, seg * 2 + 1, seg * 2 + 1, seg * 2 + 1);
  const p = g.attributes.position, nn = g.attributes.normal, v = new THREE.Vector3(), c = new THREE.Vector3();
  const half = [w / 2, h / 2, d / 2], N = seg * 2 + 1;
  for (let i = 0; i < p.count; i++) {
    v.fromBufferAttribute(p, i);
    // redistribute grid lines so that they all sit in the rounded borders
    ['x', 'y', 'z'].forEach((ax, k) => {
      const q = Math.round((v[ax] / (2 * half[k]) + 0.5) * N);
      const inner = half[k] - r;
      v[ax] = q <= seg ? -inner - r * Math.cos((q / seg) * Math.PI / 2) : inner + r * Math.cos(((N - q) / seg) * Math.PI / 2);
      c[ax] = Math.max(-inner, Math.min(inner, v[ax]));
    });
    const nrm = v.clone().sub(c).normalize();
    v.copy(c).addScaledVector(nrm, r);
    p.setXYZ(i, v.x, v.y, v.z); nn.setXYZ(i, nrm.x, nrm.y, nrm.z);
  }
  return g;
}

export function mesh(geo, mat, x = 0, y = 0, z = 0, parent = null, shadow = true) {
  const m = new THREE.Mesh(geo, mat);
  m.position.set(x, y, z);
  m.castShadow = shadow; m.receiveShadow = shadow;
  if (parent) parent.add(m);
  return m;
}
export const ball = (r, mat, x, y, z, parent, sx = 1, sy = 1, sz = 1) => {
  const m = mesh(new THREE.SphereGeometry(r, 32, 24), mat, x, y, z, parent);
  m.scale.set(sx, sy, sz);
  return m;
};
