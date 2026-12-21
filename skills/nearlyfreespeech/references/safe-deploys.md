# Safe deploys

Patterns for a script that uploads to a live site. Most apply to any host; the link swap is for FreeBSD and macOS.

## What is sent

- Copy the files to a private snapshot, scan the snapshot, and upload that same snapshot. Scanning the working tree and uploading it later leaves a gap in which files can change.
- Allow known file types and refuse the rest. Refuse private keys, API tokens, `.env` and server config files, databases, archives, logs, private IP addresses and home-directory paths. Check that a file's first bytes match its extension.
- Refuse links and any path with an empty, `.` or `..` part. Refuse two names that differ only by case.
- Offer no flag that skips the scan. An exception names one file and one rule, and is reviewed.
- When files arrive as a stream, end it with a marker holding the file count and refuse a stream without it. A stream cut short can look complete, and a mirrored delete would then remove the rest of the site.

## What is touched

- Give each target fixed destinations. When apps share a host, exclude every other app's paths from uploads and deletes.
- Never send or overwrite server config or live data. Use delete only on a target that owns its whole folder.
- Upload shared files before the pages that load them, so a request between transfers finds both.
- Hold one lock per target for the whole deploy. Pin the host key; never accept a new one automatically.
- Run linting and tree walks on the host at low priority, since the live site shares its CPU.

## Releases and rollback

- Upload a release beside the live one, verify it there, then switch one link. Keep the previous release for rollback, and refuse a rollback to code that cannot read the current data version.
- Switch by creating the new link under a temporary name and renaming it over the old one. On FreeBSD and macOS use `ln -sfh` and `mv -fh`: without `-h` both follow the old link and write inside the old release. GNU uses `ln -sfn` and `mv -T`.
- Check the served HTTPS response afterwards, on every instance deployed.

## Deploy lock

On a machine where agents run, the strongest form is a gate that agents cannot edit. Its code and rules are owned by root, and a separate system user alone can read the deploy key. Agents may run only the gate, which scans and uploads. A person installs it, changes its rules and removes every other deploy key. Prove one real deploy through it before removing the old key.

A project's deploy script detects the lock and hands its folders to the gate, so the release command stays the same on every machine. Steps that need a shell on the host are fixed scripts inside the gate, chosen by name and given validated values.
