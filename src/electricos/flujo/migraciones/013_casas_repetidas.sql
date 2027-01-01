-- De una casa dibujada varias veces se usa una sola copia, salvo que una persona pida todas.
ALTER TABLE trabajos ADD COLUMN todas boolean NOT NULL DEFAULT false;
