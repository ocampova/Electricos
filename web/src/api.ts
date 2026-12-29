export type Uso = "operacion" | "patrones" | "reservado";
export type Rol = "arquitectonico" | "electrico_historico";

export type RolEquipo = "admin" | "miembro";

export interface Yo {
  id: string;
  usuario: string;
  nombre: string;
  propietario: boolean;
  equipos: { id: string; nombre: string; rol: RolEquipo }[];
}

export interface Equipo {
  id: string;
  nombre: string;
  rol: RolEquipo;
  miembros: { id: string; usuario: string; nombre: string; rol: RolEquipo }[];
  invitaciones: { id: string; rol: RolEquipo; vence: string; creada_por: string }[];
}

export interface Resumen {
  id: string;
  nombre: string;
  uso: Uso;
  creado: string;
  archivos: number;
  analizando: number;
  por_revisar: number;
  miniatura: string | null;
}

export interface Hallazgo {
  codigo: string;
  gravedad: "bloquea" | "atencion" | "informa";
  mensaje: string;
  accion: string;
}

export interface Archivo {
  id: string;
  rol: Rol;
  nombre_original: string;
  bytes: number;
  subido: string;
  estado: "pendiente" | "en_curso" | "listo" | "fallido" | null;
  error: string | null;
  calidad: "alta" | "media" | "baja" | null;
  lectura: Diagnostico["estado"] | null;
  hallazgos: Hallazgo[] | null;
  miniatura: string | null;
}

export interface Proyecto {
  id: string;
  equipo_id: string;
  nombre: string;
  uso: Uso;
  creado: string;
  archivos: Archivo[];
}

/** x0, y0, x1, y1 */
export type Zona = [number, number, number, number];

export interface Dibujo {
  ancho: number;
  alto: number;
  por_unidad: number;
  completo: boolean;
  capas: { nombre: string; visible: boolean; trazos: { color: string; lineas: number[][]; areas: number[][][] }[] }[];
  marcas: Record<string, Zona[]>;
}

export interface Diagnostico {
  estado: "leido" | "necesita_dxf" | "ilegible";
  version_dxf: string | null;
  sha256: string;
  entidades: number;
  calidad: "alta" | "media" | "baja";
  ancho: number | null;
  alto: number | null;
  unidades: { declarada: string | null; estimada: string | null; puertas_usadas: number; estado: string } | null;
  capas: { nombre: string; entidades: number; visible: boolean; tipos: Record<string, number> }[];
  bloques: { nombre: string; inserciones: number; atributos: string[] }[];
  xrefs: { nombre: string; archivo: string }[];
  laminas: { nombre: string; entidades: number; ventanas: number }[];
  textos: { text: number; mtext: number } | null;
  plantas: { entidades: number; ancho: number; alto: number }[];
  explotados: { grupos: number; formas_repetidas: number; puertas_sueltas: number } | null;
  hallazgos: Hallazgo[];
}

export class ErrorApi extends Error {
  constructor(
    public estado: number,
    mensaje: string,
  ) {
    super(mensaje);
  }
}

export async function pedir<T>(metodo: string, ruta: string, cuerpo?: object): Promise<T> {
  const esFormulario = cuerpo instanceof FormData;
  let r: Response;
  try {
    r = await fetch(`/api${ruta}`, {
      method: metodo,
      headers: cuerpo && !esFormulario ? { "Content-Type": "application/json" } : undefined,
      body: esFormulario ? cuerpo : cuerpo && JSON.stringify(cuerpo),
    });
  } catch {
    throw new ErrorApi(0, "No hay conexión con el servidor");
  }
  const datos = await r.json().catch(() => null);
  if (!r.ok) {
    throw new ErrorApi(r.status, typeof datos?.detail === "string" ? datos.detail : "No se pudo completar");
  }
  return datos as T;
}

/** Sube un archivo e informa el avance de 0 a 1. */
export function subirArchivo(proyecto: string, archivo: File, rol: Rol, avance: (p: number) => void): Promise<void> {
  const cuerpo = new FormData();
  cuerpo.append("archivo", archivo);
  cuerpo.append("rol", rol);
  return new Promise((listo, fallo) => {
    const x = new XMLHttpRequest();
    x.open("POST", `/api/proyectos/${proyecto}/archivos`);
    x.upload.onprogress = (e) => e.lengthComputable && avance(e.loaded / e.total);
    x.onerror = () => fallo(new ErrorApi(0, "Se cortó la conexión. Intente de nuevo."));
    x.onload = () => {
      if (x.status < 300) return listo();
      let detalle: unknown;
      try {
        detalle = JSON.parse(x.responseText).detail;
      } catch {
        // la respuesta no vino del sistema
      }
      fallo(new ErrorApi(x.status, typeof detalle === "string" ? detalle : "No se pudo subir"));
    };
    x.send(cuerpo);
  });
}
