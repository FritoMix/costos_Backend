-- V36: enlaza las categorías de producto con las materias primas que las producen.
-- Una categoría puede tener varias materias primas asignadas; una sin materias
-- primas asignadas no restringe (compatibilidad con datos previos).
-- El administrador define la materia prima predeterminada por categoría desde
-- Catálogos > Materia Prima y la puede editar en cualquier momento.

CREATE TABLE materias_primas (
    id    SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL UNIQUE,
    activo BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE categoria_materia_prima (
    categoria_id       INTEGER NOT NULL REFERENCES categorias_producto (id) ON DELETE CASCADE,
    materia_prima_id   INTEGER NOT NULL REFERENCES materias_primas (id) ON DELETE CASCADE,
    PRIMARY KEY (categoria_id, materia_prima_id)
);

CREATE INDEX idx_categoria_materia_prima_categoria
    ON categoria_materia_prima (categoria_id);

CREATE INDEX idx_categoria_materia_prima_materia
    ON categoria_materia_prima (materia_prima_id);
