CREATE TABLE IF NOT EXISTS products (
  id          text PRIMARY KEY,
  name        text NOT NULL,
  category    text NOT NULL,
  price_cents integer NOT NULL CHECK (price_cents >= 0),
  image       text NOT NULL,
  colors      jsonb NOT NULL,
  stock       integer NOT NULL CHECK (stock >= 0),
  top         boolean NOT NULL DEFAULT false,
  sort_order  integer NOT NULL
);

ALTER TABLE products ADD COLUMN IF NOT EXISTS description text NOT NULL DEFAULT '';
ALTER TABLE products ADD COLUMN IF NOT EXISTS discount_cents integer NOT NULL DEFAULT 0 CHECK (discount_cents >= 0);

-- Photos uploaded in the admin panel. slot is 'principal' or a product color.
CREATE TABLE IF NOT EXISTS product_images (
  product_id text NOT NULL REFERENCES products (id) ON DELETE CASCADE,
  slot       text NOT NULL,
  data       bytea NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (product_id, slot)
);

-- Each slot (a color or 'principal') can hold several photos.
ALTER TABLE product_images ADD COLUMN IF NOT EXISTS id bigserial;
ALTER TABLE product_images DROP CONSTRAINT IF EXISTS product_images_pkey;
ALTER TABLE product_images ADD PRIMARY KEY (id);
CREATE INDEX IF NOT EXISTS product_images_slot_idx ON product_images (product_id, slot, id);

CREATE TABLE IF NOT EXISTS orders (
  id            bigserial PRIMARY KEY,
  created_at    timestamptz NOT NULL DEFAULT now(),
  status        text NOT NULL DEFAULT 'pendiente'
                CHECK (status IN ('pendiente', 'pagado', 'entregado', 'cancelado')),
  customer_name text NOT NULL,
  phone         text NOT NULL,
  address       text NOT NULL,
  city          text NOT NULL,
  notes         text NOT NULL DEFAULT '',
  total_cents   integer NOT NULL CHECK (total_cents >= 0),
  ip_hash       text NOT NULL
);

CREATE INDEX IF NOT EXISTS orders_created_at_idx ON orders (created_at DESC);
CREATE INDEX IF NOT EXISTS orders_ip_hash_idx ON orders (ip_hash, created_at);

CREATE TABLE IF NOT EXISTS order_items (
  id               bigserial PRIMARY KEY,
  order_id         bigint NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
  product_id       text NOT NULL REFERENCES products (id),
  product_name     text NOT NULL,
  color            text NOT NULL,
  unit_price_cents integer NOT NULL CHECK (unit_price_cents >= 0),
  quantity         integer NOT NULL CHECK (quantity > 0)
);

CREATE INDEX IF NOT EXISTS order_items_order_id_idx ON order_items (order_id);

-- Options of a product, such as 10 kg or 20 kg, each with its own price and stock.
-- A product with options sells only through them, ignoring its own price and stock.
CREATE TABLE IF NOT EXISTS product_variants (
  id             bigserial PRIMARY KEY,
  product_id     text NOT NULL REFERENCES products (id) ON DELETE CASCADE,
  label          text NOT NULL,
  price_cents    integer NOT NULL CHECK (price_cents > 0),
  discount_cents integer NOT NULL DEFAULT 0 CHECK (discount_cents >= 0),
  stock          integer NOT NULL CHECK (stock >= 0)
);

CREATE INDEX IF NOT EXISTS product_variants_product_idx ON product_variants (product_id, id);

ALTER TABLE order_items ADD COLUMN IF NOT EXISTS variant_id bigint REFERENCES product_variants (id) ON DELETE SET NULL;
ALTER TABLE order_items ADD COLUMN IF NOT EXISTS variant_label text NOT NULL DEFAULT '';

-- Initial catalog. ON CONFLICT keeps current stock and prices when re-run.
INSERT INTO products (id, name, category, price_cents, image, colors, stock, top, sort_order) VALUES
  ('PACKCH', 'Pack chaleco 10 kg + tobilleras 1 kg', 'Packs', 6900, 'pack-chaleco-tobilleras.jpg', '["negro"]', 8, false, 0),
  ('KETPVC', 'Kettlebell PVC 4 kg', 'Pesas', 5900, 'kettlebell-pvc.jpg', '["rosado","negro","rojo"]', 4, true, 1),
  ('MANVIN', 'Mancuerna vinilo 1 kg', 'Pesas', 6900, 'mancuerna-vinilo.jpg', '["rosado","morado","rojo"]', 4, true, 2),
  ('MATGOM', 'Mat goma EVA 8 mm', 'Yoga', 6900, 'mat-goma-eva.jpg', '["rosado","fucsia","plomo","verde","marino"]', 6, false, 3),
  ('TOBPLA', 'Tobillera con peso 2 kg', 'Accesorios', 6900, 'tobillera-peso.jpg', '["rosado","negro","azul"]', 8, false, 4),
  ('BANLAT', 'Bandas de látex arcoíris x5', 'Resistencia', 6900, 'bandas-latex.jpg', '["rojo","amarillo","verde","azul"]', 22, true, 5),
  ('SOGPVC', 'Soga para saltar PVC 2.75 m', 'Cardio', 5900, 'soga-pvc.jpg', '["celeste","naranja"]', 10, false, 6),
  ('CHASIN', 'Chaleco con peso 10 kg', 'Accesorios', 16900, 'chaleco-peso.jpg', '["rosado","negro","verde","plomo"]', 8, false, 7),
  ('ROLPVC', 'Roller PVC para masaje', 'Recuperación', 6900, 'roller-pvc.jpg', '["rosado","morado","negro","azul"]', 2, false, 8),
  ('PESHIE', 'Pesa rusa hierro 12 kg', 'Pesas', 12000, 'pesa-rusa-hierro.jpg', '["negro"]', 1, false, 9),
  ('MANCAU', 'Mancuerna hexagonal caucho 2 kg', 'Pesas', 11900, 'mancuerna-hexagonal.jpg', '["negro"]', 1, false, 10),
  ('STEPVC', 'Step PVC 2 niveles', 'Cardio', 12900, 'step-pvc.jpg', '["plomo","azul","rojo"]', 3, false, 11),
  ('TRXSIN', 'TRX entrenamiento en suspensión', 'Funcional', 15900, 'trx.jpg', '["amarillo"]', 4, false, 12),
  ('GUAPLA', 'Guantes de box 14 oz', 'Box', 19900, 'guantes-box.jpg', '["rojo","negro"]', 4, false, 13)
