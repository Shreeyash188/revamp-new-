# Repository scan behavior

> Historical reference. See the [current project guide](README.md) for setup, runtime behavior and validation.

This project uses commit-based scan caching:

- The first scan of a repository scans the whole repository.
- A completed scan result and the scanned commit SHA are persisted in the database.
- Repeating a scan for the same commit returns the persisted result without scanning again, including when the result contains zero findings.
- When the repository has a different commit SHA, the entire repository must be scanned again. Do not use incremental scanning for commit changes.
- An explicit `force=true` request is allowed to rescan the same commit.

Preserve these rules when changing the scan routes, background task, or database storage code.
