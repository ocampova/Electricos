CREATE TABLE usuarios (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario text NOT NULL CHECK (usuario = lower(usuario) AND usuario <> ''),
    nombre text NOT NULL,
    clave_hash text NOT NULL,
    activo boolean NOT NULL DEFAULT true,
    creado timestamptz NOT NULL DEFAULT now(),
    UNIQUE (usuario)
);

CREATE TABLE sesiones (
    token_hash bytea PRIMARY KEY,
    usuario_id uuid NOT NULL REFERENCES usuarios ON DELETE CASCADE,
    vence timestamptz NOT NULL
);

CREATE TABLE intentos_fallidos (
    usuario text NOT NULL,
    cuando timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON intentos_fallidos (usuario, cuando);

CREATE TABLE proyectos (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre text NOT NULL CHECK (nombre <> ''),
    -- Los reservados se guardan, pero nada los analiza antes de la fase 7.
    uso text NOT NULL CHECK (uso IN ('operacion', 'patrones', 'reservado')),
    creado_por uuid NOT NULL REFERENCES usuarios,
    creado timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE archivos (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    proyecto_id uuid NOT NULL REFERENCES proyectos,
    rol text NOT NULL CHECK (rol IN ('arquitectonico', 'electrico_historico')),
    nombre_original text NOT NULL,
    formato text NOT NULL CHECK (formato IN ('dwg', 'dxf')),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    bytes bigint NOT NULL,
    subido_por uuid NOT NULL REFERENCES usuarios,
    subido timestamptz NOT NULL DEFAULT now(),
    UNIQUE (proyecto_id, rol, sha256)
);

CREATE TABLE trabajos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo text NOT NULL CHECK (tipo IN ('diagnosticar')),
    archivo_id uuid NOT NULL REFERENCES archivos,
    estado text NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'en_curso', 'listo', 'fallido')),
    intentos int NOT NULL DEFAULT 0,
    error text,
    tomado timestamptz,
    terminado timestamptz,
    creado timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON trabajos (estado, id);
-- Un solo trabajo activo por archivo.
CREATE UNIQUE INDEX ON trabajos (archivo_id, tipo) WHERE estado IN ('pendiente', 'en_curso');

CREATE TABLE diagnosticos (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    archivo_id uuid NOT NULL REFERENCES archivos,
    resultado jsonb NOT NULL,
    creado timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON diagnosticos (archivo_id, id DESC);

CREATE TABLE auditoria (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cuando timestamptz NOT NULL DEFAULT now(),
    usuario_id uuid REFERENCES usuarios,
    accion text NOT NULL,
    objeto text,
    detalle jsonb NOT NULL DEFAULT '{}'
);

CREATE FUNCTION solo_agregar() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'la tabla % solo admite agregar filas', TG_TABLE_NAME;
END $$;
CREATE TRIGGER auditoria_inmutable BEFORE UPDATE OR DELETE OR TRUNCATE ON auditoria
    FOR EACH STATEMENT EXECUTE FUNCTION solo_agregar();
