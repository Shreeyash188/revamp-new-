import React, { useEffect, useRef, useState } from "react";

/**
 * Animated shader hero.
 *
 * Adapted for the ReVAMP app:
 *  - The Next.js `<style jsx>` block is replaced by real keyframes/utilities in
 *    `styles/globals.css` (Vite has no styled-jsx).
 *  - Dynamic Tailwind class names are not JIT-safe, so the badge colours come
 *    from a static map.
 *  - The fragment shader accepts a tint so the effect can match the brand
 *    palette instead of the template's default orange.
 *  - Falls back to a CSS gradient when WebGL2 is unavailable, pauses when the
 *    hero is off-screen or the tab is hidden, and honours reduced motion.
 */

export interface ShaderHeroProps {
  trustBadge?: {
    text: string;
    /** Emoji strings or arbitrary nodes (e.g. lucide icons). */
    icons?: React.ReactNode[];
  };
  headline: {
    line1: string;
    line2: string;
  };
  subtitle: string;
  buttons?: {
    primary?: {
      text: string;
      onClick?: () => void;
    };
    secondary?: {
      text: string;
      onClick?: () => void;
    };
  };
  /** Brand tint applied to the shader output. */
  tint?: [number, number, number];
  tintAmount?: number;
  className?: string;
}

const DEFAULT_TINT: [number, number, number] = [0.22, 0.62, 0.98];
const DEFAULT_TINT_AMOUNT = 0.72;

/* ------------------------------------------------------------------ *
 * Shader source
 * ------------------------------------------------------------------ */

const defaultShaderSource = `#version 300 es
/*********
* made by Matthias Hurrle (@atzendent)
*
*	To explore strange new worlds, to seek out new life
*	and new civilizations, to boldly go where no man has
*	gone before.
*/
precision highp float;
out vec4 O;
uniform vec2 resolution;
uniform float time;
uniform vec3 tint;
uniform float tintAmount;
#define FC gl_FragCoord.xy
#define T time
#define R resolution
#define MN min(R.x,R.y)
float rnd(vec2 p) {
  p=fract(p*vec2(12.9898,78.233));
  p+=dot(p,p+34.56);
  return fract(p.x*p.y);
}
float noise(in vec2 p) {
  vec2 i=floor(p), f=fract(p), u=f*f*(3.-2.*f);
  float
  a=rnd(i),
  b=rnd(i+vec2(1,0)),
  c=rnd(i+vec2(0,1)),
  d=rnd(i+1.);
  return mix(mix(a,b,u.x),mix(c,d,u.x),u.y);
}
float fbm(vec2 p) {
  float t=.0, a=1.; mat2 m=mat2(1.,-.5,.2,1.2);
  for (int i=0; i<5; i++) {
    t+=a*noise(p);
    p*=2.*m;
    a*=.5;
  }
  return t;
}
float clouds(vec2 p) {
  float d=1., t=.0;
  for (float i=.0; i<3.; i++) {
    float a=d*fbm(i*10.+p.x*.2+.2*(1.+i)*p.y+d+i*i+p);
    t=mix(t,d,a);
    d=a;
    p*=2./(i+1.);
  }
  return t;
}
void main(void) {
  vec2 uv=(FC-.5*R)/MN,st=uv*vec2(2,1);
  vec3 col=vec3(0);
  float bg=clouds(vec2(st.x+T*.5,-st.y));
  uv*=1.-.3*(sin(T*.2)*.5+.5);
  for (float i=1.; i<12.; i++) {
    uv+=.1*cos(i*vec2(.1+.01*i, .8)+i*i+T*.5+.1*uv.x);
    vec2 p=uv;
    float d=length(p);
    col+=.00125/d*(cos(sin(i)*vec3(1,2,3))+1.);
    float b=noise(i+p+bg*1.731);
    col+=.002*b/length(max(p,vec2(b*p.x*.02,p.y)));
    col=mix(col,vec3(bg*.25,bg*.137,bg*.05),d);
  }
  float luma=dot(col,vec3(0.299,0.587,0.114));
  col=mix(col,tint*luma*1.7,tintAmount);
  O=vec4(col,1);
}`;

/* ------------------------------------------------------------------ *
 * WebGL renderer
 * ------------------------------------------------------------------ */

