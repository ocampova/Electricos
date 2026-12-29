-- Cada proyecto es de un equipo y solo lo ven sus miembros.
CREATE TABLE equipos (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre text NOT NULL CHECK (nombre <> ''),
    creado timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ON equipos (lower(nombre));

CREATE TABLE miembros (
    usuario_id uuid NOT NULL REFERENCES usuarios,
    equipo_id uuid NOT NULL REFERENCES equipos,
    rol text NOT NULL CHECK (rol IN ('admin', 'miembro')),
    desde timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (usuario_id, equipo_id)
);
CREATE INDEX ON miembros (equipo_id);

CREATE TABLE invitaciones (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    equipo_id uuid NOT NULL REFERENCES equipos,
    rol text NOT NULL CHECK (rol IN ('admin', 'miembro')),
    token_hash bytea NOT NULL UNIQUE,
    creada_por uuid NOT NULL REFERENCES usuarios,
    creada timestamptz NOT NULL DEFAULT now(),
    vence timestamptz NOT NULL,
    usada_por uuid REFERENCES usuarios
);
CREATE INDEX ON invitaciones (equipo_id);

-- El propietario puede crear equipos. No por eso ve los proyectos de los demás.
ALTER TABLE usuarios ADD COLUMN propietario boolean NOT NULL DEFAULT false;
UPDATE usuarios SET propietario = true WHERE id = (SELECT id FROM usuarios ORDER BY creado, id LIMIT 1);

-- Lo que ya existía queda en un equipo con todas las cuentas de entonces.
INSERT INTO equipos (nombre) SELECT 'Equipo inicial' WHERE EXISTS (SELECT FROM usuarios);
INSERT INTO miembros (usuario_id, equipo_id, rol) SELECT u.id, e.id, 'admin' FROM usuarios u CROSS JOIN equipos e;
ALTER TABLE proyectos ADD COLUMN equipo_id uuid REFERENCES equipos;
UPDATE proyectos SET equipo_id = (SELECT id FROM equipos);
ALTER TABLE proyectos ALTER COLUMN equipo_id SET NOT NULL;
CREATE INDEX ON proyectos (equipo_id, creado DESC);