ON CONFLICT (id) DO NOTHING;

-- One-time data changes, so editing or clearing the result later is respected.
CREATE TABLE IF NOT EXISTS data_migrations (
  name       text PRIMARY KEY,
  applied_at timestamptz NOT NULL DEFAULT now()
);

UPDATE products SET description = CASE id
  WHEN 'PACKCH' THEN 'Pack con chaleco lastrado de 10 kg y tobilleras de 1 kg, ajustables, para sumar resistencia a tus entrenamientos.'
  WHEN 'KETPVC' THEN 'Pesa rusa de PVC de 4 kg para ejercicios de fuerza y resistencia en casa.'
  WHEN 'MANVIN' THEN 'Mancuerna de vinilo de 1 kg para tonificar brazos y hombros.'
  WHEN 'MATGOM' THEN 'Mat de goma EVA de 8 mm para yoga, estiramientos y ejercicios en el piso.'
  WHEN 'TOBPLA' THEN 'Tobillera con peso para añadir resistencia a tus ejercicios de piernas y caminatas.'
  WHEN 'BANLAT' THEN 'Set de 5 bandas de látex de colores para ejercicios de fuerza y tonificación.'
  WHEN 'SOGPVC' THEN 'Soga para saltar de PVC de 2.75 m para cardio y coordinación.'
  WHEN 'CHASIN' THEN 'Chaleco con peso para aumentar la intensidad de tus entrenamientos.'
  WHEN 'ROLPVC' THEN 'Roller de PVC para masaje y recuperación muscular después de entrenar.'
  WHEN 'PESHIE' THEN 'Pesa rusa de hierro de 12 kg para entrenamientos de fuerza y ejercicios funcionales.'
  WHEN 'MANCAU' THEN 'Mancuerna hexagonal de caucho de 2 kg. Su forma evita que ruede en el piso.'
  WHEN 'STEPVC' THEN 'Step de PVC con 2 niveles de altura para ejercicios de cardio y tonificación.'
  WHEN 'TRXSIN' THEN 'Sistema de entrenamiento en suspensión para ejercitar todo el cuerpo con tu propio peso.'
  WHEN 'GUAPLA' THEN 'Guantes de box de 14 oz para entrenar golpes en saco y mitts.'
END
WHERE description = ''
  AND id IN ('PACKCH', 'KETPVC', 'MANVIN', 'MATGOM', 'TOBPLA', 'BANLAT', 'SOGPVC', 'CHASIN', 'ROLPVC', 'PESHIE', 'MANCAU', 'STEPVC', 'TRXSIN', 'GUAPLA')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'default_descriptions');

INSERT INTO data_migrations (name) VALUES ('default_descriptions') ON CONFLICT (name) DO NOTHING;

-- One-time load of kettlebell options from the kardex, only if a product has none yet.
INSERT INTO product_variants (product_id, label, price_cents, discount_cents, stock)
SELECT 'KETPVC', o.label, o.price, 0, o.stock
FROM (VALUES (1, '2 kg', 5900, 3), (2, '4 kg', 5900, 4), (3, '5 kg', 6900, 6), (4, '6 kg', 7900, 2),
             (5, '8 kg', 10900, 2), (6, '10 kg', 12900, 2), (7, '12 kg', 15600, 1)) AS o (position, label, price, stock)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'kettlebell_options')
  AND NOT EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = 'KETPVC')
ORDER BY o.position;

INSERT INTO product_variants (product_id, label, price_cents, discount_cents, stock)
SELECT 'PESHIE', o.label, o.price, 0, o.stock
FROM (VALUES (1, '8 kg', 8000, 0), (2, '10 kg', 10000, 3), (3, '12 kg', 12000, 1), (4, '14 kg', 14000, 2),
             (5, '16 kg', 16000, 3), (6, '20 kg', 20000, 2)) AS o (position, label, price, stock)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'kettlebell_options')
  AND NOT EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = 'PESHIE')
ORDER BY o.position;

UPDATE products SET name = 'Kettlebell PVC',
  description = 'Pesa rusa de PVC para ejercicios de fuerza y resistencia en casa.'
WHERE id = 'KETPVC' AND name = 'Kettlebell PVC 4 kg'
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'kettlebell_options');

UPDATE products SET name = 'Pesa rusa de hierro',
  description = 'Pesa rusa de hierro para entrenamientos de fuerza y ejercicios funcionales.'
WHERE id = 'PESHIE' AND name = 'Pesa rusa hierro 12 kg'
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'kettlebell_options');

