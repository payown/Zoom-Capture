# Maintaining a qualified image

## Weekly review

The Docker qualification workflow is configured for Mondays at 09:17 UTC, on push and pull request, and on manual dispatch. GitHub runs cron only from the default branch. This work is on `codex/production-remediation`; the default branch is `main`. Until an owner adopts the workflow there, run the following weekly from an authenticated maintenance workstation. Check the SHA and date in Actions every week, including after repository inactivity. These jobs have read-only repository permissions and build locally on disposable Linux runners. [Workflow](../../.github/workflows/container.yml) · [GitHub schedule semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)

```sh
gh workflow run container.yml --repo payown/Zoom-Capture --ref codex/production-remediation
gh run list --repo payown/Zoom-Capture --workflow container.yml --event workflow_dispatch --limit 3
```

1. Download both architecture artifacts and retain them in an access-controlled evidence store before the 30-day GitHub expiry. Record the Git SHA, run/attempt, scanner and database timestamps, both config and platform digests, image and transfer sizes, secret scan exit status, and hashes of the unmodified vulnerability and SBOM files. File size and vulnerability counts can differ by architecture.

   ```sh
   : "${RUN_ID:?qualification run ID}"
   for arch in amd64 arm64; do
     gh run download "$RUN_ID" --repo payown/Zoom-Capture --name "image-evidence-$arch" --dir "evidence/$RUN_ID/$arch"
     (cd "evidence/$RUN_ID/$arch" && sha256sum vulnerabilities.json sbom.json runtime.json oci-first.json)
   done
   ```

2. Compare **all** package/advisory rows and distinct identifiers to the previous accepted image. Resolve source packages, versions and distribution backports with Debian's tracker. CI compares the Debian packages reported by dpkg and all pinned Python dependencies with the unfiltered scan and SBOM. A separate gate flags new or reintroduced advisory IDs for disposition. The severity gate fails on every Critical row and on High rows with a reported fix. Review changes in severity or affected code even for previously assessed IDs. CI queries PyPI for exact runtime and test pins and runs independent secret checks on committed source and on the image filesystem/configuration. Keep matched secret text private. If a real credential has entered Git or an image layer, stop the release and revoke it at its issuer before distributing further evidence. [Disposition matrix](VULNERABILITY-DISPOSITIONS.md) · [Debian security tracker](https://security-tracker.debian.org/tracker/)
3. Review new vendor releases and advisories against the exact loaded binaries. Check the OpenSSL timeline, including earlier notices since the last review, for both the CPython and PyCA libraries. Check CPython, bundled Expat, SQLite (WAL and enabled extensions) and FFmpeg (MOV, enabled audio decoders, hashing) as well as the PyCA wheel and CA bundle. Record each advisory, publication date, fixed release/commit, call path, target architecture, disposition and reviewer. A release may require changes even if the OS scanner reports zero fixable rows. [OpenSSL timeline](https://openssl-library.org/news/timeline/) · [OpenSSL affected branches and fixes](https://openssl-library.org/news/vulnerabilities/) · [PyCA releases](https://cryptography.io/en/latest/changelog/) · [CPython advisories](https://github.com/python/cpython/security/advisories) · [Expat changes](https://github.com/libexpat/libexpat/blob/master/expat/Changes) · [SQLite changes](https://sqlite.org/changes.html) · [FFmpeg security](https://ffmpeg.org/security.html)
4. CI also checks the current OpenSSL advisory date and releases on both loaded branches, FFmpeg and SQLite releases and security indexes, and the latest stable Expat release. A changed marker or unreadable source requires review. Read the actual bulletins for amended descriptions under existing CVE numbers, and update the review markers only after documenting their disposition. [Native monitor](../../tools/check_native_updates.py)
5. Review the Actions summary for differences between the pinned Python manifest digest, the current tag and the current patch release on that Python minor/Debian suite. A moved tag produces a warning. The build still uses its reviewed digest. Check scanner release/checksums, BuildKit and runner/action updates. A failed lookup is an incomplete review.

## Approve a replacement

Change the base digest, signed Debian snapshot, source archives and wheel hashes together as applicable. Verify source authenticity, dependency and native linkage changes. Keep the old protected image/OCI archive. Run both native builds and regressions, examine the full SBOM, advisory dispositions and independent rebuild comparison, then rehearse restore, rollback and the longest representative recording on isolated storage. Update the image-specific record and obtain owner approval for the digest and cutover time. A protected candidate publication workflow can attach provenance to the candidate index and SBOM attestations to the two platform manifests. Normal pushes and weekly scans have no publication or deployment step. [Rebuild and transfer](RUNTIME-QUALIFICATION.md) · [Candidate publication controls](../../.github/workflows/publish-candidate.yml) · [Updates and rollback](UPDATES-AND-ROLLBACK.md)
