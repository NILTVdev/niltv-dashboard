-- 038: NIL TV athlete registry: alternate handles and the website switch.
--
-- ambassadors (the NIL TV athlete registry; table and API names stay as they
-- are so the app's roster import keeps working):
--   other_usernames   comma list of a person's OTHER current Instagram
--                     accounts (a second account, not an old handle; old
--                     handles stay in previous_usernames). Attribution, the
--                     directory merge and the welcome parser match on them.
--   show_on_website   staff override for the niltv.com athletes list:
--                     NULL = automatic (confirmed and announced on or after
--                     2026-10-01), TRUE = always listed, FALSE = never listed.
--
-- The three known second accounts are linked by the welcome scan
-- (backend/jobs/ambassadors.py link_known_aliases), not here: some of those
-- rows only appear once the scan reads the new announcement phrasing.
--
-- Applied automatically by scripts/migrate.py on deploy.

ALTER TABLE ambassadors ADD COLUMN IF NOT EXISTS other_usernames TEXT;
ALTER TABLE ambassadors ADD COLUMN IF NOT EXISTS show_on_website BOOLEAN;
