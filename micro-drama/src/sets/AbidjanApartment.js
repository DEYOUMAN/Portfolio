import * as THREE from 'three';
import { mesh, ball, roundedBox, paramSurface, tube } from '../engine/geometry.js';
import { soft, glow, gold } from '../engine/materials.js';
import { waxPrint, woodTexture, tileTexture, rugTexture, abidjanTexture, canvasTexture } from '../engine/textures.js';
import { noise, rng } from '../engine/math.js';

const V = (...a) => new THREE.Vector3(...a);

/**
 * Small Abidjan flat at night. Back wall at z = -2.2: front door on the left,
 * window over the lagoon on the right. +Z is towards the camera.
 *   set.anchors  world positions for blocking
 *   set.update(t, { door: 0..1, flash: 0..1+, visitor: 0..1, rattle: 0..1 })
 */
export class AbidjanApartment {
  constructor() {
    this.group = new THREE.Group();
    this.anchors = { doorway: V(-0.95, 0, -2.5), door: V(-0.95, 1.1, -2.2), tableTop: V(0.42, 0.76, 0.46), window: V(0.66, 1.62, -2.2) };
    this.wood = soft(0xffffff, { map: woodTexture(), rough: 0.5, rim: 0.2 });
    this.darkWood = soft(0x4a2a18, { rough: 0.5, rim: 0.2 });
    this.#shell(); this.#window(); this.#door(); this.#furniture(); this.#lights();
  }

