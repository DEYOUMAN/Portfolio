import * as THREE from 'three';

const quadVS = `varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

/**
 * Renderer plus a light-weight film pipeline: depth of field, bloom, ACES,
 * colour grade, vignette, grain, fade and title overlay. Written for software
 * GL: every blur runs at reduced resolution.
 */
export class Stage {
  constructor(canvas, width, height) {
    this.w = width; this.h = height;
    const r = this.renderer = new THREE.WebGLRenderer({ canvas, antialias: false, preserveDrawingBuffer: true });
    r.setPixelRatio(1); r.setSize(width, height, false);
    r.shadowMap.enabled = true; r.shadowMap.type = THREE.PCFSoftShadowMap;
    r.toneMapping = THREE.NoToneMapping;
    const hf = { type: THREE.HalfFloatType };
    this.main = new THREE.WebGLRenderTarget(width, height, { ...hf, samples: 4 });
    this.main.depthTexture = new THREE.DepthTexture(width, height, THREE.UnsignedIntType);
    const rt = (d) => new THREE.WebGLRenderTarget(Math.round(width / d), Math.round(height / d), { ...hf, depthBuffer: false });
    this.dof = rt(2); this.dofRaw = rt(2); this.b1 = rt(4); this.b2 = rt(4); this.b3 = rt(12); this.b4 = rt(12);

    this.cam2 = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    this.quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2)); this.quad.frustumCulled = false;
    this.qs = new THREE.Scene(); this.qs.add(this.quad);
    const pass = (fs, uniforms) => new THREE.ShaderMaterial({ vertexShader: quadVS, fragmentShader: fs, uniforms, depthTest: false, depthWrite: false });
    const cocFn = `
      uniform sampler2D tDepth; uniform float near, far, focus, range, aperture;
      float dist(vec2 uv){ float d = texture2D(tDepth, uv).x; return near*far/(far - d*(far-near)); }
      float coc(vec2 uv){ float z = dist(uv);
        return aperture * clamp((abs(z-focus)-range)/(range*3.0+0.4), 0.0, 1.0); }`;
    this.lens = { tDepth: { value: this.main.depthTexture }, near: { value: 0.1 }, far: { value: 50 }, focus: { value: 5 }, range: { value: 1 }, aperture: { value: 0 } };
    this.mDof = pass(`varying vec2 vUv; uniform sampler2D tC; uniform vec2 px; ${cocFn}
      void main(){ float c0 = coc(vUv); vec3 s = min(texture2D(tC,vUv).rgb, vec3(7.0)); float w = 1.0; float z0 = dist(vUv), spill = 0.0;
        const float R = 24.0;
        for(int i=1;i<96;i++){ float f=float(i); float rr=sqrt(f/96.0)*R; float a=f*2.39996;
          vec2 u=vUv+vec2(cos(a),sin(a))*rr*px; float c=coc(u)*R; float k=smoothstep(rr-2.0,rr+1.0,c);
          s+=min(texture2D(tC,u).rgb,vec3(7.0))*k; w+=k; spill+=k*step(dist(u)+0.25,z0); }
        gl_FragColor=vec4(s/w,max(smoothstep(0.03,0.22,c0),min(1.0,spill/40.0))); }`,
      { tC: { value: this.main.texture }, px: { value: new THREE.Vector2(2 / width, 2 / height) }, ...this.lens });
    // second, small gather closes the gaps between bokeh samples
    this.mFill = pass(`varying vec2 vUv; uniform sampler2D tC; uniform vec2 px; void main(){ vec4 c=texture2D(tC,vUv); vec3 s=c.rgb; float w=1.0;
        for(int i=1;i<20;i++){ float f=float(i); float a=f*2.39996; vec4 q=texture2D(tC,vUv+vec2(cos(a),sin(a))*sqrt(f/20.0)*5.0*c.a*px); s+=q.rgb*q.a; w+=q.a; }
        gl_FragColor=vec4(s/w,c.a); }`, { tC: { value: this.dofRaw.texture }, px: { value: new THREE.Vector2(2 / width, 2 / height) } });
    this.mBright = pass(`varying vec2 vUv; uniform sampler2D tC; void main(){ vec3 c=min(texture2D(tC,vUv).rgb,vec3(8.0)); float l=max(c.r,max(c.g,c.b)); gl_FragColor=vec4(c*smoothstep(0.75,1.8,l),1.0);} `, { tC: { value: null } });
    this.mBlur = pass(`varying vec2 vUv; uniform sampler2D tC; uniform vec2 d; void main(){ vec3 s=vec3(0.0); float w=0.0; for(int i=-7;i<=7;i++){ float f=float(i); float k=exp(-f*f/18.0); s+=texture2D(tC,vUv+d*f).rgb*k; w+=k;} gl_FragColor=vec4(s/w,1.0);} `, { tC: { value: null }, d: { value: new THREE.Vector2() } });
    this.look = { exposure: { value: 1 }, fade: { value: 1 }, title: { value: 0 }, time: { value: 0 }, flash: { value: 0 }, bloom: { value: 0.55 } };
    this.mFinal = pass(`varying vec2 vUv; uniform sampler2D tC,tD,tB1,tB2,tTitle; uniform float exposure,fade,title,time,flash,bloom; ${cocFn}
      vec3 aces(vec3 x){ return clamp((x*(2.51*x+0.03))/(x*(2.43*x+0.59)+0.14),0.0,1.0); }
      float h(vec2 p){ return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453); }
      void main(){
        vec3 c=texture2D(tC,vUv).rgb;
        if(aperture>0.0){ vec2 dq=vec2(1.6/540.0,1.6/960.0); c=mix(c,(texture2D(tD,vUv).rgb*2.0+texture2D(tD,vUv+dq).rgb+texture2D(tD,vUv-dq).rgb+texture2D(tD,vUv+dq.yx*vec2(-1.0,1.0)).rgb+texture2D(tD,vUv+dq.yx*vec2(1.0,-1.0)).rgb)/6.0,max(smoothstep(0.03,0.22,coc(vUv)),texture2D(tD,vUv).a)); }
        c+=bloom*(texture2D(tB1,vUv).rgb*0.45+texture2D(tB2,vUv).rgb*0.75);
        c*=exposure;
        vec2 q=(vUv-0.5)*vec2(0.85,1.0); c*=mix(1.0,0.30,smoothstep(0.28,0.78,length(q))*(1.0-0.4*min(flash,1.0)));
        c=aces(c);
        c=pow(c,vec3(1.0/2.2));
        float l=dot(c,vec3(0.3,0.59,0.11));
        c=mix(vec3(l),c,0.98);
        c+=mix(vec3(-0.004,0.008,0.026),vec3(0.022,0.006,-0.018),smoothstep(0.05,0.7,l));
        c+=(h(vUv*vec2(1080.0,1920.0)+fract(time*7.31)*91.0)-0.5)*0.022;
        c*=fade;
        vec4 T=texture2D(tTitle,vUv); c=mix(c,T.rgb,T.a*title);
        gl_FragColor=vec4(c,1.0);
      }`, { tC: { value: this.main.texture }, tD: { value: this.dof.texture }, tB1: { value: this.b1.texture }, tB2: { value: this.b3.texture }, tTitle: { value: null }, ...this.lens, ...this.look });
  }

  setTitle(draw) {
    const c = document.createElement('canvas'); c.width = this.w; c.height = this.h;
    draw(c.getContext('2d'), this.w, this.h);
    const t = new THREE.CanvasTexture(c); t.premultiplyAlpha = false;
    this.mFinal.uniforms.tTitle.value = t;
  }

  blit(mat, target) { this.quad.material = mat; this.renderer.setRenderTarget(target); this.renderer.render(this.qs, this.cam2); }

  render(scene, camera, { focus = 5, range = 1, aperture = 0, exposure = 1, fade = 1, title = 0, flash = 0, time = 0 }) {
    const L = this.lens, U = this.look;
    L.near.value = camera.near; L.far.value = camera.far; L.focus.value = focus; L.range.value = range; L.aperture.value = aperture;
    U.exposure.value = exposure; U.fade.value = fade; U.title.value = title; U.flash.value = flash; U.time.value = time;
    if (fade > 0) {
      this.renderer.setRenderTarget(this.main); this.renderer.render(scene, camera);
      if (aperture > 0) { this.blit(this.mDof, this.dofRaw); this.blit(this.mFill, this.dof); }
      const blur = (from, to, x, y) => { this.mBlur.uniforms.tC.value = from.texture; this.mBlur.uniforms.d.value.set(x / to.width, y / to.height); this.blit(this.mBlur, to); };
      this.mBright.uniforms.tC.value = aperture > 0 ? this.dof.texture : this.main.texture;
      this.blit(this.mBright, this.b1); blur(this.b1, this.b2, 1, 0); blur(this.b2, this.b1, 0, 1);
      blur(this.b1, this.b4, 1, 0); blur(this.b4, this.b3, 0, 1); blur(this.b3, this.b4, 2, 0); blur(this.b4, this.b3, 0, 2);
    }
    this.blit(this.mFinal, null);
  }
}
