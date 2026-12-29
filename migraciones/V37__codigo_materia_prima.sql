-- V37: agrega el campo codigo a materias_primas.
-- Cada categoria puede tener varias materias primas asociadas (relacion N:N
-- ya existente en V36); este campo permite identificar cada una con un codigo
-- propio (ej: "PLT-01" para pellet, "MAZ-02" para maiz).

ALTER TABLE materias_primas
    ADD COLUMN codigo VARCHAR(30);

CREATE UNIQUE INDEX ux_materias_primas_codigo
    ON materias_primas (codigo)
    WHERE codigo IS NOT NULL;
