import { Download, RotateCw, Upload } from "lucide-react";
import { type DragEvent, useState } from "react";
import { type Archivo, ErrorApi, pedir, type Proyecto, type Rol, subirArchivo } from "./api";
import { Pasos } from "./Pasos";
import { Alerta, Estado, fecha, IconoGravedad, mensaje, Miniatura, ROLES, tamano, USOS } from "./comun";

interface Envio {
  nombre: string;
  avance: number;
  error?: string;
}

function Subir({ p, cargar, fallo }: { p: Proyecto; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
  const [rol, setRol] = useState<Rol>("arquitectonico");
  const [encima, setEncima] = useState(false);
  const [envios, setEnvios] = useState<Envio[]>([]);
  const ocupado = envios.some((e) => !e.error);

  const enviar = async (lista: FileList | null) => {
    const archivos = [...(lista ?? [])];
    if (!archivos.length || ocupado) return;
    setEnvios(archivos.map((a) => ({ nombre: a.name, avance: 0 })));
    const cambiar = (i: number, c: Partial<Envio>) => setEnvios((v) => v.map((e, j) => (i === j ? { ...e, ...c } : e)));
    for (const [i, a] of archivos.entries()) {
      try {
        if (!/\.(dxf|dwg)$/i.test(a.name)) throw new Error("No es un archivo DXF ni DWG");
        await subirArchivo(p.id, a, rol, (avance) => cambiar(i, { avance }));
        cambiar(i, { avance: 2 });
        await cargar();
      } catch (e) {
        if (e instanceof ErrorApi && e.estado === 401) return fallo(e);
        cambiar(i, { error: mensaje(e) });
      }
    }
    setEnvios((v) => v.filter((e) => e.error)); // solo quedan a la vista los que fallaron
  };
  const soltar = (e: DragEvent) => {
    e.preventDefault();
    setEncima(false);
    enviar(e.dataTransfer.files);
  };

  return (
    <section className={`subir ${encima ? "encima" : ""}`} aria-label="Subir planos"
      onDragOver={(e) => {
        e.preventDefault();
        setEncima(true);
      }}
      onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setEncima(false)}
      onDrop={soltar}
    >
      <div>
        <h2>{p.archivos.length ? "Agregar planos" : "Suba el primer plano"}</h2>
        <p>
          {p.uso === "operacion" ? "Solo el arquitectónico. " : ""}Arrastre aquí los archivos DXF, o elíjalos. Si solo tiene DWG, expórtelo con el comando DXFOUT de AutoCAD.
        </p>
      </div>
      {p.uso !== "operacion" && <fieldset className="segmentos">
        <legend>Tipo de plano</legend>
        {(Object.keys(ROLES) as Rol[]).map((r) => (
          <label key={r}>
            <input type="radio" name="rol" checked={rol === r} onChange={() => setRol(r)} />
            <span>{ROLES[r]}</span>
          </label>
        ))}
      </fieldset>}
      <label className={`boton ${p.archivos.length ? "" : "principal"} ${ocupado ? "apagado" : ""}`}>
        <Upload aria-hidden />
        Elegir archivos
        <input type="file" accept=".dxf,.dwg" multiple disabled={ocupado}
          onChange={(e) => {
            enviar(e.target.files);
            e.target.value = "";
          }}
        />
      </label>
      {envios.length > 0 && (
        <ul className="envios" aria-live="polite">
          {envios.map((e, i) => (
            <li key={i}>
              <span>{e.nombre}</span>
              {e.error ? (
                <span className="bloquea">{e.error}</span>
              ) : e.avance > 1 ? (
                <span>Subido</span>
              ) : (
                <progress value={e.avance} aria-label={`Subiendo ${e.nombre}`} />
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Fila({ a, p, repetir }: { a: Archivo; p: Proyecto; repetir: () => void }) {
  const abrible = a.calidad !== null;
  const nombre = <strong>{a.nombre_original}</strong>;
  const hallazgos = a.hallazgos ?? [];
  return (
    <li>
      <Miniatura ruta={a.miniatura} reservado={p.uso === "reservado"} />
      <div className="cuerpo">
        {abrible ? (
          <a className="abrir" href={`#/proyecto/${p.id}/archivo/${a.id}`}>
            {nombre}
          </a>
        ) : (
          nombre
        )}
        <span className="menor">
          {ROLES[a.rol]}, {tamano(a.bytes)}, {fecha(a.subido)}
        </span>
        {p.uso === "operacion" && a.rol === "electrico_historico" && (
          <span className="menor">No se usa: en un proyecto nuevo, el eléctrico es lo que se va a producir.</span>
        )}
        {a.estado === "fallido" && <span className="bloquea">{a.error}</span>}
        {hallazgos.length > 0 && (
          <ul>
            {hallazgos.slice(0, 2).map((h) => (
              <li key={h.codigo}>
                <IconoGravedad g={h.gravedad} />
                {h.mensaje}
              </li>
            ))}
            {hallazgos.length > 2 && <li className="menor">y {hallazgos.length - 2} más</li>}
          </ul>
        )}
      </div>
      <Estado a={a} uso={p.uso} />
      <div className="acciones">
        {a.estado === "fallido" && (
          <button onClick={repetir}>
            <RotateCw aria-hidden />
            Reintentar
          </button>
        )}
        <a className="boton icono" href={`/api/archivos/${a.id}/original`} download aria-label={`Descargar ${a.nombre_original}`} title="Descargar el original">
          <Download aria-hidden />
        </a>
      </div>
    </li>
  );
}

export function VerProyecto({ p, cargar, fallo }: { p: Proyecto; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
  const [error, setError] = useState<string | null>(null);
  const repetir = async (a: Archivo) => {
    try {
      await pedir("POST", `/archivos/${a.id}/diagnostico`);
      await cargar();
    } catch (e) {
      setError(mensaje(e));
    }
  };
  const reconocer = async (a: Archivo) => {
    try {
      await pedir("POST", `/archivos/${a.id}/reconocimiento`, {});
      await cargar();
    } catch (e) {
      setError(mensaje(e));
    }
  };
  return (
    <main className="pagina">
      <h1>{p.nombre}</h1>
      <p className="menor">
        {USOS[p.uso].nombre}. {USOS[p.uso].ayuda}
      </p>
      <Alerta>{error}</Alerta>
      {p.uso !== "reservado" && p.archivos.length > 0 && <Pasos p={p} reconocer={reconocer} />}
      {p.archivos.length > 0 && (
        <ul className="planos">
          {p.archivos.map((a) => (
            <Fila key={a.id} a={a} p={p} repetir={() => repetir(a)} />
          ))}
        </ul>
      )}
      <Subir p={p} cargar={cargar} fallo={fallo} />
    </main>
  );
}
