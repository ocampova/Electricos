import { useCallback, useEffect, useState } from "react";
import { type Aprendizaje, type Costumbre, pedir } from "./api";
import { Alerta, contar, fecha, mensaje } from "./comun";
import { nombreTipo } from "./plano";

const MINIMO = 3; // casas aprobadas para que algo cuente como costumbre
const metros = (v: number) => `${v.toLocaleString("es-CR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m`;
const minuscula = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

/** La costumbre en una frase. */
function frase(c: Costumbre, tipos: Record<string, string>): string {
  const tipo = c.tipo ? tipos[c.tipo] ?? c.tipo : "";
  const cuarto = c.cuarto ? nombreTipo(c.cuarto).toLowerCase() : "";
  if (c.que === "altura") return `${tipo}: a ${metros(c.valor!)} del piso`;
  if (c.que === "luces") return `Luces en ${cuarto}: una cada ${metros(c.valor!)}`;
  if (c.que === "quitar") return `En ${cuarto}, no poner ${minuscula(tipo)}`;
  if (c.que === "agregar") return `En cada ${cuarto}, agregar ${c.valor! > 1 ? `${c.valor} de ` : ""}${minuscula(tipo)}`;
  if (c.que === "tablero") return `Tablero en ${cuarto}`;
  return c.valor ? `Se volvió a la versión ${c.valor}` : "Se volvió a la propuesta original";
}

export function Aprende({ id, admin, fallo }: { id: string; admin: boolean; fallo: (e: unknown) => void }) {
  const [a, setA] = useState<Aprendizaje | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const cargar = useCallback(() => pedir<Aprendizaje>("GET", `/equipos/${id}/aprendizaje`).then(setA).catch(fallo), [id, fallo]);
  useEffect(() => {
    cargar();
  }, [cargar]);
  if (!a)
    return (
      <main className="pagina angosta" aria-busy>
        <p role="status">Comparando las casas aprobadas…</p>
      </main>
    );
  const enviar = async (ruta: string, cuerpo: object) => {
    setOcupado(true);
    setError(null);
    try {
      await pedir("POST", `/equipos/${id}/aprendizaje${ruta}`, cuerpo);
    } catch (e) {
      setError(mensaje(e));
    }
    await cargar();
    setOcupado(false);
  };
  const ultimas = a.acierto.slice(-3);
  const bien = Math.round(ultimas.reduce((s, x) => s + x, 0) / ultimas.length);
  return (
    <main className="pagina angosta">
      <h1>Lo aprendido</h1>
      <p className="suave">
        {a.casas < MINIMO
          ? `Hacen falta ${MINIMO} casas con la instalación aprobada para reconocer una costumbre. ${a.casas ? `${a.casas === 1 ? "Va" : "Van"} ${a.casas}.` : "Todavía no hay ninguna."}`
          : `En las últimas ${ultimas.length} casas, ${bien} % de lo que propuso el programa quedó sin cambios.`}
      </p>
      <Alerta>{error}</Alerta>
      {a.sugerencias.length > 0 && (
        <section>
          <h2>Sugerencias</h2>
          <p className="suave">Salen de lo que ustedes corrigieron varias veces. Cada una se probó en {contar(a.casas, "casa aprobada", "casas aprobadas")}.</p>
          <ul className="personas">
            {a.sugerencias.map((s) => (
              <li key={s.huella}>
                <div>
                  <strong>{frase(s, a.tipos)}</strong>
                  <span className="menor">
                    Lo cambiaron así en {s.veces} de {contar(s.de, "casa", "casas")}. Habría {Math.round((1 - s.despues / s.antes) * 100) || "menos de 1"} % menos que corregir.
                  </span>
                </div>
                {admin && (
                  <span className="acciones">
                    <button className="principal" disabled={ocupado} onClick={() => enviar("", { accion: "adoptar", huella: s.huella })}>Adoptar</button>
                    <button disabled={ocupado} onClick={() => enviar("", { accion: "descartar", huella: s.huella })}>Descartar</button>
                  </span>
                )}
              </li>
            ))}
          </ul>
          {!admin && <p className="menor">Solo quien administra el equipo puede adoptarlas.</p>}
        </section>
      )}
      {a.casas >= MINIMO && !a.sugerencias.length && (
        <section>
          <h2>Sugerencias</h2>
          <p className="suave">Ninguna por ahora: no hay correcciones que se repitan.</p>
        </section>
      )}
      {a.costumbres.length > 0 && (
        <section>
          <h2>Así propone ahora</h2>
          <ul className="personas">
            {a.costumbres.map((c) => <li key={JSON.stringify(c)}>{frase(c, a.tipos)}</li>)}
          </ul>
          <p className="menor">Vale para las propuestas nuevas de este equipo. Las reglas y los cálculos no cambian.</p>
        </section>
      )}
      {a.versiones.length > 0 && (
        <section>
          <h2>Cambios</h2>
          <ul className="personas">
            {a.versiones.map((v, i) => {
              const antes = a.versiones[i + 1]?.numero ?? 0;
              return (
                <li key={v.numero}>
                  <div>
                    <strong>{frase(v.motivo, a.tipos)}</strong>
                    <span className="menor">Versión {v.numero}, {v.nombre}, {fecha(v.creado)}</span>
                  </div>
                  {admin && i === 0 && (
                    <button disabled={ocupado} onClick={() => enviar("/volver", { numero: antes })}>Deshacer</button>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </main>
  );
}
