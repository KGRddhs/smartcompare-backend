-- What the texts from 056 on need beside 045 and 052. Invented rows only.
BEGIN;

-- 057 reads these three columns.
CREATE TABLE public.comparisons (
    user_id uuid,
    schema_version integer NOT NULL,
    full_response jsonb
);
ALTER TABLE public.comparisons ENABLE ROW LEVEL SECURITY;

INSERT INTO public.kb_merchants (host, country) VALUES ('testhouse.example.test', 'BH');
INSERT INTO public.kb_products (id, brand, name, concentration, identity_confidence)
VALUES ('fragrances|testhouse|velvet|edp', 'Testhouse', 'Velvet', 'EDP', 'medium');
INSERT INTO public.kb_variants (id, product_id, concentration, size_ml)
VALUES ('fragrances|testhouse|velvet|edp|100', 'fragrances|testhouse|velvet|edp', 'EDP', 100);

COMMIT;
