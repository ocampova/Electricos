import { Check, Download, MapPin, Upload } from "lucide-react";
import { type ReactNode, useState } from "react";
import { type Archivo, pedir, type Proyecto, subirArchivo } from "./api";
import { Alerta, contar, enCurso, fecha, mensaje } from "./comun";

/** Cerrar el proyecto: queda como está y pasa a la base de conocimiento. */
function Entrega({ p, admin, cargar }: { p: Proyecto; admin: boolean; cargar: () => Promise<void> }) {
  const [error, setError] = useState<string | null>(null);
  const [avance, setAvance] = useState<number | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const hacer = async (paso: () => Promise<unknown>) => {
    setError(null);
    setOcupado(true);
    try {
      await paso();
      await cargar();
    } catch (e) {
      setError(mensaje(e));
    }
    setAvance(null);
    setOcupado(false);
  };
  const entregar = (archivo?: string) => pedir("POST", `/proyectos/${p.id}/entrega`, { archivo: archivo ?? null });
  const conFinal = (a: File) => hacer(async () => {
    if (!/\.(dxf|dwg)$/i.test(a.name)) throw new Error("El plano final tiene que ser DWG o DXF");
    const { id } = await subirArchivo(`/proyectos/${p.id}/archivos`, a, setAvance, "entregado");
    await entregar(id);
  });
  const base = <a href={`#/equipo/${p.equipo_id}/conocimiento`}>base de conocimiento</a>;
  if (p.entrega)
    return (
      <>
        <p>
          {p.entrega.nombre} lo dio por entregado el {fecha(p.entrega.cuando)}{p.entrega.archivo && `, con el plano final ${p.entrega.archivo}`}. Está cerrado y forma parte de la {base}.
        </p>
        {admin && <div className="acciones"><button disabled={ocupado} onClick={() => hacer(() => pedir("DELETE", `/proyectos/${p.id}/entrega`))}>Reabrir el proyecto</button></div>}
        <Alerta>{error}</Alerta>
      </>
    );
  if (!admin) return <p>Cuando la casa esté terminada, quien administra el equipo la da por entregada y pasa a la {base}.</p>;
  return (
    <>
      <p>Cierra el proyecto y lo pasa a la {base}. Si retocaron el plano en AutoCAD, suba el archivo final, en DWG o DXF: así también se aprende de esos retoques.</p>
      <div className="acciones">
        <button disabled={ocupado} onClick={() => hacer(() => entregar())}>Dar por entregado</button>
        <label className={`boton ${ocupado ? "apagado" : ""}`}>
          <Upload aria-hidden />
          Entregar con el plano final
          <input type="file" accept=".dxf,.dwg" disabled={ocupado}
            onChange={(e) => {
              if (e.target.files?.[0]) conFinal(e.target.files[0]);
              e.target.value = "";
            }}
          />
        </label>
        {avance !== null && <progress value={avance} aria-label="Subiendo el plano final" />}
      </div>
      <Alerta>{error}</Alerta>
    </>
  );
}

