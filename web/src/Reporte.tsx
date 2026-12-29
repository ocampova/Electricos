import type { ReactNode } from "react";
import type { Diagnostico } from "./api";

const GRAVEDAD = { bloquea: "Bloquea", atencion: "Atención", informa: "Informa" };
const CALIDAD = {
  alta: "Calidad alta: sin problemas detectados.",
  media: "Calidad media: se puede trabajar, con puntos por revisar.",
  baja: "Calidad baja: hay que corregir el archivo antes de seguir.",
};

function Tabla({ titulo, columnas, filas }: { titulo: string; columnas: string[]; filas: ReactNode[][] }) {
  if (!filas.length) return null;
  return (
    <details open={filas.length <= 12}>
      <summary>
        {titulo} ({filas.length})
      </summary>
      <div className="desliza">
        <table>
          <thead>
            <tr>
              {columnas.map((c) => (
                <th key={c}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filas.map((f, i) => (
              <tr key={i}>
                {f.map((v, j) => (
                  <td key={j}>{v}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export function Reporte({ d }: { d: Diagnostico }) {
  const u = d.unidades?.estimada ?? d.unidades?.declarada ?? "unidades";
  const medida = (ancho: number, alto: number) => `${ancho.toLocaleString("es-CR")} × ${alto.toLocaleString("es-CR")} ${u}`;
  const datos: [string, ReactNode][] = d.unidades
    ? [
        ["Unidad declarada", d.unidades.declarada ?? "Ninguna"],
        ["Unidad según las puertas", d.unidades.estimada ? `${d.unidades.estimada} (${d.unidades.puertas_usadas} puertas)` : "Sin datos"],
        ["Tamaño del dibujo", d.ancho != null && d.alto != null ? medida(d.ancho, d.alto) : "Sin datos"],
        ["Entidades", d.entidades.toLocaleString("es-CR")],
        ["Textos sueltos", d.textos ? d.textos.text + d.textos.mtext : 0],
        ["Posibles bloques explotados", d.explotados ? d.explotados.grupos : "No analizado"],
        ["Versión", d.version_dxf],
      ]
    : [];
  return (
    <>
      <p className={`resumen ${d.calidad}`}>{d.estado === "necesita_dxf" ? "Falta el DXF: este archivo todavía no se puede leer." : CALIDAD[d.calidad]}</p>
      {d.hallazgos.length > 0 && (
        <ul className="hallazgos">
          {d.hallazgos.map((h) => (
            <li key={h.codigo} className={h.gravedad}>
              <span className="etiqueta">{GRAVEDAD[h.gravedad]}</span>
              <div>
                <strong>{h.mensaje}</strong>
                <p>{h.accion}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
      {datos.length > 0 && (
        <dl>
          {datos.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      )}
      <Tabla
        titulo="Capas"
        columnas={["Capa", "Entidades", "Contenido", "Visible"]}
        filas={d.capas
          .filter((c) => c.entidades > 0)
          .map((c) => [
            c.nombre,
            c.entidades,
            Object.entries(c.tipos)
              .sort((a, b) => b[1] - a[1])
              .slice(0, 4)
              .map(([t, n]) => `${t} ${n}`)
              .join(", "),
            c.visible ? "Sí" : "No",
          ])}
      />
      <Tabla
        titulo="Bloques usados"
        columnas={["Bloque", "Veces", "Atributos"]}
        filas={d.bloques.filter((b) => b.inserciones > 0).map((b) => [b.nombre, b.inserciones, b.atributos.join(", ") || "—"])}
      />
      <Tabla titulo="Referencias externas" columnas={["Nombre", "Archivo"]} filas={d.xrefs.map((x) => [x.nombre, x.archivo])} />
      <Tabla titulo="Dibujos separados en el modelo" columnas={["#", "Entidades", "Tamaño"]} filas={d.plantas.map((p, i) => [i + 1, p.entidades, medida(p.ancho, p.alto)])} />
      <Tabla titulo="Láminas" columnas={["Lámina", "Entidades", "Ventanas"]} filas={d.laminas.map((l) => [l.nombre, l.entidades, l.ventanas])} />
      <p className="nota">
        Huella del original: <code>{d.sha256}</code>
      </p>
    </>
  );
}