INSERT INTO data_migrations (name) VALUES ('kettlebell_options') ON CONFLICT (name) DO NOTHING;

-- One-time load of the larger vest packs, placed right after the first pack.
UPDATE products SET sort_order = sort_order + 2
WHERE sort_order > 0
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_packs');

INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT o.id, o.name, o.description, 'Packs', o.price, o.image, '["negro"]'::jsonb, 2, false, o.position
FROM (VALUES
  ('PACK15', 'Pack chaleco 15 kg + tobilleras 2 kg', 'Pack con chaleco lastrado de 15 kg y tobilleras de 2 kg, ajustables, para sumar resistencia a tus entrenamientos.', 8900, 'pack-chaleco-15-tobilleras-2.jpg', 1),
  ('PACK20', 'Pack chaleco 20 kg + tobilleras 2 kg', 'Pack con chaleco lastrado de 20 kg y tobilleras de 2 kg, ajustables, para sumar resistencia a tus entrenamientos.', 10900, 'pack-chaleco-20-tobilleras-2.jpg', 2)
) AS o (id, name, description, price, image, position)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_packs')
ON CONFLICT (id) DO NOTHING;

INSERT INTO data_migrations (name) VALUES ('vest_packs') ON CONFLICT (name) DO NOTHING;

-- One-time richer descriptions from the store's Instagram posts.
-- Only replaces a description that still has its default text.
UPDATE products p SET description = n.description
FROM (VALUES
  ('MATGOM', 'Mat de goma EVA de 8 mm para yoga, estiramientos y ejercicios en el piso.',
   'Mat de goma EVA de 8 mm, 100 % no tóxico e hipoalergénico. Mide 180 × 58 cm, no se desliza durante el entrenamiento y trae sujetadores para llevarlo a todos lados.'),
  ('BANLAT', 'Set de 5 bandas de látex de colores para ejercicios de fuerza y tonificación.',
   'Set de 5 bandas de 100 % látex natural con 5 intensidades: leve, moderada, regular, fuerte e intensiva. Miden 60 × 5 cm. Ideales para fuerza, pilates, glúteos y piernas.'),
  ('KETPVC', 'Pesa rusa de PVC para ejercicios de fuerza y resistencia en casa.',
   'Pesa rusa de hierro fundido reforzada con PVC para un mejor agarre. Trabaja todo el cuerpo en un solo ejercicio, en casa, en el parque o en el gym.'),
  ('CHASIN', 'Chaleco con peso para aumentar la intensidad de tus entrenamientos.',
   'Chaleco lastrado acolchado y ajustable, con rellenos de arena removibles para regular el peso. Ideal para correr, caminar y entrenar fuerza.'),
  ('TOBPLA', 'Tobillera con peso para añadir resistencia a tus ejercicios de piernas y caminatas.',
   'Tobillera con peso, ajustable y cómoda, para activar piernas y glúteos: elevaciones, kickbacks, puente de glúteos y más.'),
  ('MANVIN', 'Mancuerna de vinilo de 1 kg para tonificar brazos y hombros.',
   'Mancuerna de vinilo de 1 kg para entrenamientos de fuerza. Ayuda a tonificar brazos y hombros y a mejorar tu resistencia.'),
  ('PACKCH', 'Pack con chaleco lastrado de 10 kg y tobilleras de 1 kg, ajustables, para sumar resistencia a tus entrenamientos.',
   'Pack con chaleco lastrado de 10 kg y tobilleras de 1 kg, ajustables, para sumar resistencia a tus entrenamientos. Más resistencia, más intensidad y más opciones para entrenar.'),
  ('PACK15', 'Pack con chaleco lastrado de 15 kg y tobilleras de 2 kg, ajustables, para sumar resistencia a tus entrenamientos.',
   'Pack con chaleco lastrado de 15 kg y tobilleras de 2 kg, ajustables, para sumar resistencia a tus entrenamientos. Más resistencia, más intensidad y más opciones para entrenar.'),
  ('PACK20', 'Pack con chaleco lastrado de 20 kg y tobilleras de 2 kg, ajustables, para sumar resistencia a tus entrenamientos.',
   'Pack con chaleco lastrado de 20 kg y tobilleras de 2 kg, ajustables, para sumar resistencia a tus entrenamientos. Más resistencia, más intensidad y más opciones para entrenar.')
) AS n (id, old_description, description)
WHERE p.id = n.id AND p.description = n.old_description
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'instagram_descriptions');

INSERT INTO data_migrations (name) VALUES ('instagram_descriptions') ON CONFLICT (name) DO NOTHING;

-- One-time load of the vest and kettlebell pack shown in the second banner.
UPDATE products SET sort_order = sort_order + 1
WHERE sort_order >= 3
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_kettlebell_pack');

INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT 'PACKPE', 'Pack chaleco 10 kg + pesa rusa 4 kg',
  'Pack con chaleco lastrado de 10 kg y pesa rusa de PVC de 4 kg para entrenar fuerza y resistencia donde quieras. Más resistencia, más intensidad y más opciones para entrenar.',
  'Packs', 8900, 'pack-chaleco-pesa.jpg', '["negro"]'::jsonb, 2, false, 3
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_kettlebell_pack')
ON CONFLICT (id) DO NOTHING;

INSERT INTO data_migrations (name) VALUES ('vest_kettlebell_pack') ON CONFLICT (name) DO NOTHING;

-- One-time load of the pink vest and ankle weight pack shown in the third banner.
UPDATE products SET sort_order = sort_order + 1
WHERE sort_order >= 1
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pink_vest_pack');

INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT 'PACKRO', 'Pack rosado: chaleco 10 kg + tobilleras 1 kg',
  'Pack en color rosado con chaleco lastrado de 10 kg y tobilleras de 1 kg, ajustables, para sumar resistencia a tus entrenamientos. Más resistencia, más intensidad y más opciones para entrenar.',
  'Packs', 6900, 'pack-chaleco-tobilleras-rosado.jpg', '["rosado"]'::jsonb, 2, false, 1
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pink_vest_pack')
ON CONFLICT (id) DO NOTHING;

INSERT INTO data_migrations (name) VALUES ('pink_vest_pack') ON CONFLICT (name) DO NOTHING;

-- One-time load of the pink and lilac latex band set.
UPDATE products SET sort_order = sort_order + 1
WHERE sort_order > (SELECT sort_order FROM products WHERE id = 'BANLAT')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pink_bands');

INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT 'BANROS', 'Bandas de látex rosa y lila x5',
  'Set de 5 bandas de 100 % látex natural en tonos rosa y lila, con 5 intensidades: leve, moderada, regular, fuerte e intensiva. Miden 60 × 5 cm. Ideales para fuerza, pilates, glúteos y piernas.',
  'Resistencia', 6900, 'bandas-latex-rosado.jpg', '["rosado"]'::jsonb, 5, false,
  COALESCE((SELECT sort_order + 1 FROM products WHERE id = 'BANLAT'), 99)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pink_bands')
ON CONFLICT (id) DO NOTHING;

INSERT INTO data_migrations (name) VALUES ('pink_bands') ON CONFLICT (name) DO NOTHING;

-- One-time load of two ab wheels and a resistance tube set.
INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT n.id, n.name, n.description, n.category, n.price, n.image, n.colors::jsonb, 5, false,
  COALESCE((SELECT MAX(sort_order) FROM products), 0) + n.pos
FROM (VALUES
  ('RUEABD', 'Rueda abdominal retráctil + mat',
   'Rueda abdominal con resorte interno que te ayuda a regresar y suma resistencia en cada repetición. Rueda ancha de goma para más estabilidad, barra de hierro con empuñaduras antideslizantes y mat para apoyar las rodillas. Soporta hasta 110 kg.',
   'Funcional', 4500, 'rueda-abdominal-ancha.jpg', '["negro"]', 1),
  ('ABCARV', 'Rueda abdominal Ab Carver roja + rodillera',
   'Rueda extra ancha con banda de goma antideslizante que permite ir al centro y a los lados para trabajar abdomen y oblicuos. Mangos ergonómicos para activar brazos y core, y almohadilla de espuma para las rodillas.',
   'Funcional', 3900, 'ab-carver-pro.jpg', '["rojo"]', 2),
  ('TUBRES', 'Set de tubos de resistencia x11 piezas',
   'Set de 11 piezas: 5 tubos de látex con distinta resistencia (amarillo, rojo, verde, azul y negro), 2 manijas acolchadas, 2 tobilleras, anclaje de puerta y bolsa de transporte. Úsalos solos o combinados para entrenar todo el cuerpo en casa.',
   'Resistencia', 4900, 'tubos-resistencia-set.jpg', '["amarillo","rojo","verde","azul","negro"]', 3)
) AS n (id, name, description, category, price, image, colors, pos)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'ab_wheels_tubes')
ON CONFLICT (id) DO NOTHING;

INSERT INTO data_migrations (name) VALUES ('ab_wheels_tubes') ON CONFLICT (name) DO NOTHING;

-- One-time switch of the ab wheels and tube set to the owner's product photos.
UPDATE products SET
  name = 'Rueda abdominal ancha + mat',
  description = 'Rueda extra ancha de goma con banda roja antideslizante, mangos ergonómicos desmontables con agarre texturizado y mat de espuma para apoyar las rodillas. Gira estable para trabajar abdomen y oblicuos al centro y a los lados.',
  image = 'rueda-abdominal-ancha.jpg', colors = '["negro"]'::jsonb
WHERE id = 'RUEABD' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'owner_photos_wheels_tubes');

UPDATE products SET
  name = 'Rueda abdominal Carver Pro',
  description = 'Rueda abdominal de rodamiento ancho con resorte interno que te ayuda a regresar y suma resistencia en cada repetición. Mangos curvos antideslizantes que activan brazos, hombros y core. Color gris con guinda.',
  image = 'ab-carver-pro.jpg', colors = '["plomo"]'::jsonb
WHERE id = 'ABCARV' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'owner_photos_wheels_tubes');

UPDATE products SET
  description = 'Set de 11 piezas: 5 tubos de látex con 5 niveles de resistencia (azul 4.5 kg, amarillo 6.8 kg, negro 9.1 kg, verde 11.3 kg y rojo 13.6 kg), 2 manijas acolchadas, 2 tobilleras, anclaje de puerta y bolsa de transporte. Úsalos solos o combinados para entrenar todo el cuerpo en casa.',
  image = 'tubos-resistencia-set.jpg'
WHERE id = 'TUBRES' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'owner_photos_wheels_tubes');

INSERT INTO data_migrations (name) VALUES ('owner_photos_wheels_tubes') ON CONFLICT (name) DO NOTHING;

-- One-time price fix for the Carver Pro, above the basic wheel.
UPDATE products SET price_cents = 4900
WHERE id = 'ABCARV' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'carver_pro_price');

INSERT INTO data_migrations (name) VALUES ('carver_pro_price') ON CONFLICT (name) DO NOTHING;

