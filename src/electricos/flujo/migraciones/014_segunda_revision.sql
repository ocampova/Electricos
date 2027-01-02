-- La segunda revisión de los cuartos de una planta, hecha por el asistente. Son sugerencias: nada cambia hasta que una persona las acepta.
CREATE TABLE segundas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    proyecto_id uuid NOT NULL REFERENCES proyectos,
    revision_id bigint NOT NULL REFERENCES revisiones,
    nivel_id text NOT NULL,
    estado text NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'en_curso', 'listo', 'fallido', 'anulado')),
    sugerencias jsonb NOT NULL DEFAULT '[]',
    descartadas int[] NOT NULL DEFAULT '{}',
    creado_por uuid REFERENCES usuarios, -- vacío si empezó sola al leer el plano
    creado timestamptz NOT NULL DEFAULT now(),
    tomado timestamptz,
    terminado timestamptz
);
CREATE INDEX ON segundas (proyecto_id, nivel_id, creado DESC);
CREATE INDEX ON segundas (creado) WHERE estado IN ('pendiente', 'en_curso');
CREATE UNIQUE INDEX ON segundas (proyecto_id, nivel_id) WHERE estado IN ('pendiente', 'en_curso');

GRANT SELECT, INSERT, UPDATE ON segundas TO electricos_worker;
GRANT SELECT (equipo_id) ON proyectos TO electricos_worker; -- para el límite diario