/** Qué sigue: el proceso completo, con el paso actual abierto y lo que todavía no existe dicho con claridad. */
export function Pasos({ p, admin, reconocer, cargar }: { p: Proyecto; admin: boolean; reconocer: (a: Archivo) => void; cargar: () => Promise<void> }) {
  const planos = p.archivos.filter((a) => a.rol === "arquitectonico");
  const legibles = planos.filter((a) => a.lectura === "leido");
  const falta = p.uso === "patrones" && !p.archivos.some((a) => a.rol === "electrico_historico");
  const r = p.recintos;
  const leyendo = planos.some((a) => enCurso(a.estado) || enCurso(a.reconocimiento));
  const sinLeer = legibles.filter((a) => !r?.archivos.includes(a.id) && !enCurso(a.reconocimiento) && !enCurso(a.estado));
  // Al aprobar los recintos la instalación se propone sola. Los datos eléctricos son opcionales y no detienen a nadie.
  const actual = !legibles.length ? 0 : !r?.aprobacion || leyendo || sinLeer.length ? 1 : p.uso !== "operacion" ? 2 : p.entrega ? 6 : p.diseno?.aprobacion ? 4 : 3;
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
        {r.aprobacion.nombre} aprobó {contar(r.cantidad, "cuarto", "cuartos")} el {fecha(r.aprobacion.cuando)}. 
      </p>
      <div className="acciones">
        {revisar("Ver los cuartos", false)}
        {legibles.map((a) => (
          <a key={a.id} className="boton" href={`/api/archivos/${a.id}/control`} download>
            <Download aria-hidden />
            DXF con los cuartos marcados{legibles.length > 1 && `: ${a.nombre_original}`}
          </a>
        ))}
      </div>
    </>
  ) : (
    <>
      {r && (
        <p>
          {r.cantidad ? `Se encontraron ${contar(r.cantidad, "cuarto", "cuartos")}. Compruebe que estén bien y apruébelos.` : "No se encontraron cuartos. Puede dibujarlos sobre el plano."}
        </p>
      )}
      {sinLeer.map((a) => (
        <p key={a.id} className={a.reconocimiento === "fallido" ? "bloquea" : undefined}>
          {a.reconocimiento === "fallido" ? `${a.nombre_original}: ${a.error_reconocimiento}` : `Falta leer ${a.nombre_original}.`}
        </p>
      ))}
      <div className="acciones">
        {r && revisar("Revisar los cuartos", true)}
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
        <p>Opcional. Si no los llena, se usan los valores habituales. Agregue aquí equipos como aire acondicionado o bomba de agua.</p>
        <div className="acciones">
          <a className="boton" href={`#/proyecto/${p.id}/datos`}>Llenar los datos</a>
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
        {!z ? "No se pudo ubicar sola: hace falta al menos un cuarto cerrado bajo techo."
          : z.pendientes ? `${contar(z.dispositivos, "dispositivo ubicado", "dispositivos ubicados")}. ${z.pendientes === 1 ? "Falta resolver 1 punto" : `Faltan resolver ${z.pendientes} puntos`} para aprobar.`
          : `${contar(z.dispositivos, "dispositivo ubicado", "dispositivos ubicados")}. Compruébelos y apruebe la instalación.`}
      </p>
      <div className="acciones"><a className="boton principal" href={`#/proyecto/${p.id}/diseno`}>{z ? "Revisar la instalación" : "Abrir la instalación"}</a></div>
    </>
  );
  const planos_: ReactNode = actual < 4 ? null : (
    <>
      <p>
        El DXF es el plano original intacto, con la instalación, los cuadros, los unifilares{p.ubicacion.lamina ? ", los detalles y la ubicación" : " y los detalles"} en capas nuevas. La memoria de cálculo es un Word para que el ingeniero la complete y la firme. Los dos son borradores.
      </p>
      {!p.ubicacion.cajetin && !p.entrega && <p>Falta el propietario en el cajetín de las láminas.</p>}
      {!p.ubicacion.lamina && !p.entrega && <p>Sin lámina de ubicación. El CFIA la pide si el plano arquitectónico no la trae.</p>}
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
        <a className="boton" href={`/api/proyectos/${p.id}/memoria`} download>
          <Download aria-hidden />
          Memoria de cálculo
        </a>
        <a className="boton" href={`#/proyecto/${p.id}/ubicacion`}>
          <MapPin aria-hidden />
          {p.ubicacion.cajetin || p.ubicacion.lamina ? "Cajetín y ubicación" : "Llenar el cajetín y la ubicación"}
        </a>
      </div>
    </>
  );
  // Los datos eléctricos son opcionales: sin llenarlos no llevan la marca de hecho.
  const saltado = p.uso === "operacion" && actual > 2 && !p.requisitos?.completados ? 2 : -1;
  const listos = p.uso === "operacion" ? 6 : 3;

  const pasos: [string, ReactNode][] = [
    [p.uso === "patrones" ? "Subir los dos planos" : "Subir el plano arquitectónico", subir],
    ["Confirmar los cuartos", actual > 0 && recintos],
    ...(p.uso === "operacion" ? ([["Equipos y datos eléctricos", datos], ["Revisar la instalación", instalacion], ["Descargar el plano y la memoria", planos_], ["Dar por entregado", actual >= 4 && <Entrega p={p} admin={admin} cargar={cargar} />]] as [string, ReactNode][]) : []),
    ...(p.uso === "patrones" ? ([["Aprender del diseño eléctrico", <p>El plano eléctrico ya está en la <a href={`#/equipo/${p.equipo_id}/conocimiento`}>base de conocimiento</a>.</p>]] as [string, ReactNode][]) : []),
  ];
  return (
    <ol className="pasos" aria-label="Pasos del proyecto">
      {pasos.map(([nombre, contenido], i) => (
        <li key={nombre} className={i === saltado ? "hecho saltado" : i < actual ? "hecho" : i >= listos ? "futuro" : ""} aria-current={i === actual && i < listos ? "step" : undefined}>
          <i>{i < actual && i !== saltado ? <Check aria-label="Hecho" /> : i + 1}</i>
          <div>
            <h2>{nombre}</h2>
            {contenido}
          </div>
        </li>
      ))}
    </ol>
  );
}
