-- V34: aceite de palma en el catalogo de aceites, con densidad 0,920 kg/L.
-- Pedido por Andres (analista de costos). Si ya existe un aceite "Palma"
-- (sin importar mayusculas), se le pone esa densidad; si no, se crea.
-- No se asigna a ningun horno: eso se hace en Catalogos > Hornos.
-- La densidad del catalogo solo se usa en los hornos que no tienen
-- muestras de densidad (las muestras siguen mandando).

UPDATE tipos_aceite
SET densidad_kg_por_litro = 0.9200,
    activo = TRUE
WHERE lower(trim(nombre)) = 'palma';

INSERT INTO tipos_aceite (nombre, densidad_kg_por_litro, activo)
SELECT 'PALMA', 0.9200, TRUE
WHERE NOT EXISTS (SELECT 1 FROM tipos_aceite WHERE lower(trim(nombre)) = 'palma');
