import { Upload } from "lucide-react";
import { type DragEvent, type ReactNode, useState } from "react";
import { ErrorApi } from "./api";
import { mensaje } from "./comun";

interface Envio {
  nombre: string;
  avance: number;
  error?: string;
}

/** Zona para arrastrar o elegir varios planos. Los sube uno por uno; si uno falla, sigue con los demás. */
export function Subida({ titulo, ayuda, principal, children, subir, listo, fallo }: {
  titulo: string;
  ayuda: string;
  principal: boolean;
  children?: ReactNode;
  subir: (archivo: File, avance: (p: number) => void) => Promise<unknown>;
  listo: () => Promise<unknown>;
  fallo: (e: unknown) => void;
}) {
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
        await subir(a, (avance) => cambiar(i, { avance }));
        cambiar(i, { avance: 2 });
        await listo();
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
        <h2>{titulo}</h2>
        <p>{ayuda} <a href="#/ayuda">¿Qué archivos sirven?</a></p>
      </div>
      {children}
      <label className={`boton ${principal ? "principal" : ""} ${ocupado ? "apagado" : ""}`}>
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