-- One-time change: the EVA mat is offered in pink only.
UPDATE products SET colors = '["rosado"]'::jsonb
WHERE id = 'MATGOM' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'mat_pink_only');

INSERT INTO data_migrations (name) VALUES ('mat_pink_only') ON CONFLICT (name) DO NOTHING;

-- One-time competitive prices for the latex band sets and the TRX.
UPDATE products SET price_cents = 3500
WHERE id IN ('BANLAT', 'BANROS') AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'bands_trx_prices');

UPDATE products SET price_cents = 9900
WHERE id = 'TRXSIN' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'bands_trx_prices');

INSERT INTO data_migrations (name) VALUES ('bands_trx_prices') ON CONFLICT (name) DO NOTHING;

-- One-time change: band and tube sets are sold as one multicolor pack.
UPDATE products SET colors = '["multicolor"]'::jsonb
WHERE id IN ('TUBRES', 'BANLAT') AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'band_sets_multicolor');

INSERT INTO data_migrations (name) VALUES ('band_sets_multicolor') ON CONFLICT (name) DO NOTHING;

-- One-time market price review of single products, packs unchanged.
UPDATE products p SET price_cents = n.price, discount_cents = 0
FROM (VALUES
  ('MANVIN', 3500), ('MATGOM', 4900), ('TOBPLA', 3900), ('SOGPVC', 2900),
  ('CHASIN', 9900), ('MANCAU', 3900), ('STEPVC', 8900), ('GUAPLA', 9900),
  ('KETPVC', 2900), ('PESHIE', 7500)
) AS n (id, price)
WHERE p.id = n.id AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'market_prices_nov');

UPDATE product_variants v SET price_cents = n.price, discount_cents = 0
FROM (VALUES
  ('KETPVC', '2 kg', 2900), ('KETPVC', '4 kg', 3900), ('KETPVC', '5 kg', 4500), ('KETPVC', '6 kg', 5500),
  ('KETPVC', '8 kg', 7500), ('KETPVC', '10 kg', 8900), ('KETPVC', '12 kg', 10900),
  ('PESHIE', '8 kg', 7500), ('PESHIE', '10 kg', 8900), ('PESHIE', '12 kg', 10900), ('PESHIE', '14 kg', 12500),
  ('PESHIE', '16 kg', 14500), ('PESHIE', '20 kg', 17500)
) AS n (product_id, label, price)
WHERE v.product_id = n.product_id AND v.label = n.label
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'market_prices_nov');

INSERT INTO data_migrations (name) VALUES ('market_prices_nov') ON CONFLICT (name) DO NOTHING;

-- One-time split of the vest and the ankle weights by weight. Stock from the kardex (all colors together),
-- prices set against the Peruvian market (Nov 2026).
INSERT INTO product_variants (product_id, label, price_cents, discount_cents, stock)
SELECT o.product_id, o.label, o.price, 0, o.stock
FROM (VALUES
  (1, 'CHASIN', '10 kg', 9900, 8), (2, 'CHASIN', '15 kg', 11900, 3), (3, 'CHASIN', '20 kg', 13900, 1),
  (4, 'TOBPLA', '1 kg', 2900, 13), (5, 'TOBPLA', '2 kg', 3900, 8), (6, 'TOBPLA', '3 kg', 4900, 6),
  (7, 'TOBPLA', '4 kg', 5900, 6), (8, 'TOBPLA', '5 kg', 6900, 4)
) AS o (position, product_id, label, price, stock)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_ankle_weights')
  AND NOT EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = o.product_id)
ORDER BY o.position;

UPDATE products SET name = 'Chaleco con peso',
  description = 'Chaleco lastrado ajustable para sumar intensidad a tus entrenamientos. Disponible en 10, 15 y 20 kg.'
WHERE id = 'CHASIN' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_ankle_weights');

UPDATE products SET name = 'Tobilleras con peso (par)',
  description = 'Par de tobilleras con peso y cierre de velcro, para piernas y glúteos. Disponibles de 1 a 5 kg cada una.'
WHERE id = 'TOBPLA' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_ankle_weights');

INSERT INTO data_migrations (name) VALUES ('vest_ankle_weights') ON CONFLICT (name) DO NOTHING;

-- One-time: the vest shows black first (the store opens a product on its first color).
UPDATE products SET colors = '["negro","rosado","verde","plomo"]'::jsonb
WHERE id = 'CHASIN' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_black_first');

INSERT INTO data_migrations (name) VALUES ('vest_black_first') ON CONFLICT (name) DO NOTHING;

-- One-time: each vest pack becomes one product with every vest color and weight.
-- The single-color and single-weight packs it replaces are taken off sale (stock 0) but kept for old orders.
UPDATE products SET sort_order = sort_order + 1
WHERE sort_order > (SELECT sort_order FROM products WHERE id = 'PACKPE')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_packs_all_options');

INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT 'PACKBA', 'Pack chaleco + bandas de resistencia',
  'Pack con chaleco lastrado ajustable y set de 5 bandas de látex con 5 intensidades. Elige el peso del chaleco (10, 15 o 20 kg) y su color. Fuerza, glúteos y piernas en casa.',
  'Packs', 11900, 'pack-chaleco-bandas.jpg', '["negro","rosado","verde","plomo"]'::jsonb, 0, false,
  (SELECT sort_order + 1 FROM products WHERE id = 'PACKPE')
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_packs_all_options')
ON CONFLICT (id) DO NOTHING;

