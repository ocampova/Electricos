import "@fontsource-variable/archivo/wght.css";
import { ChevronRight, CircleHelp, FolderOpen, LibraryBig, UserRound, UsersRound } from "lucide-react";
import { StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { ErrorApi, hayVersionNueva, pedir, type Proyecto, type Yo } from "./api";
import { Alerta, enCurso, mensaje } from "./comun";
import { Ayuda } from "./Ayuda";
import { Cuenta } from "./Cuenta";
import { Calculo } from "./Calculo";
import { Instalacion } from "./Diseno";
import { BaseConocimiento } from "./Conocimiento";
import { DatosElectricos } from "./Datos";
import { Entrar } from "./Entrar";
import { VerEquipo } from "./Equipo";
import { Invitacion } from "./Invitacion";
import { VerProyecto } from "./Proyecto";
import { Proyectos } from "./Proyectos";
import { Recintos } from "./Recintos";
import { ClaveNueva, ConfirmarCorreo, Olvide, PedirCuenta } from "./Recuperar";
import { Ubicacion } from "./Ubicacion";
import { Visor } from "./Visor";
import logo from "./logo.svg";
import "./estilo.css";

/** La dirección es #/proyecto/<id>/archivo/<id>, para que el botón Atrás funcione. */
function useRuta() {
  const [ruta, setRuta] = useState(location.hash);
  useEffect(() => {
    const cambio = () => setRuta(location.hash);
    addEventListener("hashchange", cambio);
    return () => removeEventListener("hashchange", cambio);
  }, []);
  const [, seccion, id, parte, archivo] = ruta.split("/");
  return { seccion, id, archivo, parte, proyecto: seccion === "proyecto" ? id : undefined };
}

function App() {
  const [yo, setYo] = useState<Yo | null | undefined>(undefined); // undefined: aún no se sabe
  const [conError, setConError] = useState<{ donde: string; texto: string } | null>(null);
  const [cargado, setCargado] = useState<Proyecto | null>(null);
  const [elegido, setElegido] = useState(() => localStorage.getItem("equipo"));
  const { seccion, id, proyecto, archivo, parte } = useRuta();
  const p = cargado?.id === proyecto ? cargado : null;
  const equipo = yo?.equipos.find((e) => e.id === elegido)?.id ?? yo?.equipos[0]?.id;
  const elegir = useCallback((e: string) => {
    localStorage.setItem("equipo", e);
    setElegido(e);
  }, []);

  const fallo = useCallback((e: unknown) => {
    if (e instanceof ErrorApi && e.estado === 401) setYo(null);
    else setConError({ donde: e instanceof ErrorApi ? e.donde : location.hash, texto: mensaje(e) });
  }, []);
  const quien = useCallback(() => pedir<Yo>("GET", "/yo").then(setYo).catch(fallo), [fallo]);
  const cargar = useCallback(
    async () => {
      if (proyecto) await pedir<Proyecto>("GET", `/proyectos/${proyecto}`).then(setCargado).catch(fallo);
    },
    [proyecto, fallo],
  );
  useEffect(() => {
    quien();
  }, [quien]);
  useEffect(() => {
    setConError(null);
    if (yo) cargar();
  }, [yo, seccion, id, cargar]);
  // Un proyecto abierto por enlace puede ser de otro equipo: al volver se muestran los suyos.
  useEffect(() => {
    if (p) elegir(p.equipo_id);
  }, [p, elegir]);
  const analizando = p?.archivos.some((a) => enCurso(a.estado) || enCurso(a.reconocimiento)) || p?.diseno?.repasando || p?.diseno?.planos.some((a) => enCurso(a.estado));
  useEffect(() => {
    if (!analizando) return;
    const t = setInterval(cargar, 2000);
    return () => clearInterval(t);
  }, [analizando, cargar]);

  const [vieja, setVieja] = useState(false);
  useEffect(() => {
    const avisar = () => setVieja(true);
    const mirar = () => document.visibilityState === "visible" && void pedir("GET", "/salud").catch(() => {});
    addEventListener("version-nueva", avisar);
    document.addEventListener("visibilitychange", mirar);
    const t = setInterval(mirar, 5 * 60_000);
    return () => {
      removeEventListener("version-nueva", avisar);
      document.removeEventListener("visibilitychange", mirar);
      clearInterval(t);
    };
  }, []);
  // Al pasar de una página a otra no hay nada a medias: es el momento de cargar la versión nueva.
  useEffect(() => {
    if (hayVersionNueva()) location.reload();
  }, [seccion, id, parte, archivo]);

  const enBase = seccion === "equipo" && (parte === "conocimiento" || parte === "aprendizaje");
  const error = conError?.donde === location.hash ? conError.texto : null; // el de otra página ya no importa
  const abierto = p?.archivos.find((a) => a.id === archivo);
  const pagina = abierto?.nombre_original ?? (parte === "recintos" ? "Cuartos" : parte === "datos" ? "Datos eléctricos" : parte === "calculo" ? "Cuadro de cargas" : parte === "ubicacion" ? "Cajetín y ubicación" : parte === "diseno" ? "Instalación" : undefined);
  useEffect(() => {
    document.title = [pagina ?? (enBase ? "Base de conocimiento" : seccion === "ayuda" ? "Ayuda" : undefined), p?.nombre, "Eléctricos"].filter(Boolean).join(" · ");
  }, [pagina, p, enBase, seccion]);

  if (seccion === "invitacion" && yo !== undefined)
    return (
      <Invitacion
        key={id}
        token={id}
        yo={yo}
        listo={async (nuevo) => {
          elegir(nuevo);
          await quien();
          location.replace("#/"); // el enlace gastado no queda en el historial
        }}
      />
    );
  if (seccion === "recuperar")
    return (
      <ClaveNueva
        key={id}
        token={id}
        listo={async () => {
          await quien();
          location.replace("#/");
        }}
      />
    );
  if (seccion === "correo") return <ConfirmarCorreo key={id} token={id} listo={quien} />;
  if (yo === null && seccion === "ayuda") return <Ayuda />;
  if (yo === null && seccion === "olvide") return <Olvide />;
  if (yo === null && seccion === "crear-cuenta") return <PedirCuenta />;
  if (yo === null) return <Entrar listo={quien} />;
  return (
    <>
      <header>
        <a className="marca" href="#/">
          <img src={logo} alt="" width="28" height="28" />
          <span>Eléctricos</span>
        </a>
        {p && (
          <nav className="migas" aria-label="Ubicación">
            <ChevronRight aria-hidden />
            <a href={p.uso === "biblioteca" ? `#/equipo/${p.equipo_id}/conocimiento` : `#/proyecto/${p.id}`} aria-current={pagina ? undefined : "page"}>
              {p.nombre}
            </a>
            {pagina && (
              <>
                <ChevronRight aria-hidden />
                <span aria-current="page">{pagina}</span>
              </>
            )}
          </nav>
        )}
        {yo && (
          <nav className="menu" aria-label="Secciones">
            {([
              ["#/", "Proyectos", FolderOpen, !seccion || (!!proyecto && p?.uso !== "biblioteca")],
              ...(equipo ? [
                [`#/equipo/${equipo}/conocimiento`, "Conocimiento", LibraryBig, enBase || p?.uso === "biblioteca"],
                [`#/equipo/${equipo}`, "Equipo", UsersRound, seccion === "equipo" && !enBase],
              ] : []),
              ["#/ayuda", "Ayuda", CircleHelp, seccion === "ayuda"],
              ["#/cuenta", "Mi cuenta", UserRound, seccion === "cuenta"],
            ] as [string, string, typeof FolderOpen, boolean][]).map(([a, nombre, Icono, aqui]) => (
              <a key={nombre} href={a} aria-current={aqui ? "page" : undefined}>
                <Icono aria-hidden />
                <span>{nombre}</span>
              </a>
            ))}
          </nav>
        )}
      </header>
      {vieja && (
        <p className="cerrado" role="status">
          Hay una versión nueva del programa. Guarde lo que esté haciendo y <button className="enlace" onClick={() => location.reload()}>recargue la página</button>
        </p>
      )}
      {p?.entrega && ["recintos", "datos", "diseno", "ubicacion"].includes(parte ?? "") && (
        <p className="cerrado" role="status">
          Este proyecto está entregado: puede verlo, pero los cambios no se guardan. <a href={`#/proyecto/${p.id}`}>Ir al proyecto para reabrirlo</a>
        </p>
      )}
      {error ? (
        <main className="pagina">
          <Alerta>{error}</Alerta>
          <a href="#/">Volver a los proyectos</a>
        </main>
      ) : !yo ? null : seccion === "ayuda" ? (
        <Ayuda equipo={equipo} />
      ) : seccion === "cuenta" ? (
        <Cuenta yo={yo} elegir={elegir} recargar={quien} salir={() => pedir("DELETE", "/sesion").then(() => setYo(null), fallo)} />
      ) : enBase ? (
        <BaseConocimiento key={id} id={id} admin={yo.equipos.find((e) => e.id === id)?.rol === "admin"} fallo={fallo} />
      ) : seccion === "equipo" ? (
        <VerEquipo key={id} id={id} yo={yo} recargar={quien} fallo={fallo} />
      ) : !equipo ? (
        <main className="pagina angosta">
          <h1>Todavía no está en un equipo</h1>
          <p className="suave">Pida un enlace de invitación a quien administra el equipo y ábralo aquí.</p>
        </main>
      ) : !proyecto ? (
        <Proyectos key={equipo} yo={yo} equipo={equipo} elegir={elegir} fallo={fallo} />
      ) : !p ? (
        <main className="pagina" aria-busy>
          <p>Cargando el proyecto…</p>
        </main>
      ) : abierto ? (
        <Visor key={abierto.id} a={abierto} p={p} cargar={cargar} fallo={fallo} />
      ) : parte === "datos" ? (
        <DatosElectricos key={p.id} p={p} cargar={cargar} fallo={fallo} />
      ) : parte === "ubicacion" ? (
        <Ubicacion key={p.id} p={p} cargar={cargar} fallo={fallo} />
      ) : parte === "diseno" ? (
        <Instalacion key={p.id} p={p} admin={yo.equipos.find((e) => e.id === p.equipo_id)?.rol === "admin"} cargar={cargar} fallo={fallo} />
      ) : parte === "calculo" ? (
        <Calculo key={p.id} p={p} fallo={fallo} />
      ) : parte === "recintos" ? (
        <Recintos key={p.id} p={p} admin={yo.equipos.find((e) => e.id === p.equipo_id)?.rol === "admin"} cargar={cargar} fallo={fallo} />
      ) : (
        <VerProyecto key={p.id} p={p} admin={yo.equipos.find((e) => e.id === p.equipo_id)?.rol === "admin"} cargar={cargar} fallo={fallo} />
      )}
    </>
  );
}

createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
