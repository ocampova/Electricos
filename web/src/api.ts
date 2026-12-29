export type Uso = "operacion" | "patrones" | "reservado";
export type Rol = "arquitectonico" | "electrico_historico";

export interface Resumen {
  id: string;
  nombre: string;
  uso: Uso;
  creado: string;
  archivos: number;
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
}

export interface Proyecto extends Omit<Resumen, "archivos"> {
  archivos: Archivo[];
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
  hallazgos: { codigo: string; gravedad: "bloquea" | "atencion" | "informa"; mensaje: string; accion: string }[];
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