UPDATE products SET name = 'Pack chaleco + tobilleras', colors = '["negro","rosado","verde","plomo"]'::jsonb,
  description = 'Pack con chaleco lastrado ajustable y un par de tobilleras con peso. Elige el peso (10 kg con tobilleras de 1 kg, o 15 y 20 kg con tobilleras de 2 kg) y el color.'
WHERE id = 'PACKCH' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_packs_all_options');

UPDATE products SET name = 'Pack chaleco + pesa rusa 4 kg', colors = '["negro","rosado","verde","plomo"]'::jsonb,
  description = 'Pack con chaleco lastrado ajustable y pesa rusa de PVC de 4 kg para entrenar fuerza y resistencia donde quieras. Elige el peso del chaleco (10, 15 o 20 kg) y su color.'
WHERE id = 'PACKPE' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_packs_all_options');

UPDATE products SET stock = 0
WHERE id IN ('PACKRO', 'PACK15', 'PACK20') AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_packs_all_options');

INSERT INTO product_variants (product_id, label, price_cents, discount_cents, stock)
SELECT o.product_id, o.label, o.price, 0, o.stock
FROM (VALUES
  (1, 'PACKCH', '10 kg + tobilleras 1 kg', 6900, 8), (2, 'PACKCH', '15 kg + tobilleras 2 kg', 8900, 3), (3, 'PACKCH', '20 kg + tobilleras 2 kg', 10900, 1),
  (4, 'PACKPE', '10 kg', 8900, 8), (5, 'PACKPE', '15 kg', 10900, 3), (6, 'PACKPE', '20 kg', 12900, 1),
  (7, 'PACKBA', '10 kg', 11900, 8), (8, 'PACKBA', '15 kg', 13900, 3), (9, 'PACKBA', '20 kg', 15900, 1)
) AS o (position, product_id, label, price, stock)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_packs_all_options')
  AND NOT EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = o.product_id)
ORDER BY o.position;

INSERT INTO data_migrations (name) VALUES ('vest_packs_all_options') ON CONFLICT (name) DO NOTHING;

-- One-time: the ankle weight and kettlebell packs were priced below cost. New prices still save
-- the shopper about 15 % against buying the items apart.
UPDATE product_variants v SET price_cents = n.price, discount_cents = 0
FROM (VALUES
  ('PACKCH', '10 kg + tobilleras 1 kg', 10900), ('PACKCH', '15 kg + tobilleras 2 kg', 12900), ('PACKCH', '20 kg + tobilleras 2 kg', 14900),
  ('PACKPE', '10 kg', 11900), ('PACKPE', '15 kg', 13900), ('PACKPE', '20 kg', 15900)
) AS n (product_id, label, price)
WHERE v.product_id = n.product_id AND v.label = n.label
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_pack_prices_up');

UPDATE products SET price_cents = 10900, discount_cents = 0
WHERE id = 'PACKCH' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_pack_prices_up');

UPDATE products SET price_cents = 11900, discount_cents = 0
WHERE id = 'PACKPE' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_pack_prices_up');

INSERT INTO data_migrations (name) VALUES ('vest_pack_prices_up') ON CONFLICT (name) DO NOTHING;

-- One-time: the owner put the 10 kg vest + 1 kg ankle weights pack back at S/ 69 (15 and 20 kg keep their prices).
UPDATE product_variants SET price_cents = 6900, discount_cents = 0
WHERE product_id = 'PACKCH' AND label = '10 kg + tobilleras 1 kg'
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_pack_10kg_back_to_69');

UPDATE products SET price_cents = 6900, discount_cents = 0
WHERE id = 'PACKCH' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_pack_10kg_back_to_69');

INSERT INTO data_migrations (name) VALUES ('vest_pack_10kg_back_to_69') ON CONFLICT (name) DO NOTHING;

-- One-time: new legs and glutes pack (ankle weights + 5 bands + EVA mat), right after the vest packs.
UPDATE products SET sort_order = sort_order + 1
WHERE sort_order > (SELECT sort_order FROM products WHERE id = 'PACKBA')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_piernas_gluteos');

INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT 'PACKGL', 'Pack piernas y glúteos',
  'Pack con un par de tobilleras con peso, set de 5 bandas de látex (rosa y lila, 5 intensidades) y mat de goma EVA de 8 mm. Elige tobilleras de 1 kg o 2 kg. Todo para entrenar piernas y glúteos en casa.',
  'Packs', 7900, 'pack-piernas-gluteos.jpg', '["rosado"]'::jsonb, 0, false,
  (SELECT sort_order + 1 FROM products WHERE id = 'PACKBA')
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_piernas_gluteos')
ON CONFLICT (id) DO NOTHING;

INSERT INTO product_variants (product_id, label, price_cents, discount_cents, stock)
SELECT 'PACKGL', o.label, o.price, 0, o.stock
FROM (VALUES (1, 'Tobilleras 1 kg', 7900, 5), (2, 'Tobilleras 2 kg', 8900, 5)) AS o (position, label, price, stock)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_piernas_gluteos')
  AND NOT EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = 'PACKGL')
ORDER BY o.position;

INSERT INTO data_migrations (name) VALUES ('pack_piernas_gluteos') ON CONFLICT (name) DO NOTHING;

-- One-time: the owner found S/ 79 too cheap with the mat included. 1 kg pack S/ 99, 2 kg pack S/ 109.
UPDATE product_variants v SET price_cents = n.price, discount_cents = 0
FROM (VALUES ('Tobilleras 1 kg', 9900), ('Tobilleras 2 kg', 10900)) AS n (label, price)
WHERE v.product_id = 'PACKGL' AND v.label = n.label
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_gluteos_99');