class WebGLRenderer {
  private canvas: HTMLCanvasElement;
  private gl: WebGL2RenderingContext;
  private program: WebGLProgram | null = null;
  private vs: WebGLShader | null = null;
  private fs: WebGLShader | null = null;
  private buffer: WebGLBuffer | null = null;
  private shaderSource: string;
  private mouseMove = [0, 0];
  private mouseCoords = [0, 0];
  private pointerCoords = [0, 0];
  private nbrOfPointers = 0;
  private tint: [number, number, number] = DEFAULT_TINT;
  private tintAmount = DEFAULT_TINT_AMOUNT;

  private vertexSrc = `#version 300 es
precision highp float;
in vec4 position;
void main(){gl_Position=position;}`;

  private vertices = [-1, 1, -1, -1, 1, 1, 1, -1];

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    const gl = canvas.getContext("webgl2", { preserveDrawingBuffer: true });
    if (!gl) throw new Error("WebGL2 is not available");
    this.gl = gl;
    this.gl.viewport(0, 0, canvas.width, canvas.height);
    this.shaderSource = defaultShaderSource;
  }

  setTint(tint: [number, number, number], amount: number) {
    this.tint = tint;
    this.tintAmount = amount;
  }

  updateShader(source: string) {
    this.reset();
    this.shaderSource = source;
    this.setup();
    this.init();
  }

  updateMove(deltas: number[]) {
    this.mouseMove = deltas;
  }

  updateMouse(coords: number[]) {
    this.mouseCoords = coords;
  }

  updatePointerCoords(coords: number[]) {
    this.pointerCoords = coords;
  }

  updatePointerCount(nbr: number) {
    this.nbrOfPointers = nbr;
  }

  updateScale() {
    this.gl.viewport(0, 0, this.canvas.width, this.canvas.height);
  }

  private compile(shader: WebGLShader, source: string) {
    const gl = this.gl;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);

    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      console.error("Shader compilation error:", gl.getShaderInfoLog(shader));
    }
  }

  test(source: string) {
    let result: string | null = null;
    const gl = this.gl;
    const shader = gl.createShader(gl.FRAGMENT_SHADER)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);

    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      result = gl.getShaderInfoLog(shader);
    }
    gl.deleteShader(shader);
    return result;
  }

  reset() {
    const gl = this.gl;
    if (this.program && !gl.getProgramParameter(this.program, gl.DELETE_STATUS)) {
      if (this.vs) {
        gl.detachShader(this.program, this.vs);
        gl.deleteShader(this.vs);
      }
      if (this.fs) {
        gl.detachShader(this.program, this.fs);
        gl.deleteShader(this.fs);
      }
      gl.deleteProgram(this.program);
      this.program = null;
    }
  }

  setup() {
    const gl = this.gl;
    this.vs = gl.createShader(gl.VERTEX_SHADER)!;
    this.fs = gl.createShader(gl.FRAGMENT_SHADER)!;
    this.compile(this.vs, this.vertexSrc);
    this.compile(this.fs, this.shaderSource);
    this.program = gl.createProgram()!;
    gl.attachShader(this.program, this.vs);
    gl.attachShader(this.program, this.fs);
    gl.linkProgram(this.program);

    if (!gl.getProgramParameter(this.program, gl.LINK_STATUS)) {
      console.error(gl.getProgramInfoLog(this.program));
    }
  }

  init() {
    const gl = this.gl;
    const program = this.program!;

    this.buffer = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(this.vertices), gl.STATIC_DRAW);

    const position = gl.getAttribLocation(program, "position");
    gl.enableVertexAttribArray(position);
    gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);

    (program as any).resolution = gl.getUniformLocation(program, "resolution");
    (program as any).time = gl.getUniformLocation(program, "time");
    (program as any).move = gl.getUniformLocation(program, "move");
    (program as any).touch = gl.getUniformLocation(program, "touch");
    (program as any).pointerCount = gl.getUniformLocation(program, "pointerCount");
    (program as any).pointers = gl.getUniformLocation(program, "pointers");
    (program as any).tint = gl.getUniformLocation(program, "tint");
    (program as any).tintAmount = gl.getUniformLocation(program, "tintAmount");
  }

  render(now = 0) {
    const gl = this.gl;
    const program = this.program;

    if (!program || gl.getProgramParameter(program, gl.DELETE_STATUS)) return;

    gl.clearColor(0, 0, 0, 1);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);

    gl.uniform2f((program as any).resolution, this.canvas.width, this.canvas.height);
    gl.uniform1f((program as any).time, now * 1e-3);
    gl.uniform2f((program as any).move, this.mouseMove[0], this.mouseMove[1]);
    gl.uniform2f((program as any).touch, this.mouseCoords[0], this.mouseCoords[1]);
    gl.uniform1i((program as any).pointerCount, this.nbrOfPointers);
    gl.uniform2fv((program as any).pointers, this.pointerCoords);
    gl.uniform3f((program as any).tint, this.tint[0], this.tint[1], this.tint[2]);
    gl.uniform1f((program as any).tintAmount, this.tintAmount);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }
}

