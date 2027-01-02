export type Uso = "operacion" | "patrones" | "reservado" | "biblioteca";
export type Rol = "arquitectonico" | "electrico_historico" | "entregado";

export type RolEquipo = "admin" | "miembro";

export interface Yo {
  id: string;
  usuario: string;
  nombre: string;
  propietario: boolean;
  correo: string | null;
  correo_activo: boolean;
  solicitudes: number;
  equipos: { id: string; nombre: string; rol: RolEquipo }[];
}

export interface Equipo {
  id: string;
  nombre: string;
  rol: RolEquipo;
  miembros: { id: string; usuario: string; nombre: string; rol: RolEquipo }[];
  invitaciones: { id: string; rol: RolEquipo; vence: string; creada_por: string }[];
  solicitudes: { id: string; nombre: string; correo: string; creada: string }[];
}

export interface Resumen {
  id: string;
  nombre: string;
  uso: Uso;
  creado: string;
  /** Lo que sigue en una casa por diseñar. */
  paso: "plano" | "leyendo" | "cuartos" | "instalacion" | "entregar" | "entregado" | null;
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
  /** De los recintos; null si nunca se pidió. */
  reconocimiento: "pendiente" | "en_curso" | "listo" | "fallido" | null;
  error_reconocimiento: string | null;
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
  recintos: { revision: number; cantidad: number; archivos: string[]; pendientes: number; aprobacion: Aprobacion | null } | null;
  requisitos: { completados: boolean; equipos: number; pendientes: number } | null;
  /** Si ya hay propietario para el cajetín, y algo que dibujar en la lámina de ubicación. */
  ubicacion: { cajetin: boolean; lamina: boolean };
  diseno: { dispositivos: number; pendientes: number; aprobacion: AprobacionDiseno | null; planos: { id: string; nombre_original: string; estado: Archivo["estado"]; error: string | null }[] } | null;
  /** Si está entregado, nada lo cambia hasta reabrirlo. `archivo` es el DXF final, si hubo. */
  entrega: { cuando: string; nombre: string; archivo: string | null } | null;
}

export interface AprobacionDiseno {
  cuando: string;
  nombre: string;
  acierto: { propuestos: number; sin_cambio: number; movidos: number; cambiados: number; eliminados: number; agregados: number };
}

export interface Aprobacion {
  cuando: string;
  nombre: string;
  acierto: { recintos: number; con_forma: number; con_tipo: number; de_mas: number };
}

export type Punto = [number, number];

interface Dato<T> {
  valor: T | null;
  estado: "confirmado" | "detectado" | "propuesto" | "revisar";
  origen: string;
}
export interface Nivel {
  id: string;
  archivo_id: string;
  nombre: string;
  region: [Punto, Punto];
  metros_por_unidad: Dato<number>;
  origen_archivo: Punto;
}
export interface Condiciones {
  material_conductor: string | null;
  aislamiento: string | null;
  temperatura_ambiente_c: number | null;
  canalizacion: string | null;
  caida_maxima_pct: number | null;
  factor_potencia: number | null;
  material_acometida: string | null;
  aislamiento_acometida: string | null;
}

/** Los datos eléctricos de la última revisión. */
export interface Requisitos {
  numero: number;
  servicio: { corriente_cortocircuito_a: Dato<number> };
  condiciones: { [K in keyof Condiciones]: Dato<NonNullable<Condiciones[K]>> };
  equipos: { id: string; tipo: string; recinto_id: string | null; carga_w: Dato<number>; volts: Dato<120 | 240>; con_neutro: Dato<boolean> }[];
  tipo_vivienda: "casa" | "apartamento";
  fuera_de_alcance: string[];
  completados: boolean;
  aprobados: boolean;
  sugeridos: { tipo: string; recinto_id: string }[];
  tipos: string[];
  alcance: string[];
  recintos: { id: string; tipo: string | null; nivel_id: string; unidad: string | null }[];
  niveles: { id: string; nombre: string }[];
  anterior: { proyecto: string; condiciones: Condiciones } | null;
}
export type TipoAbertura = "puerta" | "ventana" | "vano";

