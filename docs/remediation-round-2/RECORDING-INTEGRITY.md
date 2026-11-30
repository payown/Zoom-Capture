# Recording integrity

The archive verifies one recording file for a specific Zoom account, host, meeting occurrence and file ID. An accepted receipt requires a positive byte count for that file, a complete transfer or matching local receipt, a structurally complete M4A with decodable samples in every audio track, and a SHA-256 readback of the published file. Service-generated filenames include the recording identity. Separate provider identities require independently owned files even when their contents are identical.

## Evidence for completeness

| Observation | How the archive uses it |
|---|---|
| Zoom file ID and individual `file_size` | A positive count from the scoped recording-file record is compared with the received bytes. A list/detail size conflict withdraws verification until provider data agrees. A missing or zero count supplies no independent size evidence. A previously established count can be reused for the same stable identity in the absence of a contradiction. |
| Completed HTTP response | A full successful response is required. A partial content range, truncated stream or contradictory identity-encoded Content-Length fails. The downloader checks bounds before writing each chunk and checks the final count. Content-Length measures a particular response, and compressed transport length can differ from the decoded file length. |
| Meeting duration, recording start and end | These describe the meeting or recording interval. A segment may cover only part of a meeting or cross midnight. Zoom's schema provides separate file start and end times and an aggregate meeting size. It supplies no documented equality between these time intervals and the number of decoded samples in an individual M4A. The archive retains the reported start instants where available. |
| Container and decoded duration | A complete early fragment can end at a valid box boundary, report a plausible duration and decode to EOF. Short segments can also be genuine. The validator checks bounded outer boxes and positive media data, forces MOV input, disables external data references, and decodes every audio stream to PCM with decoder errors fatal. It requires a nonempty result for each track. |
| SHA-256 | A local digest links validated bytes to published bytes and later restores. The Zoom file metadata used here supplies an independent byte count. It supplies no cryptographic source digest. A same-length substitution that also decodes cannot be ruled out by these checks alone. |

Zoom's recording API describes the fields on meeting and recording-file objects. The transport and fragmented-container behavior are documented independently. [Zoom Meetings API, cloud recordings](https://developers.zoom.us/docs/api/meetings/) · [HTTP Content-Length](https://www.rfc-editor.org/rfc/rfc9110.html#name-content-length) · [FFmpeg MOV fragmentation](https://ffmpeg.org/ffmpeg-formats.html#Fragmentation)

## What an administrator sees

When size evidence is missing, decodable audio stays in a private candidate. The tracked row is `unverified`, with a reason and an instruction to refresh Zoom file details. Once the same identity has a positive count, the worker can revalidate its local copy and publish it. If the retained bytes differ, the candidate remains visible for review and the worker can retrieve a fresh copy under a separate name. Conflicting authoritative sizes also invalidate earlier archive-root receipts. A provider-side change with identical size has no independent version identifier in the evidence used here.

The dashboard reads the SQLite index. It reports the number of verified identities, visible M4A paths at the last scan, pending identities and private candidates. Open **Archive** to inspect the state, reason, last verification and relative path. A path on a pending row can be a reservation. **Private recovery candidates** contains retained stages and physically present orphan stages discovered by scan. **Unidentified files** lists public M4A paths with no currently verified local identity. A copied archive with unfamiliar names can contain valuable audio in either section. Keep it for review. Use the UTC segment-date filter to find a segment that starts the day after its meeting. An unavailable segment timestamp falls back to the stored archive date.

Scanning rechecks the recorded size, digest and physical ownership of tracked verified paths before advancing the inventory timestamp. Missing or damaged paths drop out of verified totals. Stored receipts and their digest remain available for reconciliation. Changes made after a scan appear at a subsequent check. Full scans read the media bytes and can take substantial time on a large archive. Dashboard and Archive requests read the index without walking the media tree.

## Regression evidence

The baseline accepted a playable 0.255-second prefix of a 2.023-second reference when Zoom size was absent. The new regression offers both a complete reference and a well-formed early fragment with an unknown size. Both stay private. With a confirmed full-file byte count, the complete local reference recovers without a second transfer. The earlier fragment remains available when the full file is fetched. With its own independent, matching count, an intentionally short segment verifies.

The media tests exercise real AAC decoding on FFmpeg 7.1.1 and 9.1. A two-track fixture passes before the second track is damaged and fails afterwards. Streamhash v1 and v2 have different wire formats. The parser tests cover nonempty tracks, empty PCM, missing output rows and duplicate indices. Mock transport tests exercise a clean early EOF, an oversized chunk and a contradictory response length. Additional preservation, runtime and staging qualifications are described in [Recovery validation](RECOVERY-VALIDATION.md) and [Runtime requirements](RUNTIME-REQUIREMENTS.md).

## Staging evidence still required

Use an independently prepared provider export and original downloaded reference bytes from a dedicated staging tenant. Compare account, host, occurrence, file, byte count and digest for every expected segment, including separate participant audio, sparse or late metadata and a cross-midnight segment. Record unresolved entries individually. Qualify storage semantics and the selected FFmpeg distribution under the actual service identity. Review private candidate growth and free storage after sustained failures. The fixture results establish application behavior for their inputs. They cannot establish what every tenant returns or identify a same-size provider-side replacement.