  #shell() {
    const g = this.group, wall = soft(0x2f7d78, { rough: 0.92, rim: 0 }), low = soft(0x1f5a5a, { rough: 0.8, rim: 0 }), trim = this.darkWood;
    const box = (x0, x1, y0, y1, z, m, d = 0.16) => mesh(new THREE.BoxGeometry(x1 - x0, y1 - y0, d), m, (x0 + x1) / 2, (y0 + y1) / 2, z, g);
    const D = (this.D = { x0: -1.38, x1: -0.52, h: 2.06 }), W = (this.W = { x0: 0.02, x1: 1.3, y0: 0.98, y1: 2.28 }), z = -2.28;
    box(-2.1, D.x0, 0, 3.2, z, wall); box(D.x0, D.x1, D.h, 3.2, z, wall); box(D.x1, W.x0, 0, 3.2, z, wall);
    box(W.x0, W.x1, 0, W.y0, z, wall); box(W.x0, W.x1, W.y1, 3.2, z, wall); box(W.x1, 2.1, 0, 3.2, z, wall);
    for (const s of [-1, 1]) { const m = mesh(new THREE.BoxGeometry(0.16, 3.2, 9), wall, s * 2.05, 1.6, 2.1, g); m.castShadow = false; }
    // painted dado and skirting, very common in older flats
    for (const [a, b] of [[-2, D.x0 - 0.07], [D.x1 + 0.07, 2]]) { box(a, b, 0.09, 0.8, -2.195, low, 0.02); box(a, b, 0.8, 0.84, -2.19, trim, 0.035); box(a, b, 0, 0.1, -2.185, trim, 0.04); }
    const fl = mesh(new THREE.PlaneGeometry(4.2, 9), soft(0xffffff, { map: tileTexture([2.6, 5.6]), rough: 0.42, rim: 0 }), 0, 0, 2.1, g); fl.rotation.x = -Math.PI / 2;
    const ce = mesh(new THREE.PlaneGeometry(4.2, 9), soft(0x8a7a64, { rough: 0.95, rim: 0 }), 0, 3.2, 2.1, g); ce.rotation.x = Math.PI / 2; ce.castShadow = false;
    for (let i = 0; i < 4; i++) mesh(roundedBox(4.2, 0.13, 0.12, 0.02), trim, 0, 3.13, -1.5 + i * 1.25, g).castShadow = false;
    const rug = mesh(new THREE.CircleGeometry(1.12, 64), soft(0xffffff, { map: rugTexture(), rough: 0.95, rim: 0 }), 0.36, 0.006, 0.55, g); rug.rotation.x = -Math.PI / 2; rug.castShadow = false;
  }

  #window() {
    const g = this.group, W = this.W, cx = (W.x0 + W.x1) / 2, cy = (W.y0 + W.y1) / 2, w = W.x1 - W.x0, h = W.y1 - W.y0;
    const fr = soft(0xd9c7a2, { rough: 0.6 });
    const bar = (bw, bh, x, y, d = 0.07) => mesh(roundedBox(bw, bh, d, 0.012), fr, x, y, -2.22, g);
    bar(w + 0.14, 0.07, cx, W.y1 + 0.02, 0.12); bar(w + 0.26, 0.055, cx, W.y0 - 0.02, 0.24); bar(0.07, h, W.x0, cy, 0.12); bar(0.07, h, W.x1, cy, 0.12); bar(0.042, h, cx, cy); bar(w, 0.035, cx, cy + 0.28);
    // city matte painting
    this.city = new THREE.ShaderMaterial({
      uniforms: { map: { value: abidjanTexture() }, flash: { value: 0 }, t: { value: 0 } },
      vertexShader: 'varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);} ',
      fragmentShader: `varying vec2 vUv; uniform sampler2D map; uniform float flash,t;
        void main(){ vec3 c=texture2D(map,vUv).rgb; float l=max(c.r,max(c.g,c.b));
          float tw=0.85+0.15*sin(t*3.0+floor(vUv.x*90.0)*7.0+floor(vUv.y*60.0)*3.0);
          c*= l>0.18 ? 2.6*tw : 1.25; float sky=smoothstep(0.30,0.75,vUv.y);
          c+=flash*vec3(0.62,0.74,1.15)*(0.25+1.35*sky)*(l>0.05?1.0:0.35);
          gl_FragColor=vec4(c,1.0);} `,
    });
    mesh(new THREE.PlaneGeometry(8.4, 6.6), this.city, 0.9, 2.05, -9, g, false);
    const rainMat = (fs) => new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { t: { value: 0 }, flash: { value: 0 } }, vertexShader: 'varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);} ', fragmentShader: 'varying vec2 vUv; uniform float t,flash; float h(float n){return fract(sin(n*91.7)*4731.3);} float h2(vec2 p){return fract(sin(dot(p,vec2(41.3,289.1)))*43758.5);}' + fs });
    this.rain = rainMat(`void main(){ float a=0.0; for(int i=0;i<3;i++){ float L=float(i); vec2 u=vUv; u.x+=u.y*0.05; float n=46.0+L*34.0; float c=floor(u.x*n); float r=h(c+L*131.0);
        float y=fract(u.y*(1.1+L*0.45)+t*(2.3+r*1.1)+r*17.0); float x=abs(fract(u.x*n)-0.5); a+=smoothstep(0.80,1.0,y)*smoothstep(0.16,0.0,x)*step(0.35,r)*(0.40-L*0.08);} gl_FragColor=vec4(vec3(0.42,0.52,0.75)*(0.8+flash*1.6)*a,1.0);} `);
    mesh(new THREE.PlaneGeometry(2.4, 2.4), this.rain, cx, cy, -2.75, g, false);
    this.drops = rainMat(`
      void main(){ float a=0.0; vec2 s=vec2(24.0,24.0);
        for(int i=0;i<2;i++){ vec2 u=vUv*s*(1.0+float(i)*0.8); vec2 c=floor(u); float r=h2(c+float(i)*7.0); vec2 p=fract(u)-0.5-0.5*(vec2(h2(c+3.1),h2(c+5.7))-0.5); float d=length(p*vec2(1.0,0.85)); float R=0.08+0.16*r; float life=0.55+0.45*sin(t*0.6+r*40.0);
          a+=step(0.5,r)*life*(smoothstep(R,R*0.55,d)*0.10+smoothstep(R*0.45,0.0,length(p-vec2(-R*0.35,R*0.4)))*0.8); }
        for(int i=0;i<2;i++){ float n=13.0+float(i)*8.0; float x=vUv.x*n+0.10*sin(vUv.y*22.0+float(i)); float c=floor(x); float r=h(c+float(i)*50.0+2.0); float y=fract(vUv.y+t*(0.06+0.13*r)+r*9.0); float w=smoothstep(0.13,0.03,abs(fract(x)-0.5)); a+=step(0.4,r)*w*(smoothstep(0.35,0.0,y)*0.10*step(0.012,y)+smoothstep(0.018,0.0,abs(y-0.012))*0.8); }
        gl_FragColor=vec4(vec3(0.50,0.60,0.80)*(0.55+flash*1.5)*a,1.0);} `);
    mesh(new THREE.PlaneGeometry(w, h), this.drops, cx, cy, -2.245, g, false);
    // curtains
    const cm = soft(0xb4472a, { rough: 0.9, rim: 0.3, side: THREE.DoubleSide });
    this.curtains = [-1, 1].map((s) => mesh(paramSurface(60, 14, (u, v, o) => {
      const x0 = s < 0 ? W.x0 - 0.13 : W.x1 + 0.13, wd = 0.27 - 0.09 * Math.sin(Math.PI * Math.min(1, v * 1.35));
      return o.set(x0 - s * u * wd, 2.42 - v * 1.85, -2.06 + 0.024 * Math.sin(u * 30 + s) * (0.6 + v * 0.5) + 0.012 * noise((this.t || 0) * 0.5 + v * 2, s + 3) * v);
    }), cm, 0, 0, 0, g));
    const rod = mesh(new THREE.CylinderGeometry(0.014, 0.014, w + 0.5, 12), gold(), cx, 2.43, -2.06, g); rod.rotation.z = Math.PI / 2;
    ball(0.03, rod.material, cx - w / 2 - 0.26, 2.43, -2.06, g); ball(0.03, rod.material, cx + w / 2 + 0.26, 2.43, -2.06, g);
    // sill plants
    const pot = soft(0xc06a3a, { rough: 0.8 }), leaf = soft(0x3f8a4a, { rough: 0.6, side: THREE.DoubleSide });
    mesh(new THREE.CylinderGeometry(0.05, 0.038, 0.085, 20), pot, 1.16, 1.05, -2.15, g);
    for (let i = 0; i < 9; i++) { const l = ball(0.05, leaf, 1.16 + Math.cos(i * 2.4) * 0.035, 1.14 + (i % 3) * 0.022, -2.15 + Math.sin(i * 2.4) * 0.03, g, 0.35, 1, 0.12); l.rotation.set(Math.sin(i * 2.4) * 0.7, -i * 2.4, -Math.cos(i * 2.4) * 0.7); }
  }

  #door() {
    const g = this.group, D = this.D, w = D.x1 - D.x0, fr = this.darkWood;
    for (const x of [D.x0 - 0.03, D.x1 + 0.03]) mesh(roundedBox(0.09, D.h + 0.06, 0.22, 0.015), fr, x, D.h / 2 + 0.03, -2.25, g);
    mesh(roundedBox(w + 0.15, 0.09, 0.22, 0.015), fr, (D.x0 + D.x1) / 2, D.h + 0.04, -2.25, g);
    this.hinge = new THREE.Group(); this.hinge.position.set(D.x0 + 0.01, 0, -2.2); g.add(this.hinge);
    const red = soft(0xa8472e, { rough: 0.5 }), inset = soft(0x8f3a26, { rough: 0.55 }), dw = w - 0.02;
    mesh(roundedBox(dw, D.h - 0.03, 0.05, 0.01), red, dw / 2, D.h / 2 + 0.014, 0, this.hinge);
    for (const [y, h] of [[0.5, 0.66], [1.4, 0.84]]) for (const x of [0.27, 0.73]) for (const z of [0.022, -0.022]) mesh(roundedBox(dw * 0.35, h, 0.02, 0.009), inset, dw * x, y, z, this.hinge);
    for (const z of [0.055, -0.055]) ball(0.03, gold(), dw - 0.07, 1.0, z, this.hinge);
    mesh(roundedBox(0.05, 0.15, 0.062, 0.008), gold(), dw - 0.07, 1.0, 0, this.hinge);
    // hallway
    const hall = soft(0xd9a765, { rough: 0.9, rim: 0 }); const hb = (sx, sy, sz, x, y, z) => { const m = mesh(new THREE.BoxGeometry(sx, sy, sz), hall, x, y, z, g); m.castShadow = false; };
    hb(2.4, 2.8, 0.1, -0.95, 1.4, -4.1); hb(0.1, 2.8, 1.8, -2.0, 1.4, -3.25); hb(0.1, 2.8, 1.8, -0.1, 1.4, -3.25); hb(2.4, 0.1, 1.8, -0.95, 2.8, -3.25); hb(2.4, 0.02, 1.9, -0.95, -0.012, -3.25);
    // light spilling under the closed door, broken by the visitor's feet
    this.spill = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { k: { value: 1 }, visitor: { value: 0 }, jig: { value: 0 } },
      vertexShader: 'varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);} ',
      fragmentShader: `varying vec2 vUv; uniform float k,visitor,jig; float f(float c){ return smoothstep(0.10+0.08*(1.0-vUv.y),0.05,abs(vUv.x-c)); }
        void main(){ float a=pow(vUv.y,2.2)*smoothstep(0.0,0.06,vUv.x)*smoothstep(1.0,0.94,vUv.x); a*=1.0-visitor*0.95*max(f(0.36+jig),f(0.62+jig)); gl_FragColor=vec4(vec3(1.5,0.86,0.36)*a*k,1.0);} ` });
    const sp = mesh(new THREE.PlaneGeometry(w, 0.75), this.spill, (D.x0 + D.x1) / 2, 0.012, -2.17 + 0.375, g, false); sp.rotation.x = -Math.PI / 2;
    this.crack = mesh(new THREE.PlaneGeometry(w - 0.04, 0.016), new THREE.MeshBasicMaterial({ color: new THREE.Color(3.2, 1.9, 0.8) }), (D.x0 + D.x1) / 2, 0.012, -2.168, g, false);
  }

  #furniture() {
    const g = this.group, w = this.wood, A = this.anchors.tableTop;
    // round table
    mesh(new THREE.CylinderGeometry(0.43, 0.41, 0.036, 64), w, A.x, A.y - 0.018, A.z, g);
    mesh(new THREE.TorusGeometry(0.42, 0.018, 14, 72), this.darkWood, A.x, A.y - 0.018, A.z, g).rotation.x = Math.PI / 2;
    mesh(new THREE.CylinderGeometry(0.045, 0.07, 0.7, 24), this.darkWood, A.x, 0.37, A.z, g); mesh(new THREE.CylinderGeometry(0.2, 0.25, 0.04, 40), this.darkWood, A.x, 0.025, A.z, g);
    // mug on the table
    const mug = soft(0x2f6f8f, { rough: 0.3 }); mesh(new THREE.CylinderGeometry(0.036, 0.032, 0.085, 28), mug, A.x + 0.26, A.y + 0.043, A.z + 0.02, g); mesh(new THREE.TorusGeometry(0.023, 0.006, 10, 24), mug, A.x + 0.3, A.y + 0.045, A.z + 0.02, g);
    // sofa against the left wall
    const sofa = new THREE.Group(); sofa.position.set(-1.6, 0, 0.45); g.add(sofa); const sf = soft(0xc7683a, { rough: 0.85 });
    mesh(roundedBox(0.72, 0.34, 1.5, 0.09), sf, 0, 0.27, 0, sofa); mesh(roundedBox(0.24, 0.62, 1.5, 0.1), sf, -0.26, 0.56, 0, sofa);
    for (const s of [-1, 1]) mesh(roundedBox(0.72, 0.5, 0.2, 0.09), sf, 0, 0.36, s * 0.75, sofa);
    const cw = soft(0xffffff, { map: waxPrint({ ground: '#7b1f3a', a: '#f0a01c', b: '#fff0cf', c: '#2a8f86' }, [2, 1]), rough: 0.85 });
    const cu = ball(0.2, cw, 0.0, 0.62, -0.38, sofa, 0.5, 1, 1); cu.rotation.set(0.2, 0.3, -0.45);
    // tall plant in the back right corner
    const pt = soft(0xe0c79a, { rough: 0.8 }), lf = soft(0x2f7a45, { rough: 0.55, side: THREE.DoubleSide });
    mesh(new THREE.CylinderGeometry(0.17, 0.12, 0.34, 32), pt, 1.62, 0.17, -1.72, g);
    this.leaves = []; const r = rng(5);
    for (let i = 0; i < 13; i++) {
      const p = new THREE.Group(); p.position.set(1.62, 0.33, -1.72); p.rotation.y = i * 2.4; g.add(p); const L = 0.65 + r() * 0.55, B = 0.35 + r() * 0.5;
      mesh(paramSurface(6, 14, (u, v, o) => { const s = u * 2 - 1, wd = 0.085 * Math.sin(Math.PI * Math.min(1, 0.03 + v ** 1.4)) + 0.007; return o.set(s * wd, L * Math.sin(v * 1.6) * 0.95, B * v * v + Math.abs(s) * wd * 0.35); }), lf, 0, 0, 0, p); this.leaves.push(p);
    }
    // framed pictures and baskets
    const pic = (x, y, pw, ph, draw, par, ry = 0) => { const q = new THREE.Group(); q.position.set(...x); q.rotation.y = ry; g.add(q); mesh(roundedBox(pw + 0.06, ph + 0.06, 0.03, 0.01), this.darkWood, 0, y, 0, q); mesh(new THREE.PlaneGeometry(pw, ph), soft(0xffffff, { map: canvasTexture(256, Math.round(256 * ph / pw), draw), rough: 0.6, rim: 0 }), 0, y, 0.0165, q); };
    pic([-0.25, 0, -2.18], 1.72, 0.27, 0.36, (c, W, H) => { c.fillStyle = '#f0b04a'; c.fillRect(0, 0, W, H); c.fillStyle = '#d2562a'; c.beginPath(); c.arc(W * 0.62, H * 0.36, 52, 0, 7); c.fill(); c.fillStyle = '#23423f'; c.fillRect(0, H * 0.72, W, H); c.lineWidth = 9; c.strokeStyle = '#23423f'; c.beginPath(); c.moveTo(W * 0.36, H * 0.75); c.quadraticCurveTo(W * 0.32, H * 0.5, W * 0.42, H * 0.3); c.stroke(); for (let i = 0; i < 7; i++) { const a = -2.9 + i * 0.5; c.beginPath(); c.moveTo(W * 0.42, H * 0.3); c.quadraticCurveTo(W * 0.42 + Math.cos(a) * 45, H * 0.3 + Math.sin(a) * 50, W * 0.42 + Math.cos(a) * 80, H * 0.3 + Math.sin(a) * 50 + 36); c.stroke(); } });
    const bk = [[-0.24, 2.36, 0.15, '#e6bd72', '#8c2f22'], [0.02, 2.66, 0.12, '#d9a45c', '#1f4a55'], [-0.42, 2.68, 0.1, '#efd296', '#b4502a']];
    for (const [x, y, R, a, b] of bk) mesh(new THREE.LatheGeometry([0, 0.3, 0.6, 0.85, 1].map((k) => new THREE.Vector2(k * R, k ** 3 * 0.045)), 48), soft(0xffffff, { side: THREE.DoubleSide, rough: 0.9, map: canvasTexture(256, 128, (c, W, H) => { c.fillStyle = a; c.fillRect(0, 0, W, H); c.fillStyle = b; for (let i = 0; i < 16; i++) { c.beginPath(); c.moveTo(i * 16, H * 0.55); c.lineTo(i * 16 + 8, H * 0.25); c.lineTo(i * 16 + 16, H * 0.55); c.fill(); } c.fillRect(0, 6, W, 8); c.fillRect(0, H * 0.78, W, 10); }) }), x, y, -2.195, g).rotation.x = Math.PI / 2;
    // sideboard with lamp on the right wall
    mesh(roundedBox(0.42, 0.66, 0.9, 0.03), w, 1.74, 0.36, -0.55, g); for (const z of [-0.77, -0.33]) { mesh(roundedBox(0.02, 0.5, 0.38, 0.008), this.darkWood, 1.53, 0.37, z, g); ball(0.018, gold(), 1.51, 0.4, z + (z < -0.5 ? 0.13 : -0.13), g); }
    mesh(new THREE.LatheGeometry([[0.001, 0], [0.075, 0], [0.08, 0.03], [0.035, 0.09], [0.06, 0.16], [0.018, 0.23], [0.014, 0.3]].map((p) => new THREE.Vector2(...p)), 32), soft(0xd98b3a, { rough: 0.35 }), 1.72, 0.69, -0.62, g);
    this.shade = new THREE.MeshStandardMaterial({ color: 0xffd9a0, emissive: 0xffa040, emissiveIntensity: 1.5, side: THREE.DoubleSide, roughness: 0.9 });
    mesh(new THREE.CylinderGeometry(0.09, 0.15, 0.2, 32, 1, true), this.shade, 1.72, 1.07, -0.62, g, false);
    // woven pendant over the table
    const P = (this.pendant = new THREE.Group()); P.position.set(A.x, 3.18, 0.28); g.add(P);
    mesh(new THREE.CylinderGeometry(0.006, 0.006, 0.72, 8), this.darkWood, 0, -0.36, 0, P, false);
    const wk = soft(0xc98d4a, { rough: 0.8, rim: 0.2, side: THREE.DoubleSide, emissive: 0xff8a2a, emissiveIntensity: 0.35 });
    for (let i = 0; i < 9; i++) { const k = i / 8, tr = mesh(new THREE.TorusGeometry(0.05 + 0.19 * Math.sin(k * 1.55), 0.0125, 8, 48), wk, 0, -0.72 - k * 0.19, 0, P, false); tr.rotation.x = Math.PI / 2; }
    ball(0.05, glow(0xffc885, 5), 0, -0.86, 0, P).castShadow = false;
  }

  #lights() {
    const g = this.group, L = (this.lights = {});
    g.add((L.hemi = new THREE.HemisphereLight(0x5a6fae, 0x4a2a1c, 0.55)));
    const spot = (c, i, ang, pen, map) => { const s = new THREE.SpotLight(c, i, 12, ang, pen, 1.6); s.castShadow = true; s.shadow.mapSize.set(map, map); s.shadow.bias = -0.0006; s.shadow.normalBias = 0.012; s.shadow.radius = 5; s.shadow.camera.near = 0.2; g.add(s, s.target); return s; };
    L.pendant = spot(0xffbf80, 20, 0.95, 0.9, 1536); L.pendant.position.set(this.anchors.tableTop.x, 3.0, 0.34); L.pendant.target.position.set(this.anchors.tableTop.x - 0.12, 0, 0.1);
    L.lamp = new THREE.PointLight(0xff9a48, 1.5, 5, 1.7); L.lamp.position.set(1.62, 1.1, -0.55); g.add(L.lamp);
    // window: moonlight that becomes lightning
    L.win = spot(0x8fb0ff, 5, 0.75, 0.7, 1024); L.win.position.set(1.15, 2.7, -4.4); L.win.target.position.set(-0.1, 0.7, 0.9);
    L.hall = new THREE.PointLight(0xffb868, 5, 6, 1.6); L.hall.position.set(-0.95, 2.1, -3.3); g.add(L.hall);
  }

  update(t, { door = 0, flash = 0, visitor = 0, rattle = 0 } = {}) {
    this.t = t; this.hinge.rotation.y = -door * 1.5 - rattle * 0.012; this.hinge.position.z = -2.2 + rattle * 0.012;
    this.city.uniforms.flash.value = flash; this.city.uniforms.t.value = t;
    for (const m of [this.rain, this.drops]) { m.uniforms.t.value = t; m.uniforms.flash.value = flash; }
    for (const c of this.curtains) c.geometry.rebuild();
    this.leaves.forEach((l, i) => { l.rotation.z = 0.02 * noise(t * 0.4, i); });
    this.pendant.rotation.z = 0.012 * Math.sin(t * 1.1);
    const flick = 1 + 0.03 * noise(t * 7, 2) - 0.25 * Math.min(1, flash) * (noise(t * 21, 5) > 0 ? 1 : 0); // mains dip in a storm
    const L = this.lights;
    L.pendant.intensity = 20 * flick; L.lamp.intensity = 1.5 * flick;
    L.win.intensity = 7 + flash * 95; L.hemi.intensity = 0.55 + flash * 1.1;
    const o = Math.min(1, door * 2.2);
    L.hall.intensity = 7 * o; this.crack.visible = door < 0.02;
    this.spill.uniforms.k.value = (1 - o) * 0.9; this.spill.uniforms.visitor.value = visitor; this.spill.uniforms.jig.value = 0.012 * noise(t * 3, 9) * visitor;
  }
}
