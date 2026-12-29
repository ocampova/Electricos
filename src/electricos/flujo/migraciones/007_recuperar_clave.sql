-- Solo se guarda un correo ya confirmado. Sirve para recuperar la clave.
ALTER TABLE usuarios ADD COLUMN correo text CHECK (correo = lower(correo) AND correo <> '');

-- Enlaces de un solo uso. Con correo, confirman esa dirección; sin él, permiten elegir una clave nueva.
CREATE TABLE recuperaciones (
    token_hash bytea PRIMARY KEY,
    usuario_id uuid NOT NULL REFERENCES usuarios ON DELETE CASCADE,
    correo text,
    creada timestamptz NOT NULL DEFAULT now(),
    vence timestamptz NOT NULL,
    usada timestamptz
);
CREATE INDEX ON recuperaciones (usuario_id, creada);
