import { Download, RotateCw } from "lucide-react";
import { useState } from "react";
import { type Archivo, pedir, type Proyecto, type Rol, subirArchivo } from "./api";
import { Pasos } from "./Pasos";
import { Subida } from "./Subida";
import { Alerta, Estado, fecha, IconoGravedad, mensaje, Miniatura, ROLES, tamano, USOS } from "./comun";

function Subir({ p, cargar, fallo }: { p: Proyecto; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
  const [rol, setRol] = useState<Rol>("arquitectonico");
  return (
    <Subida
      titulo={p.archivos.length ? "Agregar planos" : "Suba el primer plano"}
      ayuda={`${p.uso === "operacion" ? "Solo el arquitectónico. " : ""}Arrastre aquí los archivos DWG o DXF, o elíjalos.`}
      principal={!p.archivos.length}
      subir={(a, avance) => subirArchivo(`/proyectos/${p.id}/archivos`, a, avance, rol)}
      listo={cargar}
      fallo={fallo}
    >
      {p.uso !== "operacion" && <fieldset className="segmentos">
        <legend>Tipo de plano</legend>
        {(["arquitectonico", "electrico_historico"] as Rol[]).map((r) => (
          <label key={r}>
            <input type="radio" name="rol" checked={rol === r} onChange={() => setRol(r)} />
            <span>{ROLES[r]}</span>
          </label>
        ))}
      </fieldset>}
    </Subida>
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

export function VerProyecto({ p, admin, cargar, fallo }: { p: Proyecto; admin: boolean; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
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
      {p.uso !== "operacion" && (
        <p className="menor">
          {USOS[p.uso].nombre}. {USOS[p.uso].ayuda}
        </p>
      )}
      <Alerta>{error}</Alerta>
      {p.uso !== "reservado" && p.archivos.length > 0 && <Pasos p={p} admin={admin} reconocer={reconocer} cargar={cargar} />}
      {p.archivos.length > 0 && (
        <ul className="planos">
          {p.archivos.map((a) => (
            <Fila key={a.id} a={a} p={p} repetir={() => repetir(a)} />
          ))}
        </ul>
      )}
      {p.entrega ? null : p.uso === "operacion" && p.archivos.length ? (
        <details className="otro-plano">
          <summary>Agregar otro plano de esta casa</summary>
          <Subir p={p} cargar={cargar} fallo={fallo} />
        </details>
      ) : (
        <Subir p={p} cargar={cargar} fallo={fallo} />
      )}
    </main>
  );
}