/* ------------------------------------------------------------------ *
 * Pointer handling
 * ------------------------------------------------------------------ */

class PointerHandler {
  private scale: number;
  private active = false;
  private pointers = new Map<number, number[]>();
  private lastCoords = [0, 0];
  private moves = [0, 0];

  constructor(element: HTMLCanvasElement, scale: number) {
    this.scale = scale;

    const map = (element: HTMLCanvasElement, scale: number, x: number, y: number) => [
      x * scale,
      element.height - y * scale,
    ];

    element.addEventListener("pointerdown", (event) => {
      this.active = true;
      this.pointers.set(event.pointerId, map(element, this.getScale(), event.clientX, event.clientY));
    });

    element.addEventListener("pointerup", (event) => {
      if (this.count === 1) this.lastCoords = this.first;
      this.pointers.delete(event.pointerId);
      this.active = this.pointers.size > 0;
    });

    element.addEventListener("pointerleave", (event) => {
      if (this.count === 1) this.lastCoords = this.first;
      this.pointers.delete(event.pointerId);
      this.active = this.pointers.size > 0;
    });

    element.addEventListener("pointermove", (event) => {
      if (!this.active) return;
      this.lastCoords = [event.clientX, event.clientY];
      this.pointers.set(event.pointerId, map(element, this.getScale(), event.clientX, event.clientY));
      this.moves = [this.moves[0] + event.movementX, this.moves[1] + event.movementY];
    });
  }

  getScale() {
    return this.scale;
  }

  updateScale(scale: number) {
    this.scale = scale;
  }

  get count() {
    return this.pointers.size;
  }

  get move() {
    return this.moves;
  }

  get coords() {
    return this.pointers.size > 0 ? Array.from(this.pointers.values()).flat() : [0, 0];
  }

  get first(): number[] {
    const value = this.pointers.values().next().value;
    return (value as number[] | undefined) ?? this.lastCoords;
  }
}

/* ------------------------------------------------------------------ *
 * Hook
 * ------------------------------------------------------------------ */

function useShaderBackground(tint: [number, number, number], tintAmount: number) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const animationFrameRef = useRef<number | undefined>(undefined);
  const rendererRef = useRef<WebGLRenderer | null>(null);
  const pointersRef = useRef<PointerHandler | null>(null);
  const [supported, setSupported] = useState(true);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reducedMotion) {
      setSupported(false);
      return;
    }

    const dpr = Math.max(1, 0.5 * window.devicePixelRatio);

    let renderer: WebGLRenderer;
    try {
      renderer = new WebGLRenderer(canvas);
    } catch {
      setSupported(false);
      return;
    }

    rendererRef.current = renderer;
    pointersRef.current = new PointerHandler(canvas, dpr);

    renderer.setup();
    renderer.init();
    renderer.setTint(tint, tintAmount);

    if (renderer.test(defaultShaderSource) === null) {
      renderer.updateShader(defaultShaderSource);
    }

    const resize = () => {
      const node = canvasRef.current;
      if (!node) return;
      const ratio = Math.max(1, 0.5 * window.devicePixelRatio);
      const rect = node.getBoundingClientRect();
      node.width = Math.max(1, Math.floor(rect.width * ratio));
      node.height = Math.max(1, Math.floor(rect.height * ratio));
      rendererRef.current?.updateScale();
    };

    resize();
    window.addEventListener("resize", resize);

    let running = true;
    const loop = (now: number) => {
      if (!running) return;
      if (!rendererRef.current || !pointersRef.current) return;

      rendererRef.current.updateMouse(pointersRef.current.first);
      rendererRef.current.updatePointerCount(pointersRef.current.count);
      rendererRef.current.updatePointerCoords(pointersRef.current.coords);
      rendererRef.current.updateMove(pointersRef.current.move);
      rendererRef.current.render(now);
      animationFrameRef.current = requestAnimationFrame(loop);
    };
    animationFrameRef.current = requestAnimationFrame(loop);

    /* Only animate while the hero is on screen and the tab is visible. */
    const onVisibility = () => {
      if (document.hidden) {
        running = false;
        if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
      } else if (running) {
        animationFrameRef.current = requestAnimationFrame(loop);
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries.some((entry) => entry.isIntersecting);
        if (visible && !running) {
          running = true;
          animationFrameRef.current = requestAnimationFrame(loop);
        } else if (!visible && running) {
          running = false;
          if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
        }
      },
      { threshold: 0.01 }
    );
    observer.observe(canvas);

    return () => {
      running = false;
      window.removeEventListener("resize", resize);
      document.removeEventListener("visibilitychange", onVisibility);
      observer.disconnect();
      if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
      rendererRef.current?.reset();
      rendererRef.current = null;
      pointersRef.current = null;
    };
    /* eslint-disable-next-line react-hooks/exhaustive-deps */
  }, []);

  return { canvasRef, supported };
}

