import "@fontsource-variable/archivo/wght.css";
import { ChevronRight, LogOut } from "lucide-react";
import { StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { ErrorApi, pedir, type Proyecto } from "./api";
import { Alerta, mensaje } from "./comun";
import { Entrar } from "./Entrar";
import { VerProyecto } from "./Proyecto";
import { Proyectos } from "./Proyectos";
import { Visor } from "./Visor";
import "./estilo.css";

/** La dirección es #/proyecto/<id>/archivo/<id>, para que el botón Atrás funcione. */
function useRuta() {
  const [ruta, setRuta] = useState(location.hash);
  useEffect(() => {
    const cambio = () => setRuta(location.hash);
    addEventListener("hashchange", cambio);
    return () => removeEventListener("hashchange", cambio);
  }, []);
  const [, , proyecto, , archivo] = ruta.split("/");
  return { proyecto, archivo };
}

function App() {
  const [nombre, setNombre] = useState<string | null | undefined>(undefined); // undefined: aún no se sabe
  const [error, setError] = useState<string | null>(null);
  const [cargado, setCargado] = useState<Proyecto | null>(null);
  const { proyecto, archivo } = useRuta();
  const p = cargado?.id === proyecto ? cargado : null;

  const fallo = useCallback((e: unknown) => {
    if (e instanceof ErrorApi && e.estado === 401) setNombre(null);
    else setError(mensaje(e));
  }, []);
  const quien = useCallback(() => {
    pedir<{ nombre: string }>("GET", "/yo")
      .then((y) => setNombre(y.nombre))
      .catch(fallo);
  }, [fallo]);
  const cargar = useCallback(
    async () => {
      if (proyecto) await pedir<Proyecto>("GET", `/proyectos/${proyecto}`).then(setCargado).catch(fallo);
    },
    [proyecto, fallo],
  );
  useEffect(quien, [quien]);
  useEffect(() => {
    setError(null);
    if (nombre) cargar();
  }, [nombre, cargar]);
  const analizando = p?.archivos.some((a) => a.estado === "pendiente" || a.estado === "en_curso");
  useEffect(() => {
    if (!analizando) return;
    const t = setInterval(cargar, 2000);
    return () => clearInterval(t);
  }, [analizando, cargar]);

  const abierto = p?.archivos.find((a) => a.id === archivo);
  useEffect(() => {
    document.title = [abierto?.nombre_original, p?.nombre, "Electricos"].filter(Boolean).join(" · ");
  }, [abierto, p]);

  if (nombre === null) return <Entrar listo={quien} />;
  return (
    <>
      <header>
        <nav aria-label="Ubicación">
          <a href="#/">{proyecto ? "Proyectos" : "Electricos"}</a>
          {p && (
            <>
              <ChevronRight aria-hidden />
              <a href={`#/proyecto/${p.id}`} aria-current={abierto ? undefined : "page"}>
                {p.nombre}
              </a>
            </>
          )}
          {abierto && (
            <>
              <ChevronRight aria-hidden />
              <span aria-current="page">{abierto.nombre_original}</span>
            </>
          )}
        </nav>
        {nombre && (
          <div className="cuenta">
            <span>{nombre}</span>
            <button onClick={() => pedir("DELETE", "/sesion").then(() => setNombre(null), fallo)}>
              <LogOut aria-hidden />
              Salir
            </button>
          </div>
        )}
      </header>
      {error ? (
        <main className="pagina">
          <Alerta>{error}</Alerta>
          <a href="#/">Volver a los proyectos</a>
        </main>
      ) : !nombre ? null : !proyecto ? (
        <Proyectos fallo={fallo} />
      ) : !p ? (
        <main className="pagina" aria-busy>
          <p>Cargando el proyecto…</p>
        </main>
      ) : abierto ? (
        <Visor key={abierto.id} a={abierto} p={p} cargar={cargar} fallo={fallo} />
      ) : (
        <VerProyecto key={p.id} p={p} cargar={cargar} fallo={fallo} />
      )}
    </>
  );
}

createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
