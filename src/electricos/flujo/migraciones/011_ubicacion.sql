-- Dónde está la casa. Va aparte de las revisiones, que no llevan direcciones: el asistente no puede leerla.
CREATE TABLE ubicaciones (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    proyecto_id uuid NOT NULL REFERENCES proyectos,
    contenido text NOT NULL,
    creada_por uuid NOT NULL REFERENCES usuarios,
    creada timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON ubicaciones (proyecto_id, id DESC);
CREATE TRIGGER ubicaciones_inmutables BEFORE UPDATE OR DELETE OR TRUNCATE ON ubicaciones
    FOR EACH STATEMENT EXECUTE FUNCTION solo_agregar();
-- El worker la dibuja en el plano.
GRANT SELECT ON ubicaciones TO electricos_worker;
