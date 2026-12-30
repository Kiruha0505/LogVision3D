import { Canvas, useFrame, useThree } from "@react-three/fiber";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type MutableRefObject,
} from "react";
import * as T from "three";
import { Expand, Minus, Plus, Scan, Box, Tags, Minimize } from "lucide-react";
import {
  api,
  colors,

  num,
  priority,
  tint,
  type Cluster,
  type Row,
} from "./api";
import { EventCard } from "./Panels";

function rng(seed: number) {
  return () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}

function dots(n: number, seed: number, inside = false) {
  const rand = rng(seed),
    pos = [];
  for (let i = 0; i < n; i++) {
    const phi = 2 * Math.PI * rand(),
      u = rand() * 2 - 1,
      w = Math.sqrt(1 - u * u);
    const r = inside
      ? Math.cbrt(rand()) * 0.85
      : rand() < 0.86
        ? 0.99 + rand() * 0.05
        : 1 + rand() ** 3 * 0.47;
    pos.push(r * w * Math.cos(phi), r * w * Math.sin(phi), r * u);
  }
  return new Float32Array(pos);
}

// Пространственное расположение центров t-SNE с минимальным зазором для подписей.
function arrange(groups: Cluster[], aspect: number) {
  const pos = groups.map((c) => new T.Vector3(...c.xyz));
  if (pos.length === 1) return [new T.Vector3()];
  const sx = aspect * 4.7,
    sy = 3.85;
  const mx = Math.max(0.1, ...pos.map((v) => Math.abs(v.x))),
    my = Math.max(0.1, ...pos.map((v) => Math.abs(v.y)));
  pos.forEach((v) => v.set((v.x * sx) / mx, (v.y * sy) / my, v.z * 3.2));
  for (let i = 0; i < 60; i++) {
    pos.forEach((v, a) => {
      for (let b = 0; b < a; b++) {
        const d = v.clone().sub(pos[b]);
        d.z = 0;
        d.x /= 1.48;
        const l = d.length();
        if (l < 3.65) {
          if (l < 0.001) d.set(1, 0.4, 0);
          d.normalize().multiplyScalar((3.65 - l) * 0.51);
          d.x *= 1.48;
          v.add(d);
          pos[b].sub(d);
        }
      }
      v.x = T.MathUtils.clamp(v.x, -sx, sx);
      v.y = T.MathUtils.clamp(v.y, -sy + 0.62, sy);
    });
  }
  return pos;
}

type CameraState = {
  x: number;
  y: number;
  zoom: number;
  focus: string;
  drag: boolean;
};
type MapProps = {
  groups: Cluster[];
  noise: Cluster | null;
  active: string;
  onPick: (id: string) => void;
  params: string;
};
type Samples = { rows: Row[]; select: (r: Row) => void };
type WorldProps = MapProps &
  Samples & {
    view: MutableRefObject<CameraState>;
    labels: MutableRefObject<Record<string, HTMLButtonElement | null>>;
  };

function Events({ rows, select, c }: { c: Cluster } & Samples) {
  const buffer = useMemo(() => {
    // Точки одного шаблона разделены небольшим воспроизводимым сдвигом по ID.
    const offset = rows.map((r) =>
      new T.Vector3(...(r.xyz || c.xyz)).sub(new T.Vector3(...c.xyz)),
    );
    const scale = 0.62 / Math.max(0.001, ...offset.map((v) => v.length()));
    const positions = offset.flatMap((v, i) => {
      const rand = rng(parseInt(rows[i].id.slice(0, 8), 16));
      return v
        .multiplyScalar(scale)
        .add(
          new T.Vector3(
            rand() - 0.5,
            rand() - 0.5,
            rand() - 0.5,
          ).multiplyScalar(0.52),
        )
        .toArray();
    });
    return new Float32Array(positions);
  }, [rows, c]);
  return (
    <points
      onClick={(e) => {
        e.stopPropagation();
        if (e.delta < 5 && e.index != null) select(rows[e.index]);
      }}
    >
      <bufferGeometry key={rows[0]?.id}>
        <bufferAttribute attach="attributes-position" args={[buffer, 3]} />
      </bufferGeometry>
      <pointsMaterial
        color="#ffffff"
        size={9}
        sizeAttenuation={false}
        map={glow}
        transparent
        opacity={1}
        depthWrite={false}
        blending={T.AdditiveBlending}
      />
    </points>
  );
}

