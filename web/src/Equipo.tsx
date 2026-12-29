import { Check, Copy, Share2, UserPlus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { type Equipo, pedir, type RolEquipo, type Yo } from "./api";
import { Alerta, contar, fecha, mensaje } from "./comun";

const ROL: Record<RolEquipo, string> = { admin: "Administra", miembro: "Integrante" };

function Enlace({ token, dias, equipo }: { token: string; dias: number; equipo: string }) {
  const url = `${location.origin}/#/invitacion/${token}`;
  const [copiado, setCopiado] = useState(false);
  return (
    <div className="enlace-nuevo">
      <label>
        Enlace de invitación
        <input readOnly value={url} onFocus={(e) => e.target.select()} />
      </label>
      <p className="menor">
        Mándelo solo a esa persona. Sirve una vez, vence en {contar(dias, "día", "días")} y no se vuelve a mostrar.
      </p>
      <div className="acciones">
        <button
          onClick={() =>
            navigator.clipboard.writeText(url).then(
              () => setCopiado(true),
              () => {}, // el enlace queda a la vista para copiarlo a mano
            )
          }
        >
          {copiado ? <Check aria-hidden /> : <Copy aria-hidden />}
          <span aria-live="polite">{copiado ? "Copiado" : "Copiar"}</span>
        </button>
        {"share" in navigator && (
          <button onClick={() => navigator.share({ title: `Invitación a ${equipo}`, url }).catch(() => {})}>
            <Share2 aria-hidden />
            Compartir
          </button>
        )}
      </div>
    </div>
  );
}

export function VerEquipo({ id, yo, recargar, fallo }: { id: string; yo: Yo; recargar: () => unknown; fallo: (e: unknown) => void }) {
  const [equipo, setEquipo] = useState<Equipo | null>(null);
  const [enlace, setEnlace] = useState<{ token: string; dias: number } | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [invitando, setInvitando] = useState(false);
  const [quitar, setQuitar] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cargar = useCallback(() => pedir<Equipo>("GET", `/equipos/${id}`).then(setEquipo).catch(fallo), [id, fallo]);
  useEffect(() => {
    cargar();
  }, [cargar]);
  if (!equipo) return <main className="pagina" aria-busy />;

  const administra = equipo.rol === "admin";
  const hacer = async (metodo: string, ruta: string, cuerpo?: object) => {
    setError(null);
    try {
      const r = await pedir<{ token: string; dias: number }>(metodo, `/equipos/${id}${ruta}`, cuerpo);
      await cargar();
      return r;
    } catch (e) {
      setError(mensaje(e));
    }
  };
  const invitar = async (rol: RolEquipo) => {
    const r = await hacer("POST", "/invitaciones", { rol });
    if (r) {
      setEnlace(r);
      setInvitando(false);
    }
  };
  const sacar = async (miembro: string) => {
    if (miembro !== yo.id) {
      await hacer("DELETE", `/miembros/${miembro}`);
      return setQuitar(null);
    }
    try {
      await pedir("DELETE", `/equipos/${id}/miembros/${miembro}`);
      await recargar();
      location.hash = "#/";
    } catch (e) {
      setError(mensaje(e));
      setQuitar(null);
    }
  };
  return (
    <main className="pagina angosta">
      <div className="titulo">
        <h1>{equipo.nombre}</h1>
        {administra && !invitando && (
          <button className="principal" onClick={() => setInvitando(true)}>
            <UserPlus aria-hidden />
            Invitar
          </button>
        )}
      </div>
      <p className="suave">Solo estas personas ven los proyectos del equipo.</p>
      <Alerta>{error}</Alerta>
      {invitando && (
        <form
          className="nuevo"
          onSubmit={(e) => {
            e.preventDefault();
            invitar(new FormData(e.currentTarget).get("rol") as RolEquipo);
          }}
        >
          <fieldset>
            <legend>¿Qué podrá hacer?</legend>
            <label className="opcion">
              <input type="radio" name="rol" value="miembro" defaultChecked />
              <span>
                <strong>Integrante</strong>
                Trabaja en todos los proyectos del equipo.
              </span>
            </label>
            <label className="opcion">
              <input type="radio" name="rol" value="admin" />
              <span>
                <strong>Administra</strong>
                Además, aprueba, invita y saca personas.
              </span>
            </label>
          </fieldset>
          <div className="acciones">
            <button className="principal">Crear enlace</button>
            <button type="button" onClick={() => setInvitando(false)}>
              Cancelar
            </button>
          </div>
        </form>
      )}
      {equipo.solicitudes.length > 0 && (
        <section>
          <h2>Piden una cuenta</h2>
          <p className="suave">Acepte solo a quien conozca. Verá todos los proyectos de {equipo.nombre}.</p>
          <ul className="personas">
            {equipo.solicitudes.map((s) => (
              <li key={s.id}>
                <div>
                  <strong>{s.nombre}</strong>
                  <span className="menor">{s.correo}</span>
                </div>
                <span className="acciones">
                  {[true, false].map((invitar) => (
                    <button
                      key={String(invitar)}
                      className={invitar ? "principal" : undefined}
                      disabled={ocupado}
                      onClick={async () => {
                        setOcupado(true);
                        await hacer("POST", `/solicitudes/${s.id}`, { invitar });
                        setOcupado(false);
                        recargar();
                      }}
                    >
                      {invitar ? "Aceptar" : "Descartar"}
                    </button>
                  ))}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {enlace && <Enlace key={enlace.token} {...enlace} equipo={equipo.nombre} />}
      <ul className="personas">
        {equipo.miembros.map((m) => (
          <li key={m.id}>
            <div>
              <strong>
                {m.nombre}
                {m.id === yo.id && " (usted)"}
              </strong>
              <span className="menor">{m.usuario}</span>
            </div>
            {administra ? (
              <select
                aria-label={`Rol de ${m.nombre}`}
                value={m.rol}
                onChange={async (e) => {
                  await hacer("PATCH", `/miembros/${m.id}`, { rol: e.target.value });
                  if (m.id === yo.id) recargar();
                }}
              >
                <option value="admin">{ROL.admin}</option>
                <option value="miembro">{ROL.miembro}</option>
              </select>
            ) : (
              <span className="suave">{ROL[m.rol]}</span>
            )}
            {(administra || m.id === yo.id) &&
              (quitar === m.id ? (
                <span className="acciones">
                  <button className="peligro" onClick={() => sacar(m.id)}>
                    {m.id === yo.id ? "Sí, salir" : "Sí, sacar"}
                  </button>
                  <button onClick={() => setQuitar(null)}>No</button>
                </span>
              ) : (
                <button onClick={() => setQuitar(m.id)}>{m.id === yo.id ? "Salir del equipo" : "Sacar"}</button>
              ))}
          </li>
        ))}
      </ul>
      <section>
        <h2>Base de conocimiento</h2>
        <p className="suave">El programa aprende de los planos ya hechos que ustedes suben y de las casas que entregan.</p>
        <p><a href={`#/equipo/${id}/conocimiento`}>Abrir la base de conocimiento</a></p>
      </section>
      {equipo.invitaciones.length > 0 && (
        <section>
          <h2>Invitaciones sin usar</h2>
          <ul className="personas">
            {equipo.invitaciones.map((i) => (
              <li key={i.id}>
                <div>
                  <strong>{ROL[i.rol]}</strong>
                  <span className="menor">
                    De {i.creada_por}, vence el {fecha(i.vence)}
                  </span>
                </div>
                <button
                  onClick={async () => {
                    if (await hacer("DELETE", `/invitaciones/${i.id}`)) setEnlace(null);
                  }}
                >
                  Anular
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
