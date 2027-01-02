import { Download, RefreshCw, RotateCcw, RotateCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { type Archivo, pedir, type Proyecto, type Rol, subirArchivo } from "./api";
import { Pasos } from "./Pasos";
import { Subida } from "./Subida";
import { Alerta, Estado, fecha, IconoGravedad, Mas, mensaje, Opcion, Miniatura, ROLES, tamano, USOS } from "./comun";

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

/** Lo que no es parte del camino: otro plano, el DXF de control, reiniciar y eliminar. */
function Opciones({ p, cargar, fallo }: { p: Proyecto; cargar: () => Promise<void>; fallo: (e: unknown) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const marcados = p.recintos?.aprobacion ? p.archivos.filter((a) => a.rol === "arquitectonico" && a.lectura === "leido") : [];
  const hacer = async (pregunta: string, paso: () => Promise<unknown>) => {
    if (!confirm(pregunta)) return;
    setError(null);
    setOcupado(true);
    try {
      await paso();
    } catch (e) {
      setError(mensaje(e));
    }
    setOcupado(false);
  };
  return (
    <Mas>
      {!p.entrega && p.uso === "operacion" && p.archivos.length > 0 && (
        <Opcion titulo="Otro plano de esta casa" ayuda="Por ejemplo, si cada planta viene en su archivo.">
          <Subir p={p} cargar={cargar} fallo={fallo} />
        </Opcion>
      )}
      {marcados.length > 0 && (
        <Opcion titulo="Cuartos marcados sobre el plano" ayuda="Un DXF para comprobarlos en AutoCAD.">
          {marcados.map((a) => (
            <a key={a.id} className="boton" href={`/api/archivos/${a.id}/control`} download>
              <Download aria-hidden />
              {marcados.length > 1 ? a.nombre_original : "Descargar"}
            </a>
          ))}
        </Opcion>
      )}
      {!p.entrega && p.archivos.length > 0 && (
        <Opcion titulo="Empezar de nuevo" ayuda={`Quita ${p.archivos.length > 1 ? "los planos" : "el plano"}, los cuartos y la instalación.${p.uso === "operacion" ? " Quedan el nombre, el cajetín, la ubicación y los datos eléctricos." : ""}`}>
          <button disabled={ocupado} onClick={() => hacer("Se quitan los planos, los cuartos y la instalación de este proyecto. Esto no se puede deshacer. ¿Continuar?",
            () => pedir("POST", `/proyectos/${p.id}/reinicio`).then(cargar))}>
            <RotateCcw aria-hidden />
            Reiniciar
          </button>
        </Opcion>
      )}
      {!p.entrega && <Opcion titulo="Eliminar el proyecto" ayuda="Sale de la lista de todo el equipo. Se puede recuperar desde «Eliminados».">
        <button disabled={ocupado} onClick={() => hacer(`¿Eliminar «${p.nombre}»? Se puede recuperar desde la lista de proyectos.`,
          () => pedir("DELETE", `/proyectos/${p.id}`).then(() => { location.hash = "#/"; }))}>
          <Trash2 aria-hidden />
          Eliminar
        </button>
      </Opcion>}
      <Alerta>{error}</Alerta>
    </Mas>
  );
}

function Fila({ a, p, repetir, cargar }: { a: Archivo; p: Proyecto; repetir: () => void; cargar: () => Promise<void> }) {
  const [avance, setAvance] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cambiar = async (nuevo: File) => {
    setError(null);
    if (!/\.(dxf|dwg)$/i.test(nuevo.name)) return setError("No es un archivo DXF ni DWG");
    if (!confirm(`«${nuevo.name}» toma el lugar de «${a.nombre_original}».${p.recintos?.archivos.includes(a.id) ? " Los cuartos se leen otra vez y se pierden las correcciones hechas en ellos y en la instalación." : ""} ¿Continuar?`)) return;
    setAvance(0);
    try {
      await subirArchivo(`/archivos/${a.id}/cambio/archivos`, nuevo, setAvance);
      await cargar();
    } catch (e) {
      setError(mensaje(e));
    }
    setAvance(null);
  };
  const abrible = a.calidad !== null;
  const nombre = <strong>{a.nombre_original}</strong>;
  const hallazgos = (a.hallazgos ?? []).filter((h) => h.gravedad !== "informa"); // lo informativo está al abrir el plano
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
        {error && <span className="bloquea" role="alert">{error}</span>}
        {avance !== null && <progress value={avance} aria-label="Subiendo el plano corregido" />}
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
      {(a.estado !== "listo" || a.calidad !== "alta" || p.uso === "reservado") && <Estado a={a} uso={p.uso} />}
      <div className="acciones">
        {a.estado === "fallido" && (
          <button onClick={repetir}>
            <RotateCw aria-hidden />
            Reintentar
          </button>
        )}
        {!p.entrega && a.rol !== "entregado" && (
          <label className={`boton ${avance === null ? "" : "apagado"}`} title="Subir la versión corregida de este plano">
            <RefreshCw aria-hidden />
            Cambiar
            <input type="file" accept=".dxf,.dwg" disabled={avance !== null} aria-label={`Cambiar ${a.nombre_original} por la versión corregida`}
              onChange={(e) => {
                if (e.target.files?.[0]) cambiar(e.target.files[0]);
                e.target.value = "";
              }}
            />
          </label>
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
            <Fila key={a.id} a={a} p={p} repetir={() => repetir(a)} cargar={cargar} />
          ))}
        </ul>
      )}
      {!p.entrega && !(p.uso === "operacion" && p.archivos.length > 0) && <Subir p={p} cargar={cargar} fallo={fallo} />}
      {p.uso !== "biblioteca" && (!p.entrega || !!p.recintos?.aprobacion) && <Opciones p={p} cargar={cargar} fallo={fallo} />}
    </main>
  );
}