/** La última revisión de los recintos. Las coordenadas van en metros, desde la esquina inferior de cada nivel. */
export interface Revision {
  numero: number;
  sha256: string;
  autor: string | null;
  niveles: Nivel[];
  recintos: { id: string; nivel_id: string; tipo: Dato<string>; exterior: Dato<boolean>; unidad: Dato<string>; poligono: Punto[] }[];
  aberturas: { id: string; nivel_id: string; tipo: TipoAbertura; extremos: [Punto, Punto] }[];
  muebles: { id: string; nivel_id: string; tipo: string; posicion: Punto }[];
  avisos: { nivel_id: string | null; codigo: string; tipo: string | null; punto: Punto | null }[];
  pendientes: { codigo: string; nivel_id: string | null; objetos: string[] }[];
  tipos: string[];
  exteriores: string[];
  aprobacion: Aprobacion | null;
  /** Null si el asistente no está activado. */
  segunda: Segunda | null;
}

export interface Sugerencia {
  id: number;
  accion: "nombrar" | "unir" | "dividir" | "quitar" | "falta";
  /** Al unir, el primero es el que queda. */
  recintos: string[];
  tipo: string | null;
  motivo: string;
}
/** La segunda revisión de los cuartos, por planta. */
export type Segunda = Record<string, { id: string; estado: "pendiente" | "en_curso" | "listo" | "fallido"; sugerencias: Sugerencia[] }>;

export interface TipoDispositivo {
  nombre: string;
  clase: "toma" | "luz" | "apagador" | "equipo" | "detector" | "telecom" | "servicio" | "tablero";
  volts: 120 | 240 | null;
  muro: boolean;
  altura_m: number | null;
  simbolo: { lineas: number[][]; circulos: [number, number, number][]; rellenos: number[][]; texto: string | null; texto_en: Punto; texto_alto: number };
}

/** La instalación de la última revisión. Sin propuesta, solo vienen los primeros campos. */
export interface Diseno {
  numero: number;
  sha256: string;
  recintos_aprobados: boolean;
  propuesto: boolean;
  niveles: Nivel[];
  recintos: Revision["recintos"];
  dispositivos: { id: string; nivel_id: string; tipo: string; posicion: Punto; rotacion_grados: number; altura_m: Dato<number>; circuito_id: string | null; controla: string[] }[];
  tableros: { id: string; nivel_id: string; posicion: Punto | null; rotacion_grados: number }[];
  /** Los apartamentos de un edificio y sus áreas comunes. Vacío en una casa. */
  unidades: { id: string; nombre: string; iguales: string[] }[];
  circuitos: { id: string; descripcion: string; uso: string; volts: number; tablero_id: string; longitud_m: number | null; interruptor_a: number | null; calibre_fase: string | null; caida_pct: number | null; falla_arco: boolean | null }[];
  falla_tierra: string[];
  rutas: Record<string, [string, string][]>;
  tipos: Record<string, TipoDispositivo>;
  hallazgos: { codigo: string; texto: string; objetos: string[]; nivel_id: string | null; bloquea: boolean }[];
  /** Si se pueden pedir cambios con palabras. */
  asistente: boolean;
  /** La conversación con el asistente, del mensaje más viejo al más nuevo. */
  pedidos: Pedido[];
  aprobacion: AprobacionDiseno | null;
}

/** Un cambio pedido con palabras. `revision` es la que resultó, si cambió algo. */
export interface Pedido {
  id: string;
  texto: string;
  estado: "pendiente" | "en_curso" | "listo" | "fallido";
  respuesta: string | null;
  creado: string;
  base: number;
  revision: number | null;
  deshecho: boolean;
}

export interface Costumbre {
  que: "altura" | "luces" | "quitar" | "agregar" | "circuitos" | "tablero" | "tableros" | "volver";
  tipo?: string;
  cuarto?: string;
  valor?: number;
}
export interface Aprendizaje {
  numero: number;
  casas: number;
  /** Porcentaje de cada propuesta que quedó sin cambios, de la casa más vieja a la más nueva. */
  acierto: number[];
  costumbres: Costumbre[];
  sugerencias: (Costumbre & { huella: string; veces: number; de: number; antes: number; despues: number })[];
  versiones: { numero: number; motivo: Costumbre; creado: string; nombre: string }[];
  tipos: Record<string, string>;
}

