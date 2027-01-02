import { AppWindow, Check, CircleCheck, CircleX, Combine, DoorOpen, MousePointer2, Pentagon, RectangleHorizontal, Scissors, Sparkles, Trash2, Undo2, X } from "lucide-react";
import { type FormEvent, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { type Diagnostico, type Dibujo, ErrorApi, pedir, type Proyecto, type Punto, type Revision, type Segunda, type Sugerencia, type TipoAbertura, type Zona } from "./api";
import { Alerta, type Asunto, Atras, Mas, Opcion, Plantas, PorRevisar, contar, enCurso, fecha, mensaje } from "./comun";
import { type Encima, Lienzo } from "./Lienzo";
import { alSegmento, area, centro, COMUN, contiene, distancia, extremos, marco, nombreTipo, nombreUnidad, unidadesDe } from "./plano";

interface Recinto {
  id: string;
  nivel_id: string;
  tipo: string | null;
  exterior: boolean | null;
  /** El apartamento, en un edificio. */
  unidad: string | null;
  poligono: Punto[];
}
interface Abertura {
  id: string;
  nivel_id: string;
  tipo: TipoAbertura;
  extremos: [Punto, Punto];
}
interface Edicion {
  niveles: { id: string; nombre: string; escala_confirmada: boolean }[];
  recintos: Recinto[];
  aberturas: Abertura[];
}
type Herramienta = "elegir" | "recinto" | "dividir" | "unir" | "escala" | TipoAbertura;

const ABERTURAS: Record<TipoAbertura, string> = { puerta: "Puerta", ventana: "Ventana", vano: "Paso sin puerta" };
const COLOR = { puerta: "#ff9f7a", ventana: "#8cc4ff", vano: "#f3b95f" };
const GUIA: Partial<Record<Herramienta, [string, string]>> = {
  recinto: ["Marque la primera esquina del cuarto", "Siga con las demás esquinas. Toque la primera para cerrar."],
  dividir: ["Marque un punto en una pared del cuarto elegido", "Marque el punto de enfrente"],
  unir: ["Toque el cuarto vecino que quiere unir", ""],
  puerta: ["Marque un lado de la puerta", "Marque el otro lado"],
  ventana: ["Marque un lado de la ventana", "Marque el otro lado"],
  vano: ["Marque un lado del paso", "Marque el otro lado"],
  escala: ["Marque el inicio de una medida que conozca", "Marque el final"],
};
/** El aviso en una línea y, si hace falta, su explicación. */
const AVISOS: Record<string, [string, string?]> = {
  sin_capas_de_muros: ["Compruebe bien los muros", "Las capas del plano no dicen cuáles líneas son muros. Se dedujo por la forma."],
  sin_recintos: ["No se encontraron cuartos cerrados", "Dibújelos con «Cuarto», en la barra del plano."],
  muy_grande: ["El dibujo tiene demasiadas líneas", "No se pudo reconocer. Límpielo en AutoCAD con PURGE y OVERKILL, y súbalo otra vez."],
  vacio: ["El modelo está vacío"],
  casa_parecida: ["Esta planta se parece a otra", "Si es otra versión de la casa, deje solo la que se va a construir: quite la otra en «Más opciones», con «No es una planta»."],
};
const SIN_OCULTAS = new Set<string>();
const SIN_MARCAS: Zona[] = [];
const numero = (v: number, d = 2) => v.toLocaleString("es-CR", { maximumFractionDigits: d, minimumFractionDigits: 0 });
export const nuevoId = () => `w${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
/** Un color por apartamento; se repiten después del sexto. */
const DE_UNIDAD = ["124 224 211", "140 180 255", "214 160 255", "150 220 120", "255 160 190", "120 210 250"];
const colorDe = (u: string | null) => (u === COMUN ? "200 208 214" : DE_UNIDAD[u ? (u.charCodeAt(0) - 65) % DE_UNIDAD.length : 0]);
const LETRAS = [..."ABCDEFGHIJKLMNOPQRST"];
const porRevisar = (r: Recinto) => r.tipo === null || r.exterior === null;

const aEdicion = (r: Revision): Edicion => ({
  niveles: r.niveles.map((n) => ({ id: n.id, nombre: n.nombre, escala_confirmada: n.metros_por_unidad.estado === "confirmado" })),
  recintos: r.recintos.map((x) => ({ id: x.id, nivel_id: x.nivel_id, tipo: x.tipo.valor, exterior: x.exterior.valor, unidad: x.unidad.valor, poligono: x.poligono })),
  aberturas: r.aberturas.map((x) => ({ id: x.id, nivel_id: x.nivel_id, tipo: x.tipo, extremos: x.extremos })),
});

/** El dibujo y su posición; se vuelve a pedir solo si cambia el archivo. */
export function useDibujo(archivo: string | undefined, fallo: (e: unknown) => void) {
  const [d, setD] = useState<{ archivo: string; dibujo: Dibujo; origen: Punto } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!archivo) return;
    let vigente = true;
    setError(null);
    Promise.all([pedir<Dibujo>("GET", `/archivos/${archivo}/dibujo`), pedir<Diagnostico>("GET", `/archivos/${archivo}/diagnostico`)]).then(
      ([dibujo, { origen }]) => {
        if (!vigente) return;
        if (origen) setD({ archivo, dibujo, origen });
        else setError("Este plano se analizó con una versión anterior. Analícelo de nuevo desde el proyecto.");
      },
      (e) => (e instanceof ErrorApi && e.estado === 401 ? fallo(e) : vigente && setError(mensaje(e))),
    );
    return () => {
      vigente = false;
    };
  }, [archivo, fallo]);
  return { d: d?.archivo === archivo ? d : null, error };
}

/** Pide la clave otra vez: aprobar queda a nombre de una persona. */
export function Aprobar({ titulo, cerrar, aprobar, extra, children }: { titulo: string; extra?: ReactNode; cerrar: () => void; aprobar: (clave: string) => Promise<void>; children: ReactNode }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  useEffect(() => dialogo.current?.showModal(), []);
  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const clave = String(new FormData(e.currentTarget).get("clave"));
    setOcupado(true);
    setError(null);
    try {
      await aprobar(clave);
    } catch (x) {
      setError(mensaje(x));
      setOcupado(false);
    }
  };
  return (
    <dialog ref={dialogo} onClose={cerrar} aria-labelledby="titulo-aprobar">
      <form onSubmit={enviar}>
        <h2 id="titulo-aprobar">{titulo}</h2>
        <p>{children} Queda registrado con su nombre y la fecha. Si después cambia algo, habrá que aprobar de nuevo.</p>
        <label>
          Su clave
          <input name="clave" type="password" autoComplete="current-password" required autoFocus maxLength={200} />
        </label>
        {extra}
        <Alerta>{error}</Alerta>
        <div className="acciones">
          <button className="principal" disabled={ocupado}>
            {ocupado ? "Aprobando…" : "Aprobar"}
          </button>
          <button type="button" onClick={() => dialogo.current?.close()}>
            Cancelar
          </button>
        </div>
      </form>
    </dialog>
  );
}

/** Lo que el asistente cree que está mal. Cada sugerencia se acepta o se descarta; sin eso, nada cambia. */
function SegundaRevision({ de, sugerencias, nombre, ocupado, mirar, aceptar, descartar, repetir }: {
  de: Segunda[string]; sugerencias: Sugerencia[]; nombre: (id: string) => string; ocupado: boolean;
  mirar: (s: Sugerencia) => void; aceptar: (s: Sugerencia) => void; descartar: (s: Sugerencia) => void; repetir: () => void;
}) {
  const titulo = (s: Sugerencia) => {
    const [a, b] = s.recintos.map(nombre);
    if (s.accion === "nombrar") return `${a}: parece ${nombreTipo(s.tipo).toLowerCase()}`;
    if (s.accion === "unir") return `${a} y ${b.toLowerCase()} parecen un solo cuarto${s.tipo ? `: ${nombreTipo(s.tipo).toLowerCase()}` : ""}`;
    if (s.accion === "dividir") return `${a}: parecen dos cuartos`;
    if (s.accion === "quitar") return `${a}: parece que no es un cuarto`;
    return `Puede faltar un cuarto${s.tipo ? `: ${nombreTipo(s.tipo).toLowerCase()}` : ""}`;
  };
  const enMarcha = de.estado === "pendiente" || de.estado === "en_curso";
  return (
    <section className="segunda" aria-labelledby="segunda" aria-busy={enMarcha}>
      <h2 id="segunda"><Sparkles aria-hidden />Segunda revisión con IA</h2>
      {enMarcha ? (
        <p className="menor" role="status">Mirando los cuartos… Puede seguir trabajando.</p>
      ) : de.estado === "fallido" ? (
        <p className="menor">No se pudo hacer. <button className="enlace" disabled={ocupado} onClick={repetir}>Probar de nuevo</button></p>
      ) : !sugerencias.length ? (
        <p className="menor">Nada más por sugerir en esta planta. Dé usted la última mirada.</p>
      ) : (
        <ul>
          {sugerencias.map((s) => (
            <li key={s.id}>
              <button className="enlace" onClick={() => mirar(s)} title="Ver en el plano">{titulo(s)}</button>
              <p className="menor">{s.motivo}</p>
              <div className="acciones">
                {s.accion === "dividir" || s.accion === "falta" ? (
                  <button onClick={() => aceptar(s)}>{s.accion === "falta" ? <Pentagon aria-hidden /> : <Scissors aria-hidden />}{s.accion === "falta" ? "Dibujarlo" : "Dividirlo"}</button>
                ) : (
                  <button onClick={() => aceptar(s)}><Check aria-hidden />Aceptar</button>
                )}
                <button disabled={ocupado} onClick={() => descartar(s)}><X aria-hidden />No</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function Recintos({ p, admin, cargar, fallo }: { p: Proyecto; admin: boolean; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
  const [r, setR] = useState<Revision | null>(null);
  const [ed, setEd] = useState<Edicion | null>(null);
  const [pasado, setPasado] = useState<Edicion[]>([]);
  const [nivelId, setNivelId] = useState<string | null>(null);
  const [elegido, setElegido] = useState<string | null>(null);
  const [herramienta, setHerramienta] = useState<Herramienta>("elegir");
  const [trazo, setTrazo] = useState<Punto[]>([]); // en unidades del dibujo
  const [cursor, setCursor] = useState<Punto | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [aprobando, setAprobando] = useState(false);
  const [senalados, setSenalados] = useState<string[]>([]); // los de la sugerencia que se está mirando
  const [segunda, setSegunda] = useState<Segunda | null>(null);
  const [varios, setVarios] = useState(false); // la persona dijo que hay varios apartamentos, y todavía no marca ninguno
  const arrastre = useRef<{ id: string; i: number } | null>(null);

  const leyendo = p.archivos.some((a) => enCurso(a.reconocimiento) || (a.rol === "arquitectonico" && enCurso(a.estado)));
  const traer = useCallback(async () => {
    try {
      const nueva = await pedir<Revision>("GET", `/proyectos/${p.id}/recintos`);
      setR(nueva);
      setSegunda(nueva.segunda);
      setEd(aEdicion(nueva));
      setPasado([]);
      setElegido(null);
      setHerramienta("elegir");
      setTrazo([]);
      return nueva;
    } catch (e) {
      if (e instanceof ErrorApi && e.estado === 401) fallo(e);
      else setError(mensaje(e));
    }
  }, [p.id, fallo]);
  useEffect(() => {
    if (!leyendo) traer();
  }, [leyendo, traer]);

  const revisando = !!segunda && Object.values(segunda).some((s) => s.estado === "pendiente" || s.estado === "en_curso");
  useEffect(() => {
    if (!revisando) return;
    let vigente = true;
    const reloj = setInterval(() => {
      // Si falla una consulta se prueba en la siguiente: esto no frena a la persona.
      pedir<Segunda | null>("GET", `/proyectos/${p.id}/recintos/segunda`).then((s) => vigente && setSegunda(s), () => {});
    }, 4000);
    return () => {
      vigente = false;
      clearInterval(reloj);
    };
  }, [revisando, p.id]);

  const sucio = !!r && !!ed && JSON.stringify(aEdicion(r)) !== JSON.stringify(ed);
  useEffect(() => {
    if (!sucio) return;
    const avisar = (e: BeforeUnloadEvent) => e.preventDefault();
    addEventListener("beforeunload", avisar);
    return () => removeEventListener("beforeunload", avisar);
  }, [sucio]);

  const nivel = r?.niveles.find((n) => n.id === nivelId && ed?.niveles.some((x) => x.id === n.id)) ?? r?.niveles.find((n) => ed?.niveles.some((x) => x.id === n.id));
  const { d, error: errorPlano } = useDibujo(nivel?.archivo_id, fallo);
  const m = useMemo(() => (nivel && d ? marco(nivel, d.dibujo, d.origen) : null), [nivel, d]);
  const iman = useMemo(() => (d ? extremos(d.dibujo) : null), [d]);
  const recintos = useMemo(() => ed?.recintos.filter((x) => x.nivel_id === nivel?.id) ?? [], [ed, nivel]);
  const aberturas = useMemo(() => ed?.aberturas.filter((x) => x.nivel_id === nivel?.id) ?? [], [ed, nivel]);
  const unidades = useMemo(() => unidadesDe(ed?.recintos ?? []), [ed]);
  const recinto = recintos.find((x) => x.id === elegido);
  const abertura = aberturas.find((x) => x.id === elegido);
  const avisos = r?.avisos.filter((a) => a.codigo !== "casa_repetida" && (a.nivel_id === null || a.nivel_id === nivel?.id || (a.codigo === "casa_parecida" && a.tipo === nivel?.id)) && (a.codigo !== "casa_parecida" || [a.nivel_id, a.tipo].every((id) => ed?.niveles.some((n) => n.id === id)))) ?? [];
  const deLaPlanta = nivel && segunda?.[nivel.id];
  // Si la persona ya tocó el cuarto, la sugerencia sobra. Al deshacer, vuelve.
  const sugerencias = useMemo(() => {
    if (!r || !ed) return [];
    const [antes, ahora] = [aEdicion(r).recintos, ed.recintos].map((l) => new Map(l.map((x) => [x.id, JSON.stringify([x.tipo, x.poligono])])));
    return (deLaPlanta?.sugerencias ?? []).filter((s) => s.recintos.every((id) => ahora.has(id) && ahora.get(id) === antes.get(id)));
  }, [deLaPlanta, r, ed]);
  const copias = r?.avisos.filter((a) => a.codigo === "casa_repetida" && a.nivel_id === nivel?.id).length ?? 0;

  const cambiar = useCallback(
    (f: (e: Edicion) => Edicion) => {
      if (!ed) return;
      setPasado((v) => [...v.slice(-99), ed]);
      setEd(f(ed));
      setError(null);
    },
    [ed],
  );
  const enRecinto = (id: string, c: Partial<Recinto>) => (e: Edicion) => ({ ...e, recintos: e.recintos.map((x) => (x.id === id ? { ...x, ...c } : x)) });
  const deshacer = () => {
    if (!pasado.length) return;
    setEd(pasado[pasado.length - 1]);
    setPasado(pasado.slice(0, -1));
  };
  const usar = (h: Herramienta) => {
    setHerramienta(h);
    setTrazo([]);
    setCursor(null);
    setError(null);
  };
  const eliminar = (id: string) => {
    cambiar((e) => ({ ...e, recintos: e.recintos.filter((x) => x.id !== id), aberturas: e.aberturas.filter((x) => x.id !== id) }));
    setElegido(null);
  };
  const formas = async (poligonos: Punto[][], corte?: [Punto, Punto]) => {
    try {
      return await pedir<Punto[][]>("POST", `/proyectos/${p.id}/recintos/formas`, { poligonos, corte });
    } catch (e) {
      setError(mensaje(e));
      return null;
    }
  };

  const juntar = async (queda: Recinto, otro: Recinto, tipo = queda.tipo ?? otro.tipo) => {
    const f = await formas([queda.poligono, otro.poligono]);
    if (!f) return;
    cambiar((e) => ({
      ...e,
      recintos: e.recintos.filter((y) => y.id !== otro.id).map((y) =>
        y.id === queda.id ? { ...y, tipo, exterior: tipo && tipo !== y.tipo ? r!.exteriores.includes(tipo) : (y.exterior ?? otro.exterior), poligono: f[0] } : y),
    }));
    usar("elegir");
  };
  const aceptar = (s: Sugerencia) => {
    const [x, y] = s.recintos.map((id) => recintos.find((z) => z.id === id));
    if (!x) return;
    setSenalados([]);
    if (s.accion === "nombrar") cambiar(enRecinto(x.id, { tipo: s.tipo, exterior: !!s.tipo && r!.exteriores.includes(s.tipo) }));
    else if (s.accion === "unir" && y) juntar(x, y, s.tipo ?? undefined);
    else if (s.accion === "quitar") eliminar(x.id);
    else if (s.accion === "dividir") {
      setElegido(x.id);
      usar("dividir");
    } else {
      setElegido(null);
      usar("recinto");
    }
  };

  /** Lleva el punto a una esquina del plano; si no hay, lo alinea con los vecinos. */
  const ajustar = (q: Punto, px: number, vecinos: Punto[]): Punto => {
    const cerca = iman?.(q, 10 * px);
    if (cerca) return cerca;
    const salida: Punto = [...q];
    for (const v of vecinos) for (const i of [0, 1] as const) if (Math.abs(v[i] - q[i]) < 8 * px) salida[i] = v[i];
    return salida;
  };
  const redondear = ([x, y]: Punto): Punto => [Math.round(x * 1000) / 1000, Math.round(y * 1000) / 1000];
  const cerrarRecinto = (puntos: Punto[]) => {
    if (!m || !nivel || puntos.length < 3) return;
    const id = nuevoId();
    cambiar((e) => ({ ...e, recintos: [...e.recintos, { id, nivel_id: nivel.id, tipo: null, exterior: null, unidad: null, poligono: puntos.map((q) => redondear(m.aMetros(q))) }] }));
    usar("elegir");
    setElegido(id);
  };

  const encima: Encima = {
    marcando: herramienta !== "elegir",
    pintar(g, aPx) {
      if (!m) return pintarTrazo();
      const px = (q: Punto) => aPx(m.aDibujo(q));
      const ruta = (puntos: Punto[]) => {
        g.beginPath();
        for (const q of puntos) g.lineTo(...q);
      };
      for (const x of recintos) {
        const color = porRevisar(x) || (unidades.length > 0 && !x.unidad) ? "255 184 77" : colorDe(x.unidad);
        const activo = x.id === elegido || (!elegido && senalados.includes(x.id));
        ruta(x.poligono.map(px));
        g.closePath();
        g.fillStyle = `rgb(${color} / ${activo ? 0.38 : 0.16})`;
        g.strokeStyle = `rgb(${color} / ${activo ? 1 : 0.75})`;
        g.lineWidth = activo ? 2.5 : 1.25;
        g.fill();
        g.stroke();
      }
      g.lineCap = "round";
      for (const a of aberturas) {
        ruta(a.extremos.map(px));
        g.strokeStyle = COLOR[a.tipo];
        g.lineWidth = a.id === elegido ? 8 : 4;
        g.stroke();
      }
      g.lineCap = "butt";
      g.textAlign = "center";
      const puestos: [number, number, number][] = []; // rótulos ya escritos: ninguno tapa a otro
      for (const x of [...recintos].sort((y, z) => area(z.poligono) - area(y.poligono))) {
        const [a, b] = [Math.min(...x.poligono.map((q) => px(q)[0])), Math.max(...x.poligono.map((q) => px(q)[0]))];
        const c = px(centro(x.poligono));
        const nombre = nombreTipo(x.tipo);
        g.font = "600 13px 'Archivo Variable', sans-serif";
        if (g.measureText(nombre).width > b - a) continue; // no cabe: se lee en la lista o al acercarse
        // Con fondo, porque el plano suele traer su propio texto en el centro.
        const ancho = Math.max(x.unidad ? 86 : 56, g.measureText(nombre).width) + 14;
        if (puestos.some(([u, v, w]) => Math.abs(u - c[0]) < (w + ancho) / 2 && Math.abs(v - c[1]) < 40)) continue;
        puestos.push([c[0], c[1], ancho]);
        g.fillStyle = "#0f262b";
        g.beginPath();
        g.roundRect(c[0] - ancho / 2, c[1] - 16, ancho, 38, 5);
        g.fill();
        g.fillStyle = "#fff";
        g.fillText(nombre, c[0], c[1]);
        const texto = `${x.unidad ? `${x.unidad === COMUN ? "Común" : x.unidad} · ` : ""}${numero(area(x.poligono), 1)} m²`;
        g.font = "500 12px 'Archivo Variable', sans-serif";
        g.fillText(texto, c[0], c[1] + 16);
      }
      if (recinto && herramienta === "elegir") {
        g.lineWidth = 2;
        recinto.poligono.forEach((q, i) => {
          const [a, b] = [px(q), px(recinto.poligono[(i + 1) % recinto.poligono.length])];
          g.fillStyle = "#fff";
          g.strokeStyle = "#0f262b";
          g.beginPath();
          g.arc(...a, 6, 0, 7);
          g.fill();
          g.stroke();
          if (distancia(a, b) < 44) return;
          g.fillStyle = "#7ce0d3";
          g.beginPath();
          g.arc((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 4, 0, 7);
          g.fill();
        });
      }
      pintarTrazo();
      function pintarTrazo() {
        if (!trazo.length && !cursor) return;
        g.strokeStyle = g.fillStyle = "#ffe08a";
        g.lineWidth = 2;
        g.beginPath();
        for (const q of cursor && trazo.length ? [...trazo, cursor] : trazo) g.lineTo(...aPx(q));
        g.stroke();
        for (const [i, q] of [...trazo, ...(cursor ? [cursor] : [])].entries()) {
          g.beginPath();
          g.arc(...aPx(q), i === 0 && herramienta === "recinto" && trazo.length > 2 ? 8 : 4, 0, 7);
          g.fill();
        }
      }
    },
    baja(q, px) {
      if (herramienta !== "elegir" || !m || !recinto) return false;
      const puntos = recinto.poligono.map(m.aDibujo);
      const i = puntos.findIndex((v) => distancia(v, q) < 14 * px);
      if (i >= 0) arrastre.current = { id: recinto.id, i };
      else {
        const j = puntos.findIndex((v, k) => {
          const w = puntos[(k + 1) % puntos.length];
          return distancia(v, w) >= 44 * px && distancia([(v[0] + w[0]) / 2, (v[1] + w[1]) / 2], q) < 12 * px;
        });
        if (j < 0) return false;
        const nuevos = [...recinto.poligono];
        nuevos.splice(j + 1, 0, redondear(m.aMetros(q)));
        cambiar(enRecinto(recinto.id, { poligono: nuevos }));
        arrastre.current = { id: recinto.id, i: j + 1 };
        return true;
      }
      cambiar((e) => e);
      return true;
    },
    mueve(q, px, arrastrando) {
      const a = arrastre.current;
      if (arrastrando && a && m) {
        setEd(
          (e) =>
            e && {
              ...e,
              recintos: e.recintos.map((x) => {
                if (x.id !== a.id) return x;
                const n = x.poligono.length;
                const vecinos = [x.poligono[(a.i + n - 1) % n], x.poligono[(a.i + 1) % n]].map(m.aDibujo);
                const lugar = redondear(m.aMetros(ajustar(q, px, vecinos)));
                return { ...x, poligono: x.poligono.map((v, k) => (k === a.i ? lugar : v)) };
              }),
            },
        );
      } else if (herramienta !== "elegir" && herramienta !== "unir") setCursor(ajustar(q, px, trazo));
    },
    suelta() {
      const a = arrastre.current;
      arrastre.current = null;
      if (!a) return;
      // Un vértice soltado sobre su vecino desaparece.
      setEd(
        (e) =>
          e && {
            ...e,
            recintos: e.recintos.map((x) => {
              const n = x.poligono.length;
              const encimado = [1, n - 1].some((k) => distancia(x.poligono[a.i], x.poligono[(a.i + k) % n]) < 0.06);
              return x.id === a.id && n > 3 && encimado ? { ...x, poligono: x.poligono.filter((_, k) => k !== a.i) } : x;
            }),
          },
      );
    },
    toca(q, px) {
      const enMetros = m?.aMetros(q);
      if (herramienta === "elegir" || herramienta === "unir") {
        if (!m || !enMetros) return;
        const o = herramienta === "elegir" && aberturas.find((x) => alSegmento(q, ...(x.extremos.map(m.aDibujo) as [Punto, Punto])) < 9 * px);
        const x = recintos.filter((y) => contiene(y.poligono, enMetros)).sort((y, z) => area(y.poligono) - area(z.poligono))[0];
        if (herramienta === "elegir") return setElegido(o ? o.id : (x?.id ?? null));
        if (!recinto || !x || x.id === recinto.id) return;
        juntar(recinto, x);
        return;
      }
      const punto = ajustar(q, px, trazo);
      setCursor(null);
      if (herramienta === "recinto") {
        if (trazo.length > 2 && distancia(q, trazo[0]) < 16 * px) return cerrarRecinto(trazo);
        return setTrazo([...trazo, punto]);
      }
      if (trazo.length !== 1) return setTrazo([punto]);
      if (herramienta === "escala") return setTrazo([trazo[0], punto]);
      if (!m || !nivel) return;
      const par = [trazo[0], punto].map((v) => redondear(m.aMetros(v))) as [Punto, Punto];
      if (herramienta === "dividir") {
        setTrazo([]);
        if (recinto)
          formas([recinto.poligono], par).then((f) => {
            if (!f) return;
            const id = nuevoId();
            cambiar((e) => ({
              ...e,
              recintos: [...e.recintos.map((y) => (y.id === recinto.id ? { ...y, poligono: f[0] } : y)), { ...recinto, id, tipo: null, exterior: null, poligono: f[1] }],
            }));
            usar("elegir");
            setElegido(id);
          });
        return;
      }
      const id = nuevoId();
      cambiar((e) => ({ ...e, aberturas: [...e.aberturas, { id, nivel_id: nivel.id, tipo: herramienta, extremos: par }] }));
      usar("elegir");
      setElegido(id);
    },
  };

  const teclas = useRef<(e: KeyboardEvent) => void>(() => {});
  teclas.current = (e) => {
    if (aprobando || (e.target as HTMLElement).matches("input, select, textarea")) return;
    if (e.key === "Escape") {
      if (herramienta === "elegir") setElegido(null);
      else usar("elegir");
    } else if (e.key === "Enter" && herramienta === "recinto" && trazo.length > 2) cerrarRecinto(trazo);
    else if ((e.key === "Delete" || e.key === "Backspace") && elegido) eliminar(elegido);
    else if (e.key.toLowerCase() === "z" && (e.ctrlKey || e.metaKey)) deshacer();
    else return;
    e.preventDefault();
  };
  useEffect(() => {
    const oir = (e: KeyboardEvent) => teclas.current(e);
    addEventListener("keydown", oir);
    return () => removeEventListener("keydown", oir);
  }, []);

  const guardar = async () => {
    if (!r || !ed) return;
    await pedir("PUT", `/proyectos/${p.id}/recintos`, { base: r.numero, ...ed });
    const nueva = await traer();
    await cargar();
    return nueva;
  };
  const intentar = async (f: () => Promise<void>) => {
    setOcupado(true);
    setError(null);
    try {
      await f();
    } catch (e) {
      if (e instanceof ErrorApi && e.estado === 401) fallo(e);
      else setError(mensaje(e));
    }
    setOcupado(false);
  };
  const aprobar = async (clave: string) => {
    let sha256 = r!.sha256;
    // Quien aprueba acaba de leer las medidas de la casa: ahí las confirma.
    if (ed!.niveles.some((n) => !n.escala_confirmada)) {
      await pedir("PUT", `/proyectos/${p.id}/recintos`, { base: r!.numero, ...ed, niveles: ed!.niveles.map((n) => ({ ...n, escala_confirmada: true })) });
      sha256 = (await traer())!.sha256;
    }
    await pedir("POST", `/proyectos/${p.id}/aprobaciones`, { sha256, clave });
    await cargar();
    location.hash = `#/proyecto/${p.id}`;
  };
  const volverALeer = (metros?: number, todas = false) =>
    intentar(async () => {
      if ((sucio || r?.autor) && !confirm("Se perderán las correcciones hechas en este plano. ¿Continuar?")) return;
      await pedir("POST", `/archivos/${nivel!.archivo_id}/reconocimiento`, { metros_por_unidad: metros ?? null, todas });
      usar("elegir");
      await cargar();
    });

  const pedirSegunda = () =>
    intentar(async () => {
      const base = sucio ? (await guardar())!.numero : r!.numero;
      await pedir("POST", `/proyectos/${p.id}/recintos/segunda`, { base, nivel_id: nivel!.id });
      setSegunda(await pedir<Segunda | null>("GET", `/proyectos/${p.id}/recintos/segunda`));
    });
  const descartar = (s: Sugerencia) =>
    intentar(async () => {
      setSenalados([]);
      await pedir("POST", `/proyectos/${p.id}/recintos/segunda/${deLaPlanta!.id}/descartar`, { sugerencia: s.id });
      setSegunda((v) => v && { ...v, [nivel!.id]: { ...v[nivel!.id], sugerencias: v[nivel!.id].sugerencias.filter((x) => x.id !== s.id) } });
    });

  const foco = useMemo<Zona | undefined>(() => {
    if (!nivel || !d) return;
    const u = d.dibujo.por_unidad;
    const puntos = m && recintos.length ? recintos.flatMap((x) => x.poligono.map(m.aDibujo)) : nivel.region.map(([x, y]): Punto => [(x - d.origen[0]) * u, (d.origen[1] - y) * u]);
    const [xs, ys] = [puntos.map((q) => q[0]), puntos.map((q) => q[1])];
    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
    // Solo al cambiar de planta: mientras se edita, la vista no se mueve.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nivel?.id, d, !m]);

  const f = nivel?.metros_por_unidad.valor;
  const medida = useMemo(() => ({ valor: (f ?? 1) / (d?.dibujo.por_unidad ?? 1), unidad: f ? "m" : "unidades" }), [f, d]);
  const en = ed?.niveles.find((n) => n.id === nivel?.id);
  const cambiarNivel = (c: Partial<Edicion["niveles"][0]>) => cambiar((e) => ({ ...e, niveles: e.niveles.map((n) => (n.id === nivel!.id ? { ...n, ...c } : n)) }));

  // Lo que falta para aprobar. Los traslapes los comprueba el servidor al guardar.
  const faltan: [string, () => void][] = [];
  for (const n of ed?.niveles ?? []) {
    const suyos = ed!.recintos.filter((x) => x.nivel_id === n.id);
    const donde = ed!.niveles.length > 1 ? ` (${n.nombre})` : "";
    const ir = (id: string | null) => () => {
      setNivelId(n.id);
      setElegido(id);
      usar("elegir");
    };
    if (!r!.niveles.find((x) => x.id === n.id)?.metros_por_unidad.valor) faltan.push([`Indicar cuánto mide el plano${donde}`, ir(null)]);
    if (!suyos.length) faltan.push([`Dibujar al menos un cuarto${donde}`, ir(null)]);
    const sinTipo = suyos.filter(porRevisar);
    if (sinTipo.length) faltan.push([`${contar(sinTipo.length, "cuarto sin nombre", "cuartos sin nombre")}${donde}`, ir(sinTipo[0].id)]);
    const sinUnidad = unidades.length ? suyos.filter((x) => !x.unidad) : [];
    if (sinUnidad.length) faltan.push([`${contar(sinUnidad.length, "cuarto sin apartamento", "cuartos sin apartamento")}${donde}`, ir(sinUnidad[0].id)]);
    if (!sucio)
      for (const t of r!.pendientes)
        if (t.codigo === "se_traslapan" && t.nivel_id === n.id) faltan.push([`Dos cuartos se traslapan${donde}`, ir(t.objetos[0])]);
  }

  const medidas = (nivel_id?: string) => {
    const q = (ed?.recintos ?? []).filter((x) => x.nivel_id === nivel_id && !x.exterior).flatMap((x) => x.poligono);
    const lado = (i: 0 | 1) => numero(Math.max(...q.map((v) => v[i])) - Math.min(...q.map((v) => v[i])), 1);
    return q.length ? `${lado(0)} × ${lado(1)} m` : null;
  };
  const mide = medidas(nivel?.id);
  const volverConTodas = () => volverALeer(nivel!.metros_por_unidad.estado === "confirmado" ? (nivel!.metros_por_unidad.valor ?? undefined) : undefined, true);
  const nombrar = () => {
    const mas = document.getElementById("mas") as HTMLDetailsElement;
    mas.open = true;
    mas.querySelector("input")?.focus();
  };
  const asuntos: Asunto[] = [
    ...faltan.map(([texto, ir]) => ({ texto, ir, bloquea: true })),
    ...(ed && ed.niveles.length > 1 && ed.niveles.some((n) => /^Planta \d+$/.test(n.nombre)) ? [{ texto: "Diga cuál planta es cuál", detalle: <><p>El plano no lo dice, y el tablero va en la más baja.</p><button onClick={nombrar}>Poner el nombre de esta planta</button></> }] : []),
    ...(copias > 0 ? [{ texto: `El plano trae esta casa ${copias + 1} veces`, detalle: <><p>Se diseña solo esta; {copias === 1 ? "la otra copia queda" : "las otras copias quedan"} sin tocar.</p><button onClick={volverConTodas}>Son casas distintas: usar todas</button></> }] : []),
    ...avisos.filter((a) => a.codigo !== "sin_escala" && !(a.codigo === "sin_recintos" && recintos.length)).map((a): Asunto => {
      if (a.codigo === "nombre_sin_recinto") return { texto: `Falta dibujar: ${nombreTipo(a.tipo).toLowerCase()}`, detalle: <p>El plano trae ese nombre, pero no se encontró el contorno del cuarto. Dibújelo con «Cuarto», en la barra del plano.</p> };
      if (a.codigo === "casa_parecida" && a.tipo === a.nivel_id) return { texto: "En este dibujo hay dos casas parecidas", detalle: <p>Si son versiones de la misma, elimine los cuartos de la que no se va a construir.</p> };
      const [texto, detalle] = AVISOS[a.codigo] ?? [a.codigo];
      return { texto, detalle: detalle && <p>{detalle}</p> };
    }),
  ];
  const guia = herramienta === "escala" && trazo.length > 1 ? "Escriba en el panel cuánto mide" : GUIA[herramienta]?.[Math.min(trazo.length, 1)];
  const herramientas: [Herramienta, string, typeof Pentagon][] = [
    ["elegir", "Elegir", MousePointer2],
    ["recinto", "Cuarto", Pentagon],
    ["puerta", "Puerta", DoorOpen],
    ["ventana", "Ventana", AppWindow],
    ["vano", "Paso", RectangleHorizontal],
  ];

  if (leyendo || !r || !ed)
    return (
      <main className="pagina" aria-busy>
        {error ? <Alerta>{error}</Alerta> : <p role="status">{leyendo ? "Buscando cuartos, puertas y ventanas…" : "Cargando los cuartos…"}</p>}
        <a href={`#/proyecto/${p.id}`}>Volver al proyecto</a>
      </main>
    );
  return (
    <main className="visor recintos">
      <h1 className="solo-lector">Cuartos de {p.nombre}</h1>
      <div className="plano">
        {d ? (
          <Lienzo dibujo={d.dibujo} ocultas={SIN_OCULTAS} resaltada={null} marcas={SIN_MARCAS} medida={medida} encima={encima} foco={foco} />
        ) : (
          <div className="sin-plano" role="status">
            <p>{errorPlano ?? "Cargando el plano…"}</p>
          </div>
        )}
        {m && (
          <div className="herramientas dibujar" role="toolbar" aria-label="Agregar al plano">
            {herramientas.map(([h, nombre, Icono]) => (
              <button key={h} aria-pressed={herramienta === h} onClick={() => usar(h)} title={h === "elegir" ? "Elegir y mover esquinas" : `Agregar ${nombre.toLowerCase()}`}>
                <Icono aria-hidden />
                <span>{nombre}</span>
              </button>
            ))}
            <button onClick={deshacer} disabled={!pasado.length} title="Deshacer (Ctrl+Z)">
              <Undo2 aria-hidden />
              <span>Deshacer</span>
            </button>
          </div>
        )}
        {guia && (
          <p className="guia" role="status">
            {guia}
            {herramienta === "recinto" && trazo.length > 2 && <button onClick={() => cerrarRecinto(trazo)}>Cerrar</button>}
            <button onClick={() => usar("elegir")}>Cancelar</button>
          </p>
        )}
      </div>
      <aside aria-label="Cuartos">
        <div className="contenido">
          <Plantas niveles={ed.niveles} actual={nivel?.id} cambiar={(id) => { setNivelId(id); setElegido(null); usar("elegir"); }} />
          {recinto ? (
            <section className="ficha-recinto">
              <Atras ir={() => { setElegido(null); usar("elegir"); }}>Todos los cuartos</Atras>
              <h2>{nombreTipo(recinto.tipo)}</h2>
              <p className="menor">{numero(area(recinto.poligono))} m². Arrastre las esquinas para corregir la forma.</p>
              <label>
                ¿Qué es?
                <select value={recinto.tipo ?? ""} onChange={(e) => cambiar(enRecinto(recinto.id, { tipo: e.target.value || null, exterior: e.target.value ? r.exteriores.includes(e.target.value) : null }))}>
                  <option value="">Elija el tipo</option>
                  {[...new Set([...r.tipos, ...(recinto.tipo ? [recinto.tipo] : [])])].sort((a, b) => nombreTipo(a).localeCompare(nombreTipo(b), "es")).map((t) => (
                    <option key={t} value={t}>{nombreTipo(t)}</option>
                  ))}
                </select>
              </label>
              <label className="opcion">
                <input type="checkbox" checked={recinto.exterior ?? false} onChange={(e) => cambiar(enRecinto(recinto.id, { exterior: e.target.checked }))} />
                Está a la intemperie
              </label>
              {(unidades.length > 0 || varios) && (
                <label>
                  ¿De qué apartamento es?
                  <select value={recinto.unidad ?? ""} onChange={(e) => cambiar(enRecinto(recinto.id, { unidad: e.target.value || null }))}>
                    <option value="">Elija el apartamento</option>
                    {[...LETRAS.slice(0, Math.min(LETRAS.length, unidades.filter((u) => u !== COMUN).reduce((n, u) => Math.max(n, LETRAS.indexOf(u) + 1), 0) + 1)), COMUN].map((u) => (
                      <option key={u} value={u}>{u === COMUN ? "Áreas comunes, de todos" : nombreUnidad(u)}</option>
                    ))}
                  </select>
                </label>
              )}
              <div className="acciones">
                <button aria-pressed={herramienta === "dividir"} onClick={() => usar(herramienta === "dividir" ? "elegir" : "dividir")}>
                  <Scissors aria-hidden />
                  Dividir
                </button>
                <button aria-pressed={herramienta === "unir"} onClick={() => usar(herramienta === "unir" ? "elegir" : "unir")}>
                  <Combine aria-hidden />
                  Unir con otro
                </button>
                <button onClick={() => eliminar(recinto.id)}>
                  <Trash2 aria-hidden />
                  Eliminar
                </button>
              </div>
                          </section>
          ) : abertura ? (
            <section className="ficha-recinto">
              <Atras ir={() => setElegido(null)}>Todos los cuartos</Atras>
              <h2>{ABERTURAS[abertura.tipo]}</h2>
              <p className="menor">{numero(distancia(...abertura.extremos))} m de ancho.</p>
              <label>
                ¿Qué es?
                <select value={abertura.tipo} onChange={(e) => cambiar((x) => ({ ...x, aberturas: x.aberturas.map((y) => (y.id === abertura.id ? { ...y, tipo: e.target.value as TipoAbertura } : y)) }))}>
                  {Object.entries(ABERTURAS).map(([k, v]) => (
                    <option key={k} value={k}>{v}</option>
                  ))}
                </select>
              </label>
              <div className="acciones">
                <button onClick={() => eliminar(abertura.id)}>
                  <Trash2 aria-hidden />
                  Eliminar
                </button>
              </div>
                          </section>
          ) : (
            <>
              {(!f || herramienta === "escala") && (
              <section>
                <h2>{f ? "Corregir la medida" : "¿Cuánto mide el plano?"}</h2>
                <p>{f ? "Marque en el plano algo que sepa cuánto mide." : "No se pudo saber. Marque algo que sepa cuánto mide y se buscarán los cuartos."}</p>
                {herramienta === "escala" && trazo.length === 2 ? (
                  <form className="fila" onSubmit={(e) => {
                    e.preventDefault();
                    const metros = Number(new FormData(e.currentTarget).get("metros"));
                    if (metros > 0) volverALeer(metros / (distancia(trazo[0], trazo[1]) / d!.dibujo.por_unidad));
                  }}>
                    <label>
                      ¿Cuántos metros mide?
                      <input name="metros" type="number" inputMode="decimal" min="0.01" max="1000" step="any" required autoFocus />
                    </label>
                    <button className="principal">Usar</button>
                  </form>
                ) : (
                  <div className="acciones">
                    <button className={herramienta === "escala" ? "" : "principal"} aria-pressed={herramienta === "escala"} onClick={() => usar(herramienta === "escala" ? "elegir" : "escala")}>
                      {herramienta === "escala" ? "Cancelar" : "Marcar una medida"}
                    </button>
                  </div>
                )}
              </section>
              )}
              <PorRevisar key={nivel?.id} asuntos={asuntos} />
              {deLaPlanta && !r.aprobacion && (
                <SegundaRevision de={deLaPlanta} sugerencias={sugerencias} ocupado={ocupado} nombre={(id) => nombreTipo(recintos.find((x) => x.id === id)?.tipo ?? null)}
                  mirar={(s) => { usar("elegir"); setSenalados((v) => (v.join() === s.recintos.join() ? [] : s.recintos)); }} aceptar={aceptar} descartar={descartar} repetir={pedirSegunda} />
              )}
              <section>
                <h2>{contar(recintos.length, "cuarto", "cuartos")}</h2>
                {f && mide && herramienta !== "escala" && (
                  <p className="dato">
                    <span title={`Se calculó según ${nivel!.metros_por_unidad.origen}`}>{unidades.length ? "El edificio" : "La casa"} mide <strong>{mide}</strong> por dentro</span>
                    <button className="enlace" onClick={() => usar("escala")}>Corregir la medida</button>
                  </p>
                )}
                <ul className="lista-recintos">
                  {recintos.map((x) => (
                    <li key={x.id}>
                      <button onClick={() => { usar("elegir"); setElegido(x.id); }}>
                        {porRevisar(x) && <CircleX className="bloquea" aria-label="Falta el nombre" />}
                        <span>{nombreTipo(x.tipo)}{x.unidad && <small>{nombreUnidad(x.unidad)}</small>}</span>
                        <span className="menor">{numero(area(x.poligono), 1)} m²</span>
                      </button>
                    </li>
                  ))}
                </ul>
                {recintos.length > 0 && <p className="menor">Toque un cuarto, una puerta o una ventana para corregirlos.</p>}
              </section>
              {(unidades.length > 0 || varios) && (
                <section>
                  <h2>{unidades.length ? <>{contar(unidades.filter((u) => u !== COMUN).length, "apartamento", "apartamentos")}{unidades.includes(COMUN) && " y áreas comunes"}</> : "Apartamentos"}</h2>
                  {unidades.length > 0 ? (
                    <ul className="unidades">
                      {unidades.map((u) => (
                        <li key={u}>
                          <i style={{ background: `rgb(${colorDe(u)})` }} aria-hidden />
                          {nombreUnidad(u)}
                          <span className="menor">{contar(ed.recintos.filter((x) => x.unidad === u).length, "cuarto", "cuartos")}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p>Toque cada cuarto y diga de qué apartamento es. Los pasillos y las gradas que usan todos van en «Áreas comunes».</p>
                  )}
                </section>
              )}
              <Mas id="mas">
                <label>
                  Nombre de esta planta
                  <input value={en?.nombre ?? ""} maxLength={60} list="nombres-planta" onChange={(e) => cambiarNivel({ nombre: e.target.value })} />
                </label>
                <datalist id="nombres-planta">{["Sótano", "Planta baja", "Planta alta", "Segundo nivel", "Tercer nivel"].map((x) => <option key={x} value={x} />)}</datalist>
                {unidades.length > 0 || varios ? (
                  <Opcion titulo="¿No son apartamentos?" ayuda="Se diseña como una sola vivienda, con un medidor.">
                    <button onClick={() => { setVarios(false); cambiar((e) => ({ ...e, recintos: e.recintos.map((x) => ({ ...x, unidad: null })) })); }}>Es una sola vivienda</button>
                  </Opcion>
                ) : (
                  <Opcion titulo="¿Es un edificio?" ayuda="Cada apartamento lleva su medidor y su tablero.">
                    <button onClick={() => setVarios(true)}>Son varios apartamentos</button>
                  </Opcion>
                )}
                {segunda && p.uso === "operacion" && !r.aprobacion && recintos.length > 0 && (
                  <Opcion titulo="¿Quiere otra opinión?" ayuda="La IA mira esta planta y sugiere correcciones. Recibe el dibujo sin textos ni nombres.">
                    <button disabled={ocupado || revisando} onClick={pedirSegunda}>Revisar con IA</button>
                  </Opcion>
                )}
                <Opcion titulo="¿Los cuartos salieron mal?" ayuda="Se leen otra vez y se pierden las correcciones.">
                  <button onClick={() => volverALeer()}>Buscar los cuartos otra vez</button>
                </Opcion>
                {ed.niveles.length > 1 && (
                  <Opcion titulo="¿Este dibujo sobra?" ayuda="Se quita del proyecto. El plano original no cambia.">
                    <button onClick={() => {
                      const id = nivel!.id;
                      cambiar((e) => ({ niveles: e.niveles.filter((n) => n.id !== id), recintos: e.recintos.filter((x) => x.nivel_id !== id), aberturas: e.aberturas.filter((x) => x.nivel_id !== id) }));
                    }}>
                      No es una planta
                    </button>
                  </Opcion>
                )}
              </Mas>
            </>
          )}
        </div>
        <footer>
          <Alerta>{error}</Alerta>
          {r.aprobacion && !sucio ? (
            <p className="aviso">
              <CircleCheck className="bien" aria-hidden />
              Aprobado por {r.aprobacion.nombre} el {fecha(r.aprobacion.cuando)}.
            </p>
          ) : (
            <>
              {faltan.length > 0 && <p className="menor">Para aprobar, resuelva lo marcado en rojo arriba.</p>}
              <div className="acciones">
                {admin && (
                  <button className="principal" disabled={ocupado || faltan.length > 0}
                    onClick={() => intentar(async () => {
                      const ultima = sucio ? await guardar() : r;
                      if (ultima?.pendientes.every((x) => x.codigo === "escala_sin_confirmar")) setAprobando(true);
                      else setError("Hay cuartos que se traslapan. Corríjalos antes de aprobar.");
                    })}>
                    Aprobar cuartos
                  </button>
                )}
                <button disabled={!sucio || ocupado} onClick={() => intentar(async () => void (await guardar()))}>
                  {sucio ? "Guardar" : "Guardado"}
                </button>
              </div>
              {!admin && faltan.length === 0 && <p className="menor">Solo quien administra el equipo puede aprobar.</p>}
            </>
          )}
        </footer>
      </aside>
      {aprobando && (
        <Aprobar titulo="Aprobar los cuartos" cerrar={() => setAprobando(false)} aprobar={aprobar}>
          Confirma que {contar(ed.recintos.length, "cuarto", "cuartos")} están bien y que {ed.niveles.length > 1 ? ed.niveles.map((n) => `${n.nombre} mide ${medidas(n.id) ?? "lo indicado"}`).join(" y ") : `${unidades.length ? "el edificio" : "la casa"} mide ${medidas(ed.niveles[0]?.id) ?? "lo indicado"}`} por dentro.
        </Aprobar>
      )}
    </main>
  );
}
