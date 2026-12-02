-- 039: Library stores the app's AI tags.
--
-- New library_items columns, sent by the app's sync (all optional there, so
-- older payloads still sync):
--   schools   every school a clip features (school stays the single main one)
--   sports    every sport a clip features (sport stays the single main one)
--   brands    brands seen or named in the clip
--   setting   where it was shot, one short phrase
--   moods     tone words
--   safety    {"profanity", "third_party_logos", "copyrighted_music", "minors"}:
--             each true, false or null (not checked)
--
-- Schools, sports, brands, setting and moods join the search vector at
-- weight B. As in 037 the generated column is dropped and added again with
-- the new function, and the helpers stay schema-qualified so pg_dump restores.
--
-- Applied automatically by scripts/migrate.py on deploy.

ALTER TABLE library_items ADD COLUMN IF NOT EXISTS schools TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE library_items ADD COLUMN IF NOT EXISTS sports TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE library_items ADD COLUMN IF NOT EXISTS brands TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE library_items ADD COLUMN IF NOT EXISTS setting TEXT;
ALTER TABLE library_items ADD COLUMN IF NOT EXISTS moods TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE library_items ADD COLUMN IF NOT EXISTS safety JSONB;

CREATE OR REPLACE FUNCTION public.library_search_vector_v3(
    title TEXT, caption TEXT, summary TEXT, keywords TEXT[],
    sport TEXT, school TEXT, content_type TEXT, content_types TEXT[],
    categories TEXT[], sponsor TEXT, athletes JSONB, unresolved_handles TEXT[],
    tags TEXT[], series_name TEXT,
    schools TEXT[], sports TEXT[], brands TEXT[], setting TEXT, moods TEXT[])
RETURNS tsvector LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
    SELECT public.library_search_vector_v2(title, caption, summary, keywords, sport, school, content_type,
                                           content_types, categories, sponsor, athletes, unresolved_handles,
                                           tags, series_name)
        || public.library_tsv(concat_ws(' ', public.library_join(schools), public.library_join(sports),
                                        public.library_join(brands), setting, public.library_join(moods)), 'B')
$$;

DROP INDEX IF EXISTS idx_library_items_search;
ALTER TABLE library_items DROP COLUMN IF EXISTS search;
ALTER TABLE library_items ADD COLUMN search tsvector GENERATED ALWAYS AS (public.library_search_vector_v3(
    title, caption, summary, keywords, sport, school, content_type, content_types, categories, sponsor,
    athletes, unresolved_handles, tags, series_name, schools, sports, brands, setting, moods)) STORED;
CREATE INDEX IF NOT EXISTS idx_library_items_search ON library_items USING GIN (search);

CREATE INDEX IF NOT EXISTS idx_library_items_schools ON library_items USING GIN (schools);
CREATE INDEX IF NOT EXISTS idx_library_items_sports ON library_items USING GIN (sports);
CREATE INDEX IF NOT EXISTS idx_library_items_brands ON library_items USING GIN (brands);
