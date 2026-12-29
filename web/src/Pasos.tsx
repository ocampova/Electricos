import { Check, Download } from "lucide-react";
import type { ReactNode } from "react";
import type { Archivo, Proyecto } from "./api";
import { contar, enCurso, fecha } from "./comun";

/** Qué sigue: el proceso completo, con el paso actual abierto y lo que todavía no existe dicho con claridad. */
export function Pasos({ p, reconocer }: { p: Proyecto; reconocer: (a: Archivo) => void }) {
  const planos = p.archivos.filter((a) => a.rol === "arquitectonico");
  const legibles = planos.filter((a) => a.lectura === "leido");
  const falta = p.uso === "patrones" && !p.archivos.some((a) => a.rol === "electrico_historico");
  const r = p.recintos;
  const leyendo = planos.some((a) => enCurso(a.estado) || enCurso(a.reconocimiento));
  const sinLeer = legibles.filter((a) => !r?.archivos.includes(a.id) && !enCurso(a.reconocimiento) && !enCurso(a.estado));
  // Los datos eléctricos pueden quedar vacíos: no detienen a quien ya tiene una instalación.
  const actual = !legibles.length ? 0 : !r?.aprobacion || leyendo || sinLeer.length ? 1 : p.uso !== "operacion" ? 2 : p.diseno?.aprobacion ? 4 : p.diseno || p.requisitos?.completados ? 3 : 2;
  const revisar = (texto: string, principal: boolean) => (
    <a className={`boton ${principal ? "principal" : ""}`} href={`#/proyecto/${p.id}/recintos`}>
      {texto}
    </a>
  );

  const subir: ReactNode = legibles.length ? (
    <p>
      {contar(legibles.length, "plano legible", "planos legibles")}.{falta && " Falta el plano eléctrico de este proyecto."}
    </p>
  ) : planos.length ? (
    <p>{leyendo ? "Analizando el plano…" : "Todavía no hay un plano que se pueda leer. Revise los avisos de abajo."}</p>
  ) : (
    <p>Falta el plano arquitectónico.</p>
  );
  const recintos: ReactNode = leyendo ? (
    <p role="status">Buscando cuartos, puertas y ventanas. Tarda menos de un minuto en un plano normal.</p>
  ) : r?.aprobacion && !sinLeer.length ? (
    <>
      <p>
        {r.aprobacion.nombre} aprobó {contar(r.cantidad, "recinto", "recintos")} el {fecha(r.aprobacion.cuando)}. El programa había
        acertado {r.aprobacion.acierto.con_tipo} de {r.aprobacion.acierto.recintos} sin ayuda.
      </p>
      <div className="acciones">
        {revisar("Ver los recintos", false)}
        {legibles.map((a) => (
          <a key={a.id} className="boton" href={`/api/archivos/${a.id}/control`} download>
            <Download aria-hidden />
            Plano de control{legibles.length > 1 && `: ${a.nombre_original}`}
          </a>
        ))}
      </div>
    </>
  ) : (
    <>
      {r && (
        <p>
          {r.cantidad ? `Se encontraron ${contar(r.cantidad, "recinto", "recintos")}. Compruebe que estén bien y apruébelos.` : "No se encontraron recintos. Puede dibujarlos sobre el plano."}
        </p>
      )}
      {sinLeer.map((a) => (
        <p key={a.id} className={a.reconocimiento === "fallido" ? "bloquea" : undefined}>
          {a.reconocimiento === "fallido" ? `${a.nombre_original}: ${a.error_reconocimiento}` : `Falta leer ${a.nombre_original}.`}
        </p>
      ))}
      <div className="acciones">
        {r && revisar("Revisar los recintos", true)}
        {sinLeer.map((a) => (
          <button key={a.id} onClick={() => reconocer(a)}>
            {a.reconocimiento === "fallido" ? "Intentar de nuevo" : "Buscar los cuartos"}
          </button>
        ))}
      </div>
    </>
  );

  const q = p.requisitos;
  const datos: ReactNode = q?.completados ? (
    <>
      <p>
        {contar(q.equipos, "equipo", "equipos")} con carga propia.{" "}
        {q.pendientes ? `${contar(q.pendientes, "dato vacío", "datos vacíos")}.` : "Todos los datos están llenos."}
      </p>
      <div className="acciones">
        <a className="boton" href={`#/proyecto/${p.id}/calculo`}>Ver el cuadro de cargas</a>
        <a className="boton" href={`#/proyecto/${p.id}/datos`}>Cambiar los datos</a>
      </div>
    </>
  ) : (
    actual >= 2 && (
      <>
        <p>
          {actual === 2
            ? "Equipos de la casa, conductores y servicio. Puede dejar vacío lo que no sepa, o ver ya el cuadro con valores habituales."
            : "Sin llenar. Se usan valores habituales, marcados para revisar."}
        </p>
        <div className="acciones">
          <a className={`boton ${actual === 2 ? "principal" : ""}`} href={`#/proyecto/${p.id}/datos`}>Llenar los datos</a>
          <a className="boton" href={`#/proyecto/${p.id}/calculo`}>Ver el cuadro de cargas</a>
        </div>
      </>
    )
  );
  const z = p.diseno;
  const k = z?.aprobacion?.acierto;
  const instalacion: ReactNode = actual < 3 ? null : z?.aprobacion && k ? (
    <>
      <p>
        {z.aprobacion.nombre} aprobó {contar(z.dispositivos, "dispositivo", "dispositivos")} el {fecha(z.aprobacion.cuando)}. De los {k.propuestos} que propuso el programa, {k.sin_cambio} quedaron sin cambios.
      </p>
      <div className="acciones"><a className="boton" href={`#/proyecto/${p.id}/diseno`}>Ver la instalación</a></div>
    </>
  ) : (
    <>
      <p>
        {!z ? "El programa ubica tomacorrientes, luces, apagadores, equipos y tablero, y usted los corrige sobre el plano."
          : z.pendientes ? `${contar(z.dispositivos, "dispositivo ubicado", "dispositivos ubicados")}. ${z.pendientes === 1 ? "Falta resolver 1 punto" : `Faltan resolver ${z.pendientes} puntos`} para aprobar.`
          : `${contar(z.dispositivos, "dispositivo ubicado", "dispositivos ubicados")}. Compruébelos y apruebe la instalación.`}
      </p>
      <div className="acciones"><a className="boton principal" href={`#/proyecto/${p.id}/diseno`}>{z ? "Revisar la instalación" : "Proponer la instalación"}</a></div>
    </>
  );
  const planos_: ReactNode = actual < 4 ? null : (
    <>
      <p>El plano original intacto, con la instalación, los cuadros y el diagrama unifilar en capas nuevas. Es un borrador que un ingeniero debe revisar.</p>
      <div className="acciones">
      {z!.planos.map((a) =>
        a.estado === "listo" ? (
          <a key={a.id} className="boton principal" href={`/api/archivos/${a.id}/electrico`} download>
            <Download aria-hidden />
            Descargar DXF{z!.planos.length > 1 && `: ${a.nombre_original}`}
          </a>
        ) : a.estado === "fallido" ? (
          <p key={a.id} className="bloquea">{a.nombre_original}: {a.error}</p>
        ) : (
          <p key={a.id} role="status">Generando el plano…</p>
        ))}
      </div>
    </>
  );
  const listos = p.uso === "operacion" ? 5 : 2; // los pasos que ya existen

  const pasos: [string, ReactNode][] = [
    [p.uso === "patrones" ? "Subir los dos planos" : "Subir el plano arquitectónico", subir],
    ["Confirmar los recintos", actual > 0 && recintos],
    ...(p.uso === "operacion" ? ([["Datos eléctricos y cuadro de cargas", datos], ["Revisar la instalación", instalacion], ["Descargar el plano eléctrico", planos_]] as [string, ReactNode][]) : []),
    ...(p.uso === "patrones" ? ["Aprender del diseño eléctrico"] : []).map((n): [string, ReactNode] => [n, <p>En construcción</p>]),
  ];
  return (
    <ol className="pasos" aria-label="Pasos del proyecto">
      {pasos.map(([nombre, contenido], i) => (
        <li key={nombre} className={i < actual ? "hecho" : i >= listos ? "futuro" : ""} aria-current={i === actual && i < listos ? "step" : undefined}>
          <i>{i < actual ? <Check aria-label="Hecho" /> : i + 1}</i>
          <div>
            <h2>{nombre}</h2>
            {contenido}
          </div>
        </li>
      ))}
    </ol>
  );
}