/** Un plano subido o una casa entregada. */
export interface Conocido {
  tipo: "subido" | "entregado";
  id: string;
  proyecto_id: string;
  nombre: string;
  cuando: string;
  usar: boolean;
  miniatura: string | null;
  estado: Archivo["estado"];
  error: string | null;
  cuartos: number;
  dispositivos: number;
  /** La casa no se pudo leer, pero sí a qué altura van las cosas. */
  parcial?: "sin-escala" | "sin-cuartos" | "sin-simbolos" | null;
  motivo: "sin-dxf" | "ilegible" | "sin-escala" | "sin-cuartos" | "sin-simbolos" | null;
  desconocidos?: number;
  /** Cuántos circuitos de luces dice el plano; null si no lo dice con claridad. */
  circuitos_luz?: number | null;
  con_final?: boolean;
  /** Si se pudo comparar el DXF final con lo aprobado; null si no hay o no se ha leído. */
  retoques?: boolean | null;
}
export interface Conocimiento {
  planos: Conocido[];
  casas: number;
  desconocidos: { clave: string; trazo: string; letras: string; descripcion: string | null; veces: number; planos: number }[];
  dichos: { clave: string; tipo: string }[];
  tipos: Record<string, string>;
  /** Promedio por cuarto: [programa, ustedes]. */
  cuentas: { cuarto: string; cuartos: number; toma: [number, number] | null; luz: [number, number] | null }[];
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
  origen: Punto | null;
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
    /** La página desde la que se pidió. */
    public donde = location.hash,
  ) {
    super(mensaje);
  }
}

const MIA = import.meta.url.split("/").pop()!;
let nueva = false;
/** Si el servidor ya tiene otra versión de la página que la que está abierta. */
export const hayVersionNueva = () => nueva;
function comparar(version: string | null) {
  if (nueva || !version || !MIA.startsWith("index-") || version === MIA) return;
  nueva = true;
  dispatchEvent(new Event("version-nueva"));
}
const VIEJA = "El programa se actualizó mientras esta página estaba abierta y el cambio no se guardó. Recargue la página y hágalo de nuevo.";

export async function pedir<T>(metodo: string, ruta: string, cuerpo?: object): Promise<T> {
  const esFormulario = cuerpo instanceof FormData;
  const donde = location.hash;
  let r: Response;
  try {
    r = await fetch(`/api${ruta}`, {
      method: metodo,
      headers: cuerpo && !esFormulario ? { "Content-Type": "application/json" } : undefined,
      body: esFormulario ? cuerpo : cuerpo && JSON.stringify(cuerpo),
    });
  } catch {
    throw new ErrorApi(0, "No hay conexión con el servidor", donde);
  }
  comparar(r.headers.get("X-Version"));
  const datos = await r.json().catch(() => null);
  if (!r.ok) {
    if (nueva && metodo !== "GET" && [404, 405, 422].includes(r.status)) throw new ErrorApi(r.status, VIEJA, donde);
    throw new ErrorApi(r.status, typeof datos?.detail === "string" ? datos.detail : r.status === 422 && metodo === "GET" ? "Ese enlace no sirve" : "No se pudo completar", donde);
  }
  return datos as T;
}

/** Sube un archivo e informa el avance de 0 a 1. */
export function subirArchivo(ruta: string, archivo: File, avance: (p: number) => void, rol?: Rol): Promise<{ id: string }> {
  const cuerpo = new FormData();
  cuerpo.append("archivo", archivo);
  if (rol) cuerpo.append("rol", rol);
  return new Promise((listo, fallo) => {
    const x = new XMLHttpRequest();
    x.open("POST", `/api${ruta}`);
    x.upload.onprogress = (e) => e.lengthComputable && avance(e.loaded / e.total);
    x.onerror = () => fallo(new ErrorApi(0, "Se cortó la conexión. Intente de nuevo."));
    x.onload = () => {
      if (x.status < 300) return listo(JSON.parse(x.responseText));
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
