import { ChevronLeft, ChevronRight, CircleCheck, CircleX, FilePlus, FileX, Info, LoaderCircle, Lock, TriangleAlert } from "lucide-react";
import { type ReactNode, useState } from "react";
import type { Archivo, Hallazgo, Rol, Uso } from "./api";

export const USOS: Record<Uso, { nombre: string; ayuda: string }> = {
  operacion: { nombre: "Proyecto nuevo", ayuda: "Una casa por diseñar." },
  patrones: { nombre: "Histórico", ayuda: "Un proyecto ya diseñado, con su plano eléctrico, para aprender de él." },
  reservado: { nombre: "Reservado", ayuda: "Se guarda sin analizar, para la evaluación final." },
  biblioteca: { nombre: "Base de conocimiento", ayuda: "Planos ya hechos, para aprender de ellos." },
};
export const ROLES: Record<Rol, string> = { arquitectonico: "Arquitectónico", electrico_historico: "Eléctrico", entregado: "Final entregado" };

export const enCurso = (e: Archivo["estado"]) => e === "pendiente" || e === "en_curso";
export const mensaje = (e: unknown) => (e instanceof Error ? e.message : "Error inesperado");
export const tamano = (b: number) => (b < 1024 * 1024 ? `${Math.ceil(b / 1024)} KB` : `${(b / 1024 / 1024).toFixed(1)} MB`);
export const fecha = (s: string) =>
  new Date(s).toLocaleDateString("es-CR", { day: "numeric", month: "short", year: "numeric" });
export const contar = (n: number, uno: string, varios: string) => `${n} ${n === 1 ? uno : varios}`;

export const CAMPO_CLAVE = { type: "password", autoComplete: "new-password", required: true, minLength: 12, maxLength: 200 };

/** Cambia de planta. Con pocas, todas quedan a la vista. */
export function Plantas({ niveles, actual, cambiar }: { niveles: { id: string; nombre: string }[]; actual?: string; cambiar: (id: string) => void }) {
  if (niveles.length < 2) return null;
  if (niveles.length > 3)
    return (
      <label>
        Planta
        <select value={actual} onChange={(e) => cambiar(e.target.value)}>
          {niveles.map((n) => <option key={n.id} value={n.id}>{n.nombre}</option>)}
        </select>
      </label>
    );
  return (
    <fieldset className="segmentos plantas">
      <legend>Planta</legend>
      {niveles.map((n) => (
        <label key={n.id}>
          <input type="radio" name="planta" checked={actual === n.id} onChange={() => cambiar(n.id)} />
          <span>{n.nombre}</span>
        </label>
      ))}
    </fieldset>
  );
}

export function Alerta({ children }: { children: ReactNode }) {
  return children ? (
    <p className="alerta" role="alert">
      <CircleX aria-hidden />
      {children}
    </p>
  ) : null;
}

export interface Asunto {
  texto: string;
  /** Sin resolverlo no se puede aprobar. */
  bloquea?: boolean;
  /** La explicación, que se abre al tocarlo. */
  detalle?: ReactNode;
  /** Lleva al lugar donde se resuelve. */
  ir?: () => void;
}

/** Todos los avisos de una pantalla, en un solo lugar: primero lo que impide aprobar, uno por línea y lo repetido una vez. */
export function PorRevisar({ asuntos }: { asuntos: Asunto[] }) {
  const [todos, setTodos] = useState(false);
  const juntos = new Map<string, Asunto & { veces: number }>();
  for (const a of [...asuntos].sort((x, y) => Number(!!y.bloquea) - Number(!!x.bloquea))) {
    const igual = juntos.get(a.texto);
    if (igual) igual.veces++;
    else juntos.set(a.texto, { ...a, veces: 1 });
  }
  const lista = [...juntos.values()];
  if (!lista.length) return null;
  const visibles = todos || lista.length <= 5 ? lista : lista.slice(0, 4);
  return (
    <section className="por-revisar" aria-labelledby="por-revisar">
      <h2 id="por-revisar">Por revisar</h2>
      <ul>
        {visibles.map((a) => {
          const texto = <span>{a.texto}{a.veces > 1 && ` (${a.veces})`}</span>;
          const icono = a.bloquea ? <CircleX className="bloquea" role="img" aria-label="Impide aprobar" /> : <TriangleAlert className="atencion" role="img" aria-label="Conviene revisarlo" />;
          return (
            <li key={a.texto}>
              {a.detalle ? (
                <details>
                  <summary>{icono}{texto}<ChevronRight className="flecha" aria-hidden /></summary>
                  <div>{a.detalle}</div>
                </details>
              ) : a.ir ? (
                <button onClick={a.ir}>{icono}{texto}<ChevronRight className="flecha" aria-hidden /></button>
              ) : (
                <p>{icono}{texto}</p>
              )}
            </li>
          );
        })}
      </ul>
      {visibles.length < lista.length && <button className="enlace" onClick={() => setTodos(true)}>Ver {lista.length - visibles.length} más</button>}
    </section>
  );
}

/** Lo que se usa de vez en cuando, fuera del camino. */
export function Mas({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <details className="mas" id={id}>
      <summary>Más opciones</summary>
      <div>{children}</div>
    </details>
  );
}

/** Una de esas opciones: qué hace y su botón. */
export function Opcion({ titulo, ayuda, children }: { titulo: string; ayuda?: ReactNode; children?: ReactNode }) {
  return (
    <div className="una-opcion">
      <h3>{titulo}</h3>
      {ayuda && <p>{ayuda}</p>}
      {children}
    </div>
  );
}

export function Atras({ children, ir }: { children: ReactNode; ir: () => void }) {
  return <button className="atras" onClick={ir}><ChevronLeft aria-hidden />{children}</button>;
}

export function Miniatura({ ruta, reservado, vacio }: { ruta: string | null; reservado?: boolean; vacio?: boolean }) {
  return (
    <span className="miniatura" aria-hidden>
      {ruta ? (
        <svg className="trazos" viewBox="-16 -16 432 432">
          <path d={ruta} />
        </svg>
      ) : reservado ? (
        <Lock />
      ) : vacio ? (
        <FilePlus />
      ) : (
        <FileX />
      )}
    </span>
  );
}

export function IconoGravedad({ g }: { g: Hallazgo["gravedad"] }) {
  const [Icono, texto] = { bloquea: [CircleX, "Bloquea"], atencion: [TriangleAlert, "Atención"], informa: [Info, "Informa"] }[
    g
  ] as [typeof Info, string];
  return <Icono className={g} role="img" aria-label={texto} />;
}

/** Lo que una persona necesita saber del archivo de un vistazo. */
export function Estado({ a, uso }: { a: Archivo; uso: Uso }) {
  const [Icono, clase, texto] = (
    uso === "reservado"
      ? [Lock, "neutro", "Guardado sin analizar"]
      : enCurso(a.estado)
        ? [LoaderCircle, "girando", "Analizando"]
        : a.estado === "fallido"
          ? [CircleX, "bloquea", "El análisis falló"]
          : a.lectura === "necesita_dxf"
            ? [CircleX, "bloquea", "No se pudo abrir"]
            : a.calidad === "alta"
              ? [CircleCheck, "bien", "Plano legible"]
              : a.calidad === "media"
                ? [TriangleAlert, "atencion", "Legible, con avisos"]
                : [CircleX, "bloquea", "Hay que corregirlo"]
  ) as [typeof Info, string, string];
  return (
    <span className={`estado ${clase}`}>
      <Icono aria-hidden />
      {texto}
    </span>
  );
}
