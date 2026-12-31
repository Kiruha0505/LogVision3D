import { placeLabels } from "./mapLabels";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type MutableRefObject,
} from "react";
import * as T from "three";
import { Expand, Minus, Plus, Scan, Box, Tags, Minimize, Axis3D } from "lucide-react";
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

// Keep t-SNE depth, then separate the projected centres in screen space.
// The selectable, unadjusted projection keeps the original distance ratios.
const eye = 22;
const fov = 34;
const radiusOf = (c: Cluster) => 0.47 + c.score * 0.009;

// Dense views reserve one caption lane per row. Sort by t-SNE ordinates
// before distributing cells so nearby groups tend to remain neighbours.
function grid(width:number,height:number,count:number){
  const areaW=Math.max(1,width-75), areaH=Math.max(1,height-116);
  const columns=Math.max(1,Math.min(count,Math.round(Math.sqrt(count*areaW/(areaH*1.14)))));
  const rows=Math.max(1,Math.ceil(count/columns));
  return {columns, stepX:areaW/columns, stepY:areaH/rows};
}

function arrange(groups: Cluster[], width: number, height: number, density: number, raw: boolean) {
  const focal = height / (2 * Math.tan(fov * Math.PI / 360));
  const scale = Math.min(4.8, 4.8 * width / height);
  if (raw) return groups.map(c => new T.Vector3(...c.xyz).multiplyScalar(scale));
  if (groups.length === 1) return [new T.Vector3()];
  if(groups.length>=9){
    const {columns,stepX,stepY}=grid(width,height,groups.length);
    const points=groups.map((c,i)=>({i,xyz:c.xyz,id:c.id}));
    points.sort((a,b)=>b.xyz[1]-a.xyz[1] || a.id.localeCompare(b.id));
    const result:T.Vector3[]=[];
    for(let start=0;start<points.length;start+=columns){
      const row=points.slice(start,start+columns).sort((a,b)=>a.xyz[0]-b.xyz[0] || a.id.localeCompare(b.id));
      row.forEach(({i,xyz},col)=>{
        const z=xyz[2]*3.2;
        const unit=(eye-z)/focal;
        const x=8+(col+0.5+(columns-row.length)/2)*stepX;
        const y=55+(start/columns+0.5)*stepY-Math.min(16,stepY*0.16);
        result[i]=new T.Vector3((x-width/2)*unit,(height/2-y)*unit,z);
      });
    }
    return result;
  }
  const mx = Math.max(0.1, ...groups.map(c => Math.abs(c.xyz[0])));
  const my = Math.max(0.1, ...groups.map(c => Math.abs(c.xyz[1])));
  const nodes = groups.map(c => {
    const [x,y,z] = c.xyz;
    const px = focal / (eye - z * 3.2);
    return {
      x:width * (0.48 + 0.39*x/mx),
      y:height * (0.48 - 0.32*y/my),
      r:radiusOf(c)*density*px*1.22, z:z*3.2, px,
    };
  });
  const spacing = Math.min(1, Math.sqrt(width*height/(groups.length*30000)));
  for(let pass=0; pass<36; pass++){
    let moved=false;
    for(let i=0; i<nodes.length; i++){
      const a=nodes[i];
      for(let j=0;j<i;j++){
        const b=nodes[j];
        const w=a.r+b.r+60*spacing, h=a.r+b.r+50*spacing;
        let dx=(a.x-b.x)/w, dy=(a.y-b.y)/h;
        if(Math.abs(dx)>=1 || Math.abs(dy)>=1) continue;
        if(dx===0 && dy===0) {dx=0.01;dy=0.006;}
        const distance=Math.hypot(dx,dy);
        if(distance>=1) continue;
        const push=(1-distance)*0.51/distance;
        a.x+=dx*w*push; b.x-=dx*w*push;
        a.y+=dy*h*push; b.y-=dy*h*push;
        moved=true;
      }
    }
    for(const n of nodes){
      const right=n.y+n.r>height-176 ? 60 : 12;
      n.x=T.MathUtils.clamp(n.x,12+n.r,width-right-n.r);
      n.y=T.MathUtils.clamp(n.y,56+n.r,height-84-n.r);
    }
    if(!moved && pass>0) break;
  }
  return nodes.map(n=>new T.Vector3((n.x-width/2)/n.px,(height/2-n.y)/n.px,n.z));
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
    raw: boolean;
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
  density,
  active,
  onPick,
  rows,
  select,
}: {
  c: Cluster;
  pos: T.Vector3;
  density: number;
  active: boolean;
  onPick: (id: string) => void;
} & Samples) {
  const ref = useRef<T.Group>(null!),
    cloud = useRef<T.Points>(null!),
    ring = useRef<T.Mesh>(null!);
  const [hover, setHover] = useState(false);
  const color = tint(c),
    radius = density * radiusOf(c);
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
  raw,
  labels,
  rows,
  select,
}: WorldProps) {
  const { size } = useThree(),
    root = useRef<T.Group>(null!);

  const aspect = size.width / size.height;
  const dense = groups.length>=9 && !raw;
  const {stepX,stepY}=grid(size.width,size.height,groups.length);
  const available = Math.max(6,Math.min(stepX-10,stepY-44)/2);
  const peak = Math.max(1,...groups.map(c=>radiusOf(c)*size.height/
    (2*Math.tan(fov*Math.PI/360)*(eye-c.xyz[2]*3.2))));
  const density = dense ? Math.min(1,available/(1.22*peak)) :
    Math.min(1, Math.sqrt(6.6 * aspect / Math.max(1,groups.length)));
  const labelWidth = (dense ? Math.max(70, Math.floor(stepX - 10)) : 190) + "px";
  const pos = useMemo(
    () => arrange(groups, size.width, size.height, density, raw),
    [groups,size.width,size.height,density,raw],
  );

  const lastLayout = useRef("");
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
    if (!groups.length || !labels.current[groups[0].id]) {
      lastLayout.current="";
      return;
    }
    const buttons = groups.map(c=>labels.current[c.id]);
    const parent = buttons[0]?.parentElement;
    if (parent && parent.style.getPropertyValue("--label-width") !== labelWidth)
      parent.style.setProperty("--label-width", labelWidth);
    const legend = parent?.querySelector<HTMLElement>(".legend");
    const disks = groups.map((c,i)=>{
      const center=scene.children[i].getWorldPosition(new T.Vector3());
      const depth=camera.position.z-center.z;
      center.project(camera);
      // Reserve space for the rim and breathing animation, not just the core.
      const radius = radiusOf(c)*density;
      const r = Math.ceil(1.17*radius*size.height*camera.projectionMatrix.elements[5]/(2*depth));
      return {
        x:(1+center.x)*size.width/2,
        y:(1-center.y)*size.height/2,
        r:center.z>1 || center.z< -1 ? 0 : r,
      };
    });
    const legendHeight=legend?.offsetHeight ?? 42;
    const signature=[size.width,size.height,legendHeight,active,...disks.map(
      (d,i)=>groups[i].id+":"+Math.round(d.x)+":"+Math.round(d.y)+":"+d.r+
        ":"+buttons[i]?.offsetWidth+":"+buttons[i]?.offsetHeight
    )].join("|");
    if (signature===lastLayout.current && buttons[0]?.style.visibility) return;
    lastLayout.current=signature;
    placeLabels(disks,buttons,groups.findIndex(c=>c.id===active),
      size.width,size.height,legendHeight);
  });
  return (
    <>

      <group ref={root}>
        {groups.map((c, i) => (
          <Orb
            key={c.id}
            c={c}
            pos={pos[i]}
            density={density}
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
  const [raw, setRaw] = useState(false);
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
    <section className={"space card" + (full ? " fullscreen" : "") + (!raw && props.groups.length>=9 ? " dense-map" : "")}>
      <div
        className="sky"
        tabIndex={0}
        role="group"
        aria-label="Карта кластеров. Стрелки вращают карту, плюс и минус меняют масштаб, Home возвращает обзор"
        onKeyDown={(e) => {
          if (e.altKey || e.ctrlKey || e.metaKey) return;
          switch (e.key) {
            case "ArrowLeft": view.current.x -= 0.15; break;
            case "ArrowRight": view.current.x += 0.15; break;
            case "ArrowUp": view.current.y -= 0.15; break;
            case "ArrowDown": view.current.y += 0.15; break;
            case "+":
            case "=": zoom(1.3); break;
            case "-": zoom(1 / 1.3); break;
            case "Home": view.current = initial(); break;
            default: return;
          }
          e.preventDefault();
        }}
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
          camera={{ position: [0, 0, eye], fov }}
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
            raw={raw}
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
            aria-label={c.title + ", P" + c.priority + ", событий " + c.count}
            title={c.title + " · P" + c.priority + " · " + num(c.count) + " событий"}
            ref={(el) => {
              if (el) labels.current[c.id] = el;
              else delete labels.current[c.id];
            }}
            onClick={() => pick(c.id)}
          >
            <i style={{ background: tint(c) }} />
            <span>{c.title}</span>
            <b>{num(c.count)}</b>
          </button>
        ))}
      <div className="map-title">
        <Box size={17} />
        3D-карта <span>/</span>{" "}
        <small>
          {raw ? "t-SNE · исходная" : rows.length
            ? "Логи · " + rows.length
            : props.params.includes("mode=projected")
              ? "t-SNE · 3D"
              : "SBERT · 384D"}
          {!raw && props.groups.length>=9 && <span className="layout-tag"> · по рядам</span>}
        </small>
      </div>
      {chosen && (
        <EventCard chosen={chosen} close={() => setChosen(undefined)} />
      )}
      <div className="map-tools">
        <button
          aria-pressed={raw}
          title={raw ? "Раздвинуть сферы для чтения" : "Исходная проекция t-SNE без раздвижения сфер"}
          onClick={()=>setRaw(!raw)}
        ><Axis3D/></button>
        <button
          title="Подписи" aria-pressed={names}
          className={names ? "lit" : ""}
          onClick={() => setNames(!names)}
        >
          <Tags />
        </button>
        <button title={full ? "Выйти из полноэкранного режима" : "Во весь экран"} onClick={() => setFull(!full)}>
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