function Orb({
  c,
  pos,
  active,
  onPick,
  rows,
  select,
}: {
  c: Cluster;
  pos: T.Vector3;
  active: boolean;
  onPick: (id: string) => void;
} & Samples) {
  const ref = useRef<T.Group>(null!),
    cloud = useRef<T.Points>(null!),
    ring = useRef<T.Mesh>(null!);
  const [hover, setHover] = useState(false);
  const color = tint(c),
    radius = 0.47 + c.score * 0.009;
  const seed = parseInt(c.id.slice(0, 6), 16) || 19;
  const particles = useMemo(() => dots(2000, seed), [seed]);
  const cores = useMemo(
    () => dots(Math.min(5000, c.count), seed, true),
    [seed, c.count],
  );
  const uniforms = useMemo(
    () => ({ hue: { value: new T.Color(color) } }),
    [color],
  );
  useFrame(({ clock }, dt) => {
    const t = clock.elapsedTime;
    ref.current.position.lerp(pos, 1 - Math.exp(-dt * 5));
    const size =
      radius *
      (hover ? 1.09 : 1) *
      (1 + 0.018 * Math.sin((1.6 + c.growth * 4) * t + seed));
    ref.current.scale.setScalar(size);
    cloud.current.rotation.y = t * 0.046;
    ring.current.rotation.z = t * 0.18;
  });
  useEffect(
    () => () => {
      if (hover) document.body.style.cursor = "";
    },
    [hover],
  );
  return (
    <group ref={ref}>
      <mesh
        onClick={(e) => {
          if (!active) {
            e.stopPropagation();
            if (e.delta < 5) onPick(c.id);
          }
        }}
        onPointerOver={(e) => {
          e.stopPropagation();
          setHover(true);
          document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          setHover(false);
          document.body.style.cursor = "";
        }}
      >
        <sphereGeometry args={[1, 48, 32]} />
        <shaderMaterial
          transparent
          depthWrite={false}
          uniforms={uniforms}
          key={String(active)}
          vertexShader={`varying vec3 norm;void main(){norm=normalMatrix*normal;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`}
          fragmentShader={`varying vec3 norm; uniform vec3 hue;void main(){
       vec3 n=normalize(norm);float f=pow(1.-abs(n.z),2.1);
       float l=max(0.,dot(n,normalize(vec3(-.5,.75,.45))));
       gl_FragColor=vec4(hue*(.28+.57*l+1.6*f)+vec3(.32*pow(l,12.)+.48*f),${active ? ".08" : ".67"}+.27*f);
       #include <colorspace_fragment>
     }`}
        />
      </mesh>
      <points ref={cloud}>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[particles, 3]} />
        </bufferGeometry>
        <pointsMaterial
          color={color}
          size={0.033}
          transparent
          opacity={active ? 0.12 : 0.30}
          depthWrite={false}
          blending={T.AdditiveBlending}
        />
      </points>
      {active ? (
        <Events c={c} rows={rows} select={select} />
      ) : (
        <points>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" args={[cores, 3]} />
          </bufferGeometry>
          <pointsMaterial
            color={color}
            size={0.041}
            transparent
            opacity={0.72}
            depthWrite={false}
            blending={T.AdditiveBlending}
          />
        </points>
      )}
      <mesh ref={ring} rotation={[0.35, 0.17, 0]}>
        <ringGeometry args={[1.18, 1.192, 100]} />
        <meshBasicMaterial
          color={color}
          transparent
          opacity={active || hover ? 0.9 : 0.35}
          side={T.DoubleSide}
        />
      </mesh>
      {(active || hover) && (
        <mesh>
          <ringGeometry args={[1.32, 1.343, 100]} />
          <meshBasicMaterial color={color} transparent opacity={0.85} />
        </mesh>
      )}
      <sprite scale={[4.8, 4.8, 1]}>
        <spriteMaterial
          map={glow}
          color={color}
          transparent
          opacity={0.10}
          blending={T.AdditiveBlending}
          depthWrite={false}
        />
      </sprite>
    </group>
  );
}
const glow = (() => {
  const s = document.createElement("canvas");
  s.width = s.height = 128;
  const ctx = s.getContext("2d")!,
    grad = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  grad.addColorStop(0, "#ffffffaa");
  grad.addColorStop(0.4, "#ffffff88");
  grad.addColorStop(0.64, "#ffffff22");
  grad.addColorStop(1, "#ffffff00");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 128, 128);
  return new T.CanvasTexture(s);
})();