/* ------------------------------------------------------------------ *
 * Component
 * ------------------------------------------------------------------ */

const BADGE_ICON_COLORS = ["text-amber-300", "text-orange-300", "text-yellow-300"];

export default function ShaderHero({
  trustBadge,
  headline,
  subtitle,
  buttons,
  tint = DEFAULT_TINT,
  tintAmount = DEFAULT_TINT_AMOUNT,
  className = "",
}: ShaderHeroProps) {
  const { canvasRef, supported } = useShaderBackground(tint, tintAmount);

  return (
    <div className={`relative w-full overflow-hidden bg-black ${className}`}>
      {supported ? (
        <canvas
          ref={canvasRef}
          className="absolute inset-0 h-full w-full touch-none object-contain"
          style={{ background: "black" }}
        />
      ) : (
        <div
          className="absolute inset-0"
          style={{
            background:
              "radial-gradient(1200px 600px at 20% 10%, rgba(56,189,248,0.18), transparent 60%), radial-gradient(900px 500px at 80% 70%, rgba(129,140,248,0.16), transparent 60%), #05070c",
          }}
        />
      )}

      {/* Readability scrim */}
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_center,rgba(3,6,12,0.35),rgba(3,6,12,0.85)_85%)]" />
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-40 bg-gradient-to-t from-black/80 to-transparent" />

      {/* Content */}
      <div className="absolute inset-0 z-10 flex flex-col items-center justify-center text-white">
        {trustBadge && (
          <div className="mb-8 animate-fade-in-down">
            <div className="flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-6 py-3 text-sm backdrop-blur-md">
              {trustBadge.icons && (
                <div className="flex items-center">
                  {trustBadge.icons.map((icon, index) => (
                    <span key={index} className={BADGE_ICON_COLORS[index % BADGE_ICON_COLORS.length]}>
                      {icon}
                    </span>
                  ))}
                </div>
              )}
              <span className="text-white/80">{trustBadge.text}</span>
            </div>
          </div>
        )}

        <div className="mx-auto max-w-5xl space-y-6 px-4 text-center">
          <div className="space-y-2">
            <h1 className="animate-fade-in-up animation-delay-200 bg-gradient-to-r from-white via-white to-white/60 bg-clip-text text-5xl font-bold tracking-tight text-transparent md:text-7xl lg:text-8xl">
              {headline.line1}
            </h1>
            <h1 className="animate-fade-in-up animation-delay-400 bg-gradient-to-r from-sky-300 via-sky-400 to-indigo-400 bg-clip-text text-5xl font-bold tracking-tight text-transparent md:text-7xl lg:text-8xl">
              {headline.line2}
            </h1>
          </div>

          <div className="mx-auto max-w-3xl animate-fade-in-up animation-delay-600">
            <p className="text-lg font-light leading-relaxed text-white/75 md:text-xl lg:text-2xl">{subtitle}</p>
          </div>

          {buttons && (
            <div className="mt-10 flex animate-fade-in-up animation-delay-800 flex-col justify-center gap-4 sm:flex-row">
              {buttons.primary && (
                <button
                  onClick={buttons.primary.onClick}
                  className="rounded-full bg-gradient-to-r from-sky-400 to-indigo-400 px-8 py-4 text-lg font-semibold text-slate-950 shadow-[0_18px_40px_-18px_rgba(56,189,248,0.8)] transition-all duration-300 hover:scale-[1.03] hover:shadow-[0_22px_50px_-18px_rgba(56,189,248,0.9)]"
                >
                  {buttons.primary.text}
                </button>
              )}
              {buttons.secondary && (
                <button
                  onClick={buttons.secondary.onClick}
                  className="rounded-full border border-white/20 bg-white/5 px-8 py-4 text-lg font-semibold text-white/90 backdrop-blur-sm transition-all duration-300 hover:scale-[1.03] hover:border-white/40 hover:bg-white/10"
                >
                  {buttons.secondary.text}
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
