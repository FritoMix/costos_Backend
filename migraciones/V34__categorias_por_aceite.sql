-- V34: enlaza los tipos de aceite con las categorías de producto que pueden usarlo.
-- Una categoría sin aceites asignados no restringe la selección (compatibilidad).

CREATE TABLE aceite_categoria (
    aceite_id    INTEGER NOT NULL REFERENCES tipos_aceite (id) ON DELETE CASCADE,
    categoria_id INTEGER NOT NULL REFERENCES categorias_producto (id) ON DELETE CASCADE,
    PRIMARY KEY (aceite_id, categoria_id)
);