function World({
  groups,
  noise,
  active,
  onPick,
  view,
  labels,
  rows,
  select,
}: WorldProps) {
  const { size } = useThree(),
    root = useRef<T.Group>(null!);

  const aspect = size.width / size.height;
  const pos = useMemo(() => arrange(groups, aspect), [groups, aspect]);

  const pulse = useRef<T.Group>(null!);
  useFrame(({ camera, clock }, dt) => {
    const { x, y, zoom, focus } = view.current;
    const scene = root.current,
      target = pos[groups.findIndex((c) => c.id === focus)];
    scene.rotation.set(y, x, 0);
    scene.position.lerp(
      target
        ? target.clone().applyEuler(scene.rotation).negate()
        : new T.Vector3(),
      1 - Math.exp(-dt * 6),
    );
    camera.zoom = T.MathUtils.lerp(camera.zoom, zoom, 1 - Math.exp(-dt * 7));
    camera.updateProjectionMatrix();
    scene.updateMatrixWorld();

    pulse.current.children.forEach((o, i) =>
      o.scale.setScalar(0.085 + Math.sin(i + clock.elapsedTime * 3) * 0.035),
    );
    const occupied: { left: number; right: number; top: number; bottom: number }[] = [];
    groups.forEach((c, i) => {
      const el = labels.current[c.id];
      if (!el) return;
      const center = scene.children[i]
        .getWorldPosition(new T.Vector3())
        .project(camera);
      const top =
        ((1 - center.y) * size.height) / 2 +
        (((0.47 + c.score * 0.009) * size.height) / 13 + 2) * camera.zoom +
        7;
      const sphereX = ((1 + center.x) * size.width) / 2;
      const width = el.offsetWidth, height = el.offsetHeight;
      const left = T.MathUtils.clamp(sphereX - width / 2, 5, size.width - width - 5);
      const right = left + width, bottom = top + height;
      const hide =
        center.z > 1 ||
        top < 45 ||
        bottom > size.height - 36 ||
        sphereX < 0 ||
        sphereX > size.width ||
        occupied.some(
          (p) => left < p.right + 4 && right > p.left - 4 &&
                 top < p.bottom + 4 && bottom > p.top - 4,
        );
      el.style.visibility = hide ? "hidden" : "visible";
      if (!hide) occupied.push({ left, right, top, bottom });
      el.style.transform =
        "translate3d(" + left + "px," + top + "px,0)";
    });
  });
  return (
    <>

      <group ref={root}>
        {groups.map((c, i) => (
          <Orb
            key={c.id}
            c={c}
            pos={pos[i]}
            active={active === c.id}
            onPick={onPick}
            rows={rows}
            select={select}
          />
        ))}
        <group ref={pulse}>
          {noise?.points?.map(([x, y, z], i) => (
            <mesh
              key={i}
              position={[x * aspect * 6, y * 6, z * 4]}
              onClick={(e) => {
                e.stopPropagation();
                onPick("noise");
              }}
            >
              <octahedronGeometry />
              <meshBasicMaterial color="#c6bcff" />
              <sprite scale={[6, 6, 1]}>
                <spriteMaterial
                  color="#a092ff"
                  map={glow}
                  blending={T.AdditiveBlending}
                  transparent
                />
              </sprite>
            </mesh>
          ))}
        </group>
      </group>
    </>
  );
}
const initial = () => ({ x: 0, y: 0, zoom: 1, focus: "", drag: false });
export default function Scene(props: MapProps) {
  const view = useRef(initial()),
    labels = useRef<Record<string, HTMLButtonElement | null>>({});
  const [full, setFull] = useState(false),
    [names, setNames] = useState(true);
  const [rows, setRows] = useState<Row[]>([]),
    [chosen, setChosen] = useState<Row>();
  useEffect(() => {
    let valid = true;
    if (props.active && props.active !== "noise") {
      const id = props.active;
      api<Row[]>("/clusters/" + id + "/logs?" + props.params + "&limit=200")
        .then((data) => {
          if (valid) setRows(data);
        })
        .catch(() => {
          if (valid) setRows([]);
        });
    } else setRows([]);
    return () => {
      valid = false;
    };
  }, [props.params, props.active]);
  const zoom = (factor: number) =>
    (view.current.zoom = T.MathUtils.clamp(
      view.current.zoom * factor,
      0.48,
      5,
    ));
  useEffect(() => {
    view.current.focus = props.active;
    view.current.zoom = props.active && props.active !== "noise" ? 2.65 : 1;
  }, [props.active]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") setFull(false);
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const [webgl] = useState(() => {
    const probe = document.createElement("canvas").getContext("webgl2");
    probe?.getExtension("WEBGL_lose_context")?.loseContext();
    return !!probe;
  });
  if (!webgl) return <div className="space card map-unavailable" role="status">WebGL 2 недоступен. Все группы доступны в списке.</div>;
  const pick = (id: string) => {
    props.onPick(id);
    setFull(false);
  };
  return (
    <section className={"space card" + (full ? " fullscreen" : "")}>
      <div
        className="sky"
        ref={(el) => {
          if (el)
            el.onwheel = (e) => {
              e.preventDefault();
              zoom(Math.exp(-e.deltaY * 0.001));
            };
        }}
        onPointerDown={(e) => {
          view.current.drag = true;
          (e.target as Element).setPointerCapture(e.pointerId);
        }}
        onPointerUp={() => (view.current.drag = false)}
        onLostPointerCapture={() => (view.current.drag = false)}
        onPointerMove={(e) => {
          if (view.current.drag) {
            view.current.x += e.movementX * 0.006;
            view.current.y += e.movementY * 0.006;
          }
        }}
      >
        <Canvas
          camera={{ position: [0, 0, 22], fov: 34 }}
          dpr={[1, 1.6]}
          gl={{ antialias: true, alpha: true }}
          onCreated={({ raycaster }) => {
            raycaster.params.Points.threshold = 0.056;
          }}
        >
          <World
            {...props}
            onPick={pick}
            view={view}
            labels={labels}
            rows={rows}
            select={setChosen}
          />
        </Canvas>
      </div>
      {names &&
        props.groups.map((c) => (
          <button
            key={c.id}
            className="anchor"
            ref={(el) => {
              labels.current[c.id] = el;
            }}
            onClick={() => pick(c.id)}
          >
            <i style={{ background: tint(c) }} />
            {c.title}
            <b>{num(c.count)}</b>
          </button>
        ))}
      <div className="map-title">
        <Box size={17} />
        3D-карта <span>/</span>{" "}
        <small>
          {rows.length
            ? "Логи · " + rows.length
            : props.params.includes("mode=projected")
              ? "t-SNE · 3D"
              : "SBERT · 384D"}
        </small>
      </div>
      {chosen && (
        <EventCard chosen={chosen} close={() => setChosen(undefined)} />
      )}
      <div className="map-tools">
        <button
          title="Подписи"
          className={names ? "lit" : ""}
          onClick={() => setNames(!names)}
        >
          <Tags />
        </button>
        <button title="Во весь экран" onClick={() => setFull(!full)}>
          {full ? <Minimize /> : <Expand />}
        </button>
      </div>
      <div className="zoom">
        <button title="Приблизить" onClick={() => zoom(1.3)}>
          <Plus />
        </button>
        <button title="Отдалить" onClick={() => zoom(0.77)}>
          <Minus />
        </button>
        <button
          title="Вернуть обзор"
          onClick={() => (view.current = initial())}
        >
          <Scan />
        </button>
      </div>
      <div className="legend">
        <span className="size-key">Размер · балл</span>
        {[1, 2, 3, 4, 0].map((i) => (
          <span key={i}>
            <i style={{ background: colors[i] }} />
            {i ? "P" + i + " " : ""}{priority[i]}
          </span>
        ))}
      </div>
    </section>
  );
}
