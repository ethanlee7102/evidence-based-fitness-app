-- Remove the video upload/analysis feature (from 001/00001/002). Nothing in the app
-- uses it any more: no screen, route or endpoint; `videos` and `analyses` were empty.
--
-- Why now (pre-deploy security audit, 2026-12-13): the "Public can view videos"
-- storage policy let anyone, even without signing in, list and download every file in
-- the private `videos` bucket, and "Users can upload videos" let any signed-in account
-- (anonymous demo guests included) upload files of any size or type.
--
-- The bucket's 93 files (261 MB, orphaned: their owner account no longer existed) and
-- the bucket itself were deleted through the Storage API with the owner's approval;
-- Supabase doesn't allow deleting storage objects with SQL.

drop policy if exists "Public can view videos" on storage.objects;
drop policy if exists "Users can upload videos" on storage.objects;
drop policy if exists "Users can view own videos" on storage.objects;
drop policy if exists "Users can delete own videos" on storage.objects;

-- analyses references videos, so it goes first.
drop table if exists public.analyses;
drop table if exists public.videos;
