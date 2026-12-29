-- Quien no tiene cuenta puede pedirla. La persona propietaria decide y elige el equipo.
CREATE TABLE solicitudes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre text NOT NULL CHECK (nombre <> ''),
    correo text NOT NULL CHECK (correo = lower(correo) AND correo <> ''),
    creada timestamptz NOT NULL DEFAULT now(),
    decidida timestamptz
);
CREATE UNIQUE INDEX ON solicitudes (correo) WHERE decidida IS NULL;

-- La invitación enviada por correo deja confirmada esa dirección.
ALTER TABLE invitaciones ADD COLUMN correo text;
