import { CircleCheck, CircleX, FilePlus, FileX, Info, LoaderCircle, Lock, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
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

export function Alerta({ children }: { children: ReactNode }) {
  return children ? (
    <p className="alerta" role="alert">
      <CircleX aria-hidden />
      {children}
    </p>
  ) : null;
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
            ? [CircleX, "bloquea", "Falta el DXF"]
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
