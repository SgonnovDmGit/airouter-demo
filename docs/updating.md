# Update AIRouter Demo manually

Use an explicit release tag and digest supplied in the Compose file. Do not
replace it with `edge` or `latest`. This procedure assumes the PostgreSQL major
version is unchanged; database major upgrades are separate.

1. Retain the current Compose file, `.env` and image reference. Back up the
   database and keep `MASTER_KEY` with the backups in protected storage.
   Schedule a maintenance window and stop writes before the final backup.
2. Take the Compose pin from the newer demo release. Check its release notes
   for migration requirements. Run `docker compose config --quiet`, then
   `docker compose pull airouter` and `docker compose up -d --wait`.
3. In the Administration panel, check the new version and that your settings
   and catalog survived. Send a request you control and confirm both the
   answer and the recorded usage. A healthy container alone does not prove
   the upgrade.

## Roll back

If the new image did not run any migrations or write data, restore the old
pin and restart with it. If it did, or if you are unsure, do not point the
old binary at the migrated database. Stop AIRouter, restore the pre-update
backup to a separate clean database, then use the old pin, the restored
database and its original `MASTER_KEY`. Keep the post-update database until
you have reviewed any writes since the backup. Never use `down -v` as a
rollback procedure.
