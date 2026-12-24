# Windows release checks · v0.10.0

## Build from source

Use a clean private checkout on Windows x64. Install the tools described in the [README](../README.md), then install dependencies from the lockfiles. Run these commands from the repository root in PowerShell.

```powershell
uv sync --locked
Set-Location frontend
npm.cmd ci
Set-Location ..
uv run --locked python -m scripts.release
```

The command exports OpenAPI, runs React tests and a production build, runs pytest and synthetic evaluation, stages the Windows application and smoke-tests it, and validates both ZIPs. It repeats the checks after extraction using the portable Python runtime. It promotes the two archives, a machine-readable release report and SHA-256 checksums only after the checks pass. Each output file is replaced separately. Keep backups and verify the checksum list if interrupted.

A Python runtime version difference from `uv.lock` stops the default build. For explicitly identified local previews, `python -m scripts.release --preview` records the differences under `runtime_drift` in both `dist/release-report.json` and the packaged `build-info.json`. This does not skip tests, dependency file checks, version agreement between application components or archive checks. A matching inventory is only one part of dependency review. It does not prove provenance or the absence of known vulnerabilities.

## Verify a portable build

1. Before extraction, compare the result of `Get-FileHash -Algorithm SHA256 -LiteralPath .\dist\DiskGuardian-AI-Windows-x64.zip` against a trusted copy of the corresponding entry in `SHA256SUMS.txt`. The archive is unsigned. Never run a package from an untrusted source.
2. Extract the entire archive into a new, private directory. Open **Verify installation.cmd**. The bundled standard-library checker compares all expected files with the SHA-256 inventory and rejects missing, changed, additional and linked files. This command is read-only. The inventory excludes only itself.
3. After verification, launch **DiskGuardian AI.cmd**. Keep data and custom files outside the installation directory. If verification fails, preserve the separate data profile and re-extract a trusted archive into another new directory.
4. To roll back, quit the application and use the prior trusted build. Back up the entire closed application profile before upgrading. Test an older build against a copy of its compatible profile before returning to daily use.

An embedded verifier and manifest can both be changed by someone who controls the install. The local check detects accidental drift. Authenticate downloads separately.

## Decision 19 · Distribution boundaries

The Windows package stays portable and runs with standard user permissions. The project file list in `scripts/release-files.json` is explicit. Review and update it when adding a source file. Shared entries ship in both artifacts. Frontend build products ship only in the portable archive. Tests, development scripts and UI sources ship in the source archive. Local profiles, logs and build caches are outside this list. Python runtime packages are copied from a fixed dependency list and checked against their installed distribution records. These records are local build inputs.

The archive checker validates Windows paths, duplicate members, links, CRCs, workspace contents and installed file hashes. Runtime packages, version differences, the number of verified files, gate outcomes and benchmark values are recorded without the build user's paths. The report and checksums remain beside the archives.

## Release checklist

- Confirm the signed-off source revision, review dependency provenance, security advisories and redistribution licenses, and rebuild in a clean locked environment.
- Review the [validation evidence](validation.md), [security boundaries](security.md) and outstanding hardware and desktop checks. Use synthetic fixtures only.
- Validate independent Windows 10 and 11 machines, browser accessibility, native shell notifications, logon, physical sleep and separate disposable NTFS drives.
- Sign the final deliverables and provide authentic checksums through a trusted distribution channel before public deployment. Recompute checksums after signing.
