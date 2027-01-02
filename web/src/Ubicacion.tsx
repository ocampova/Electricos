import { Image, MapPin, Trash2, Undo2 } from "lucide-react";
import { type FormEvent, type MouseEvent, useCallback, useEffect, useRef, useState } from "react";
import { ErrorApi, pedir, type Proyecto } from "./api";
import { Alerta, contar, mensaje } from "./comun";

type Punto = [number, number]; // metros desde el centro, con el norte hacia arriba
interface Datos {
  obra: string | null;
  propietario: string | null;
  cedula: string | null;
  profesional: string | null;
  carne: string | null;
  provincia: string | null;
  canton: string | null;
  distrito: string | null;
  senas: string | null;
  catastro: string | null;
  finca: string | null;
  coordenadas: string | null;
  ancho_m: number;
  lote: Punto[];
  vias: { nombre: string; puntos: Punto[] }[];
  referencias: { nombre: string; punto: Punto }[];
}
type Respuesta = Datos & { crtm05: Punto | null; escala: number };
type Modo = "calle" | "lote" | "referencia" | "regla" | "casa";
/** El mapa que se calca. Solo vive en esta pestaña: nunca se envía. */
interface Mapa { url: string; proporcion: number; ancho: number; centro: Punto }

const PROVINCIAS = ["San José", "Alajuela", "Cartago", "Heredia", "Guanacaste", "Puntarenas", "Limón"];
const ANCHOS = [100, 200, 400, 1000];
const GUIA: Record<Modo, string> = {
  calle: "Toque el centro de la calle, punto por punto. Al llegar al final, toque «Terminar la calle».",
  lote: "Toque las esquinas del lote. Al terminar, toque «Cerrar el lote».",
  referencia: "Toque un lugar conocido, como una escuela o una iglesia, y póngale nombre.",
  regla: "El mapa trae una regla con una medida, casi siempre abajo a la derecha. Toque sus dos extremos.",
  casa: "Ahora toque la casa en el mapa. Quedará en el centro.",
};
const lista = (q: Punto[]) => q.map(([x, y]) => `${x},${-y}`).join(" ");
const datosDe = ({ crtm05: _, escala: __, ...d }: Respuesta): Datos => d;
const metros = (v: number) => v.toLocaleString("es-CR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Lo que hay de un punto a la calle más cercana. */
function aLaCalle(q: Punto, d: Datos): number {
  let m = Infinity;
  for (const { puntos } of d.vias)
    for (let i = 1; i < puntos.length; i++) {
      const [a, b] = [puntos[i - 1], puntos[i]], dx = b[0] - a[0], dy = b[1] - a[1];
      const t = Math.max(0, Math.min(1, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / (dx * dx + dy * dy || 1)));
      m = Math.min(m, Math.hypot(q[0] - a[0] - t * dx, q[1] - a[1] - t * dy));
    }
  return m;
}
/** El rótulo del lote va al lado que quede libre de calles, como en la lámina. */
function alLado(d: Datos, letra: number, media: number): Punto {
  const xs = d.lote.map((q) => q[0]), ys = d.lote.map((q) => q[1]), w = letra * 3;
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const lados: Punto[] = [[(x0 + x1) / 2, y1 + letra], [(x0 + x1) / 2, y0 - letra], [x1 + letra / 2 + w, (y0 + y1) / 2], [x0 - letra / 2 - w, (y0 + y1) / 2]];
  const libre = ([x, y]: Punto) => Math.min(letra, ...[-1, -0.5, 0, 0.5, 1].map((k) => aLaCalle([x + k * w, y], d) - media - letra / 2));
  return lados.reduce((m, q) => (libre(q) > libre(m) + 0.01 ? q : m));
}

export function Ubicacion({ p, cargar, fallo }: { p: Proyecto; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
  const [antes, setAntes] = useState<Respuesta | null>(null);
  const [d, setD] = useState<Datos | null>(null);
  const [modo, setModo] = useState<Modo>("calle");
  const [trazo, setTrazo] = useState<Punto[]>([]);
  const [mapa, setMapa] = useState<Mapa | null>(null);
  const [largo, setLargo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const nombres = useRef<HTMLUListElement>(null);
  const enfocar = useRef<string | null>(null);

  const conError = useCallback((e: unknown) => (e instanceof ErrorApi && e.estado === 401 ? fallo(e) : setError(mensaje(e))), [fallo]);
  useEffect(() => {
    pedir<Respuesta>("GET", `/proyectos/${p.id}/ubicacion`).then((x) => {
      setAntes(x);
      setD(datosDe(x));
    }, conError);
  }, [p.id, conError]);
  const sucio = !!antes && !!d && (trazo.length > 0 || JSON.stringify(datosDe(antes)) !== JSON.stringify(d));
  useEffect(() => {
    if (!sucio) return;
    const avisar = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", avisar);
    return () => removeEventListener("beforeunload", avisar);
  }, [sucio]);
  useEffect(() => () => { if (mapa) URL.revokeObjectURL(mapa.url); }, [mapa?.url]);
  // Lo recién dibujado pide su nombre.
  useEffect(() => {
    if (!enfocar.current) return;
    nombres.current?.querySelector<HTMLInputElement>(`[data-id="${enfocar.current}"]`)?.focus({ preventScroll: true });
    enfocar.current = null;
  });

  if (!d || !antes)
    return (
      <main className="pagina" aria-busy={!error}>
        {error ? <Alerta>{error}</Alerta> : <p role="status">Cargando…</p>}
        <a href={`#/proyecto/${p.id}`}>Volver al proyecto</a>
      </main>
    );
  const poner = (c: Partial<Datos>) => setD({ ...d, ...c });
  const texto = (k: "obra" | "canton" | "distrito" | "senas" | "catastro" | "finca" | "propietario" | "cedula" | "profesional" | "carne", nombre: string, max: number, ejemplo?: string) => (
    <label className={k === "senas" ? "ancho" : undefined}>
      {nombre}
      <input value={d[k] ?? ""} maxLength={max} placeholder={ejemplo} onChange={(e) => poner({ [k]: e.target.value.trim() ? e.target.value : null })} />
    </label>
  );

  const terminado = (): Datos => {
    if (modo === "calle" && trazo.length > 1) return { ...d, vias: [...d.vias, { nombre: "", puntos: trazo }] };
    if (modo === "lote" && trazo.length > 2) return { ...d, lote: trazo };
    return d;
  };
  const terminar = () => {
    const n = terminado();
    if (n.vias.length > d.vias.length) enfocar.current = `v${d.vias.length}`;
    setD(n);
    setTrazo([]);
  };
  const cambiarModo = (m: Modo) => {
    terminar();
    enfocar.current = null;
    setModo(m);
  };
  const tocar = (e: MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect(), k = d.ancho_m / r.width;
    const q: Punto = [Math.round((e.clientX - r.left - r.width / 2) * k * 10) / 10, Math.round((r.top + r.height / 2 - e.clientY) * k * 10) / 10];
    if (modo === "referencia") {
      enfocar.current = `r${d.referencias.length}`;
      poner({ referencias: [...d.referencias, { nombre: "", punto: q }] });
    } else if (modo === "casa" && mapa) {
      setMapa({ ...mapa, centro: [mapa.centro[0] - q[0], mapa.centro[1] - q[1]] });
      setModo("calle");
    } else if (modo === "regla") setTrazo(trazo.length < 2 ? [...trazo, q] : [q]);
    else setTrazo([...trazo, q]);
  };
  const abrirMapa = (a: File) => {
    const url = URL.createObjectURL(a), img = new window.Image();
    img.onload = () => {
      terminar();
      setError(null);
      setMapa({ url, proporcion: img.naturalHeight / img.naturalWidth, ancho: d.ancho_m * Math.min(1, img.naturalWidth / img.naturalHeight), centro: [0, 0] });
      setLargo("");
      setModo("regla");
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      setError("Ese archivo no es una imagen");
    };
    img.src = url;
  };
  const medir = () => {
    const m = Number(largo), [a, b] = trazo;
    if (!mapa || !(m > 0) || !b) return;
    const k = m / Math.hypot(a[0] - b[0], a[1] - b[1]);
    setMapa({ ...mapa, ancho: mapa.ancho * k, centro: [0, 0] });
    setTrazo([]);
    setModo("casa");
  };
  const guardar = async (e: FormEvent) => {
    e.preventDefault();
    const n = terminado();
    if (n.referencias.some((r) => !r.nombre.trim())) return setError("Falta el nombre de un lugar de referencia. Póngaselo o quítelo");
    setOcupado(true);
    setError(null);
    try {
      await pedir("PUT", `/proyectos/${p.id}/ubicacion`, n);
      setTrazo([]);
      await cargar();
      location.hash = `#/proyecto/${p.id}`;
    } catch (x) {
      conError(x);
      setOcupado(false);
    }
  };

  const A = d.ancho_m, letra = A * 0.024, calle = A * 0.035;
  const rotulo = d.lote.length ? alLado(d, letra, calle / 2) : null;
  const ajustando = modo === "regla" || modo === "casa";
  return (
    <main className="pagina datos lugar">
      <h1>Cajetín y ubicación</h1>
      <p className="suave">Todo es opcional: lo que deje vacío sale en blanco. Solo aparece en el plano y en la memoria de cálculo.</p>
      <form onSubmit={guardar}>
        <details className="parte" open>
          <summary><h2>Cajetín</h2><span className="menor">{d.propietario ? "Con propietario" : "Falta el propietario"}</span></summary>
          <div className="campos">
            {texto("obra", "Proyecto", 200)}
            {texto("propietario", "Propietario", 120)}
            {texto("cedula", "Cédula", 60)}
            {texto("catastro", "Plano catastrado", 60)}
            {texto("finca", "Folio real (finca)", 60)}
            {texto("profesional", "Profesional responsable", 120)}
            {texto("carne", "Carné del CFIA", 60)}
          </div>
        </details>

        <details className="parte">
          <summary><h2>Dirección</h2><span className="menor">{[d.distrito, d.canton, d.provincia].filter(Boolean).join(", ") || "Sin llenar"}</span></summary>
          <div className="campos">
            <label className="ancho">
              Coordenadas
              <input value={d.coordenadas ?? ""} maxLength={600} placeholder="9.9333, -84.0833" onChange={(e) => poner({ coordenadas: e.target.value.trim() ? e.target.value : null })} />
              <span className="menor">
                {antes.crtm05 && antes.coordenadas === d.coordenadas
                  ? `En CRTM05: este ${metros(antes.crtm05[0])} m, norte ${metros(antes.crtm05[1])} m.`
                  : "En Google Maps, haga clic derecho sobre la casa y copie los dos números. Se convierten solos a CRTM05, que es lo que pide el CFIA."}
              </span>
            </label>
            <label>
              Provincia
              <select value={d.provincia ?? ""} onChange={(e) => poner({ provincia: e.target.value || null })}>
                <option value="">Elija una</option>
                {PROVINCIAS.map((x) => <option key={x}>{x}</option>)}
              </select>
            </label>
            {texto("canton", "Cantón", 60)}
            {texto("distrito", "Distrito", 60)}
            {texto("senas", "Dirección", 200, "100 m norte de la escuela")}
          </div>
        </details>

        <details className="parte">
          <summary><h2>Croquis de las calles</h2><span className="menor">{d.vias.length || d.lote.length ? [d.vias.length && contar(d.vias.length, "calle", "calles"), d.lote.length && "lote"].filter(Boolean).join(" y ") : "Sin dibujar"}</span></summary>
          <p className="menor">Con las coordenadas y este croquis se hace la lámina de ubicación. No hace falta si el plano arquitectónico ya la trae.</p>
          <div className="croquis">
            <div>
              <div className="acciones">
                {([["calle", "Calle"], ["lote", d.lote.length ? "Lote de nuevo" : "Lote"], ["referencia", "Lugar conocido"]] as [Modo, string][]).map(([m, nombre]) => (
                  <button type="button" key={m} aria-pressed={modo === m} onClick={() => cambiarModo(m)}>{nombre}</button>
                ))}
                <label className="boton">
                  <Image aria-hidden />
                  {mapa ? "Otro mapa" : "Calcar un mapa"}
                  <input type="file" accept="image/*" onChange={(e) => { if (e.target.files?.[0]) abrirMapa(e.target.files[0]); e.target.value = ""; }} />
                </label>
                {mapa && <button type="button" onClick={() => { setMapa(null); if (ajustando) cambiarModo("calle"); }}>Quitar el mapa</button>}
              </div>
              <p className="menor indicacion" role="status">{GUIA[modo]}</p>
              <svg viewBox={`${-A / 2} ${-A / 2} ${A} ${A}`} onClick={tocar} role="img" aria-label="Croquis de la ubicación">
                {mapa && <image href={mapa.url} width={mapa.ancho} height={mapa.ancho * mapa.proporcion} x={mapa.centro[0] - mapa.ancho / 2} y={-mapa.centro[1] - (mapa.ancho * mapa.proporcion) / 2} preserveAspectRatio="none" />}
                {/* Primero todos los bordes y después todos los rellenos: los cruces quedan abiertos. */}
                {!ajustando && [["borde", calle], ["dentro", calle * 0.88]].map(([c, w]) => d.vias.map((v, i) => <polyline key={`${c}${i}`} className={c as string} points={lista(v.puntos)} strokeWidth={w} />))}
                {!ajustando && d.vias.map((v, i) => {
                  const k = v.puntos.slice(1).reduce((m, q, j) => (Math.hypot(q[0] - v.puntos[j][0], q[1] - v.puntos[j][1]) > Math.hypot(v.puntos[m + 1][0] - v.puntos[m][0], v.puntos[m + 1][1] - v.puntos[m][1]) ? j : m), 0);
                  const [a, b] = [v.puntos[k], v.puntos[k + 1]], x = (a[0] + b[0]) / 2, y = -(a[1] + b[1]) / 2;
                  let g = (Math.atan2(a[1] - b[1], b[0] - a[0]) * 180) / Math.PI;
                  if (g > 90) g -= 180;
                  else if (g <= -90) g += 180;
                  return <text key={i} x={x} y={y} fontSize={letra} transform={`rotate(${g} ${x} ${y})`} textAnchor="middle" dominantBaseline="central">{v.nombre.toUpperCase()}</text>;
                })}
                {!ajustando && d.lote.length > 0 && <polygon className="lote" points={lista(d.lote)} />}
                {!ajustando && rotulo && <text x={rotulo[0]} y={-rotulo[1]} fontSize={letra} textAnchor="middle" dominantBaseline="central">PROYECTO</text>}
                {!ajustando && d.referencias.map((r, i) => (
                  <g key={i}>
                    <circle cx={r.punto[0]} cy={-r.punto[1]} r={A * 0.007} />
                    <text x={r.punto[0] + A * 0.014} y={-r.punto[1]} fontSize={letra} dominantBaseline="central">{r.nombre.toUpperCase()}</text>
                  </g>
                ))}
                {!d.lote.length && !ajustando && <path className="cruz" d={`M${-A * 0.015} 0H${A * 0.015}M0 ${-A * 0.015}V${A * 0.015}`} />}
                {trazo.length > 0 && <polyline className="trazo" points={lista(trazo)} />}
                {trazo.map((q, i) => <circle key={i} className="punto" cx={q[0]} cy={-q[1]} r={A * 0.008} />)}
                <path className="norte" d={`M${A * 0.455} ${-A * 0.4}l${-A * 0.015} ${A * 0.013}L${A * 0.455} ${-A * 0.44}l${A * 0.015} ${A * 0.053}z`} />
                <text x={A * 0.455} y={-A * 0.45} fontSize={letra} textAnchor="middle">N</text>
              </svg>
              {modo === "regla" ? trazo.length === 2 && (
                <div className="acciones medida">
                  <label>
                    ¿Cuántos metros dice la regla?
                    <input type="number" min={1} step="any" inputMode="decimal" autoFocus value={largo} onChange={(e) => setLargo(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); medir(); } }} />
                  </label>
                  <button type="button" className="principal" disabled={!(Number(largo) > 0)} onClick={medir}>Usar esa medida</button>
                </div>
              ) : trazo.length > 0 && (
                <div className="acciones">
                  <button type="button" className="principal" disabled={trazo.length < (modo === "lote" ? 3 : 2)} onClick={terminar}>{modo === "lote" ? "Cerrar el lote" : "Terminar la calle"}</button>
                  <button type="button" onClick={() => setTrazo(trazo.slice(0, -1))}><Undo2 aria-hidden />Quitar el último punto</button>
                </div>
              )}
            </div>
            <div className="partes">
              <label>
                Cuánto abarca el croquis
                <select value={d.ancho_m} onChange={(e) => poner({ ancho_m: Number(e.target.value) })}>
                  {ANCHOS.map((a) => <option key={a} value={a}>{a} m, escala 1:{(a * 5) / 2}</option>)}
                </select>
              </label>
              {!mapa && !d.vias.length && <p className="menor">Lo más fácil es calcar: haga una captura de pantalla del mapa, con la casa y la regla a la vista, y tóquela con «Calcar un mapa». La imagen no sale de su computadora.</p>}
              <ul ref={nombres}>
                {d.vias.map((v, i) => (
                  <li key={`v${i}`}>
                    <input data-id={`v${i}`} value={v.nombre} maxLength={60} placeholder="Nombre de la calle" aria-label={`Nombre de la calle ${i + 1}`}
                      onChange={(e) => poner({ vias: d.vias.map((x, j) => (j === i ? { ...x, nombre: e.target.value } : x)) })} />
                    <button type="button" className="icono" aria-label={`Quitar ${v.nombre || `la calle ${i + 1}`}`} title="Quitar" onClick={() => poner({ vias: d.vias.filter((_, j) => j !== i) })}><Trash2 aria-hidden /></button>
                  </li>
                ))}
                {d.referencias.map((r, i) => (
                  <li key={`r${i}`}>
                    <input data-id={`r${i}`} value={r.nombre} maxLength={60} placeholder="Nombre del lugar" aria-label={`Nombre del lugar ${i + 1}`}
                      onChange={(e) => poner({ referencias: d.referencias.map((x, j) => (j === i ? { ...x, nombre: e.target.value } : x)) })} />
                    <button type="button" className="icono" aria-label={`Quitar ${r.nombre || `el lugar ${i + 1}`}`} title="Quitar" onClick={() => poner({ referencias: d.referencias.filter((_, j) => j !== i) })}><Trash2 aria-hidden /></button>
                  </li>
                ))}
                {d.lote.length > 0 && (
                  <li>
                    <span><MapPin aria-hidden /> Lote del proyecto</span>
                    <button type="button" className="icono" aria-label="Quitar el lote" title="Quitar" onClick={() => poner({ lote: [] })}><Trash2 aria-hidden /></button>
                  </li>
                )}
              </ul>
            </div>
          </div>
        </details>
        <div className="guardar">
          <Alerta>{error}</Alerta>
          <div className="acciones">
            <button className="principal" disabled={ocupado || !!p.entrega}>{ocupado ? "Guardando…" : "Guardar"}</button>
          </div>
        </div>
      </form>
    </main>
  );
}