UPDATE products SET price_cents = 9900, discount_cents = 0
WHERE id = 'PACKGL' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_gluteos_99');

INSERT INTO data_migrations (name) VALUES ('pack_gluteos_99') ON CONFLICT (name) DO NOTHING;

-- One-time: new bands + jump rope pack (3 or 5 latex bands + PVC jump rope), right after the glutes pack.
UPDATE products SET sort_order = sort_order + 1
WHERE sort_order > (SELECT sort_order FROM products WHERE id = 'PACKGL')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_ligas_soga');

INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT 'PACKLS', 'Pack ligas + soga',
  'Pack con ligas de resistencia de látex (elige 3 o 5, de distintas intensidades, con bolsa) y una soga para saltar de PVC de 2.75 m con mangos antideslizantes. Para tonificar piernas, glúteos y brazos y sumar cardio, en casa o donde vayas.',
  'Packs', 4500, 'pack-ligas-soga.jpg', '["multicolor"]'::jsonb, 0, false,
  (SELECT sort_order + 1 FROM products WHERE id = 'PACKGL')
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_ligas_soga')
ON CONFLICT (id) DO NOTHING;

INSERT INTO product_variants (product_id, label, price_cents, discount_cents, stock)
SELECT 'PACKLS', o.label, o.price, 0, o.stock
FROM (VALUES (1, '3 ligas + soga', 4500, 5), (2, '5 ligas + soga', 5500, 5)) AS o (position, label, price, stock)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_ligas_soga')
  AND NOT EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = 'PACKLS')
ORDER BY o.position;

INSERT INTO data_migrations (name) VALUES ('pack_ligas_soga') ON CONFLICT (name) DO NOTHING;

-- One-time: take the bands + rope pack down again (the owner meant other "ligas", not the mini bands).
-- If someone already ordered it, keep the row but leave it out of stock instead.
UPDATE product_variants SET stock = 0
WHERE product_id = 'PACKLS' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_ligas_soga_off');

DELETE FROM products p
WHERE p.id = 'PACKLS'
  AND NOT EXISTS (SELECT 1 FROM order_items oi WHERE oi.product_id = 'PACKLS')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_ligas_soga_off');

UPDATE products SET sort_order = sort_order - 1
WHERE sort_order > (SELECT sort_order FROM products WHERE id = 'PACKGL') + 1
  AND NOT EXISTS (SELECT 1 FROM products WHERE id = 'PACKLS')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_ligas_soga_off');

INSERT INTO data_migrations (name) VALUES ('pack_ligas_soga_off') ON CONFLICT (name) DO NOTHING;

-- One-time: new file name for the edited glutes pack photo (pink bag), so browsers drop the cached old one.
UPDATE products SET image = 'pack-piernas-gluteos-2026.jpg'
WHERE id = 'PACKGL' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_gluteos_photo_2026');

INSERT INTO data_migrations (name) VALUES ('pack_gluteos_photo_2026') ON CONFLICT (name) DO NOTHING;

-- One-time: new resistance tubes + jump rope pack (3 or 5 tubes with handles, ankle straps and door anchor, plus a PVC rope).
UPDATE products SET sort_order = sort_order + 1
WHERE sort_order > (SELECT sort_order FROM products WHERE id = 'PACKGL')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_tubos_soga');

INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT 'PACKTS', 'Pack ligas de resistencia + soga',
  'Pack con ligas de resistencia tipo tubo (elige 3 o 5, de distintas intensidades) con 2 agarraderas acolchadas, 2 tobilleras, ancla para puerta y bolsa, más una soga para saltar de PVC de 2.75 m. Para entrenar todo el cuerpo y sumar cardio en casa.',
  'Packs', 5500, 'pack-tubos-soga.jpg', '["multicolor"]'::jsonb, 0, false,
  (SELECT sort_order + 1 FROM products WHERE id = 'PACKGL')
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_tubos_soga')
ON CONFLICT (id) DO NOTHING;

INSERT INTO product_variants (product_id, label, price_cents, discount_cents, stock)
SELECT 'PACKTS', o.label, o.price, 0, o.stock
FROM (VALUES (1, '3 ligas + soga', 5500, 5), (2, '5 ligas + soga', 6500, 5)) AS o (position, label, price, stock)
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_tubos_soga')
  AND NOT EXISTS (SELECT 1 FROM product_variants v WHERE v.product_id = 'PACKTS')
ORDER BY o.position;

INSERT INTO data_migrations (name) VALUES ('pack_tubos_soga') ON CONFLICT (name) DO NOTHING;

-- One-time: the owner wants two separate packs named "Pack de 5 ligas de resistencia" and
-- "Pack de 3 ligas de resistencia" (both include the jump rope), instead of one pack with two options.
DELETE FROM product_variants
WHERE product_id = 'PACKTS' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'packs_ligas_3_5');

UPDATE products SET name = 'Pack de 5 ligas de resistencia', price_cents = 6500, stock = 5,
  description = 'Pack con 5 ligas de resistencia tipo tubo de distintas intensidades, 2 agarraderas acolchadas, 2 tobilleras, ancla para puerta y bolsa, más una soga para saltar de PVC de 2.75 m. Para entrenar todo el cuerpo y sumar cardio en casa.'
WHERE id = 'PACKTS' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'packs_ligas_3_5');

UPDATE products SET sort_order = sort_order + 1
WHERE sort_order > (SELECT sort_order FROM products WHERE id = 'PACKTS')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'packs_ligas_3_5');

INSERT INTO products (id, name, description, category, price_cents, image, colors, stock, top, sort_order)
SELECT 'PACKT3', 'Pack de 3 ligas de resistencia',
  'Pack con 3 ligas de resistencia tipo tubo de distintas intensidades, 2 agarraderas acolchadas, 2 tobilleras, ancla para puerta y bolsa, más una soga para saltar de PVC de 2.75 m. Para entrenar todo el cuerpo y sumar cardio en casa.',
  'Packs', 5500, 'pack-tubos-soga.jpg', '["multicolor"]'::jsonb, 5, false,
  (SELECT sort_order + 1 FROM products WHERE id = 'PACKTS')
WHERE NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'packs_ligas_3_5')
ON CONFLICT (id) DO NOTHING;

INSERT INTO data_migrations (name) VALUES ('packs_ligas_3_5') ON CONFLICT (name) DO NOTHING;

-- WhatsApp bot: recent customer chats (kept 7 days) and chats handed to a person.
CREATE TABLE IF NOT EXISTS wa_messages (
  id         bigserial PRIMARY KEY,
  phone      text NOT NULL,
  role       text NOT NULL,
  body       text NOT NULL,
  wa_id      text UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS wa_messages_phone_idx ON wa_messages (phone, created_at);
CREATE INDEX IF NOT EXISTS wa_messages_role_idx ON wa_messages (role, created_at);

CREATE TABLE IF NOT EXISTS wa_handoffs (
  phone  text PRIMARY KEY,
  until  timestamptz NOT NULL,
  reason text NOT NULL DEFAULT ''
);

-- Libro de Reclamaciones virtual (Indecopi). Each claim keeps its correlative number and the answer.
CREATE TABLE IF NOT EXISTS complaints (
  id           bigserial PRIMARY KEY,
  created_at   timestamptz NOT NULL DEFAULT now(),
  kind         text NOT NULL CHECK (kind IN ('reclamo', 'queja')),
  name         text NOT NULL,
  doc_type     text NOT NULL,
  doc_number   text NOT NULL,
  address      text NOT NULL,
  phone        text NOT NULL,
  email        text NOT NULL,
  guardian     text NOT NULL DEFAULT '',
  item_type    text NOT NULL CHECK (item_type IN ('producto', 'servicio')),
  item         text NOT NULL,
  amount_cents integer CHECK (amount_cents >= 0),
  order_ref    text NOT NULL DEFAULT '',
  detail       text NOT NULL,
  request      text NOT NULL,
  status       text NOT NULL DEFAULT 'pendiente' CHECK (status IN ('pendiente', 'respondido')),
  response     text NOT NULL DEFAULT '',
  responded_at timestamptz,
  ip_hash      text NOT NULL
);

CREATE INDEX IF NOT EXISTS complaints_created_at_idx ON complaints (created_at DESC);
CREATE INDEX IF NOT EXISTS complaints_ip_hash_idx ON complaints (ip_hash, created_at);

-- Card payments made on the site through Mercado Pago (Card Payment Brick).
ALTER TABLE orders ADD COLUMN IF NOT EXISTS mp_payment_id text NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS paid_at timestamptz;

-- One-time: the legs and glutes pack no longer includes the EVA mat (owner, 2026-12-05).
UPDATE products SET description = 'Pack con un par de tobilleras con peso y set de 5 bandas de látex (rosa y lila, 5 intensidades). Elige tobilleras de 1 kg o 2 kg. Todo para entrenar piernas y glúteos en casa.'
WHERE id = 'PACKGL' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_gluteos_sin_mat');

INSERT INTO data_migrations (name) VALUES ('pack_gluteos_sin_mat') ON CONFLICT (name) DO NOTHING;

-- One-time: glutes pack without the mat. New photo (ankle weights + 5 bands) and lower price:
-- S/ 69 with 1 kg ankle weights, S/ 79 with 2 kg (separately S/ 74 and S/ 84).
UPDATE products SET image = 'pack-piernas-gluteos-sin-mat.jpg', price_cents = 6900, discount_cents = 0
WHERE id = 'PACKGL' AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_gluteos_sin_mat_precio');

UPDATE product_variants v SET price_cents = n.price, discount_cents = 0
FROM (VALUES ('Tobilleras 1 kg', 6900), ('Tobilleras 2 kg', 7900)) AS n (label, price)
WHERE v.product_id = 'PACKGL' AND v.label = n.label
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'pack_gluteos_sin_mat_precio');

INSERT INTO data_migrations (name) VALUES ('pack_gluteos_sin_mat_precio') ON CONFLICT (name) DO NOTHING;

-- One-time: the 20 kg vest ran out (owner, Dec 31). The option stays in the admin with stock 0, ready to restock.
UPDATE product_variants SET stock = 0
WHERE product_id IN ('PACKCH', 'PACKPE', 'PACKBA', 'CHASIN') AND label LIKE '20 kg%'
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_20kg_sold_out');

UPDATE products SET description = replace(replace(replace(description,
  '10, 15 y 20 kg', '10 y 15 kg'), '(10, 15 o 20 kg)', '(10 o 15 kg)'), 'o 15 y 20 kg con tobilleras', 'o 15 kg con tobilleras')
WHERE id IN ('PACKCH', 'PACKPE', 'PACKBA', 'CHASIN')
  AND NOT EXISTS (SELECT 1 FROM data_migrations WHERE name = 'vest_20kg_sold_out');

INSERT INTO data_migrations (name) VALUES ('vest_20kg_sold_out') ON CONFLICT (name) DO NOTHING;
