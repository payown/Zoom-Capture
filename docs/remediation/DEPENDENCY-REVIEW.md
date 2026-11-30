# Dependency review

The audit recorded 27 package/advisory matches across ten packages on the installed host and 19 across two packages in the original clean install. Their union contains 38 distinct advisories. Each row below identifies the affected original releases, the published fix, and the application's use of that component. The full CVE and PYSEC aliases remain in the original inventory. [Historical release metadata](../audit/evidence/dependency-advisories.json)

The revised CPython 3.13.3 Windows environment installed exact versions into a separate virtual environment. All 31 runtime releases returned zero active version-level advisories through the public PyPI JSON API on November 30, 2026. The interpreter's packaging tool, operating system, native decoder and browser are separate inventories. Version-level matches do not measure production exposure. Recheck at staging time using `python tools/check_dependencies.py` and `python -m pip check`. [PyPI JSON release API](https://docs.pypi.org/api/json/)

| Advisory | Original affected pins | Published fix | Application and compatibility review |
|---|---|---|---|
| [GHSA-6q48-6c7w-9gw2](https://osv.dev/vulnerability/GHSA-6q48-6c7w-9gw2) | certifi==2025.4.26 | 2026.10.18 | Requests uses the packaged trust store for Zoom HTTPS. |
| [GHSA-537c-gmf6-5ccf](https://osv.dev/vulnerability/GHSA-537c-gmf6-5ccf) | cryptography==43.0.3 | 48.0.1 | The wheel supplies OpenSSL. The application uses Fernet and verifies pre-upgrade ciphertext. |
| [GHSA-79v4-65xg-pq4g](https://osv.dev/vulnerability/GHSA-79v4-65xg-pq4g) | cryptography==43.0.3 | 44.0.1 | The wheel supplies OpenSSL. The application uses Fernet and verifies pre-upgrade ciphertext. |
| [GHSA-jwv3-5hgf-82ww](https://osv.dev/vulnerability/GHSA-jwv3-5hgf-82ww) | cryptography==43.0.3 | 49.0.0 | The application uses Fernet. The affected certificate path verifier is outside that code path. |
| [GHSA-m2h6-j472-rp4c](https://osv.dev/vulnerability/GHSA-m2h6-j472-rp4c) | cryptography==43.0.3 | 49.0.0 | The application uses Fernet. The affected certificate path verifier is outside that code path. |
| [GHSA-m959-cc7f-wv43](https://osv.dev/vulnerability/GHSA-m959-cc7f-wv43) | cryptography==43.0.3 | 46.0.6 | The application uses Fernet. The affected certificate path verifier is outside that code path. |
| [GHSA-r6ph-v2qm-q3c2](https://osv.dev/vulnerability/GHSA-r6ph-v2qm-q3c2) | cryptography==43.0.3 | 46.0.5 | The application uses Fernet and contains no curve verification calls. |
| [GHSA-69hj-f68j-2879](https://osv.dev/vulnerability/GHSA-69hj-f68j-2879) | filelock==3.18.0, filelock==3.32.7 | 4.2.1 | Native lock files are in the private state directory. Check directory ownership and inherited ACLs. |
| [GHSA-8mx5-7m5m-r77g](https://osv.dev/vulnerability/GHSA-8mx5-7m5m-r77g) | filelock==3.18.0, filelock==3.32.7 | 4.2.1 | Native lock files are in the private state directory. Check directory ownership and inherited ACLs. |
| [GHSA-qmgc-5h2g-mvrw](https://osv.dev/vulnerability/GHSA-qmgc-5h2g-mvrw) | filelock==3.18.0 | 3.20.3 | Soft-lock backend. The supported state store uses native OS locks. |
| [GHSA-w853-jp5j-5j7f](https://osv.dev/vulnerability/GHSA-w853-jp5j-5j7f) | filelock==3.18.0 | 3.20.1 | Native lock files are in the private state directory. Check directory ownership and inherited ACLs. |
| [GHSA-567q-5qvw-pf92](https://osv.dev/vulnerability/GHSA-567q-5qvw-pf92) | filelock==3.32.7 | 4.2.1 | Soft-lock backend. The supported state store uses native OS locks. |
| [GHSA-6627-m3xw-93mp](https://osv.dev/vulnerability/GHSA-6627-m3xw-93mp) | filelock==3.32.7 | 4.2.1 | Soft-lock backend. The supported state store uses native OS locks. |
| [GHSA-9c4x-gm8v-wgc4](https://osv.dev/vulnerability/GHSA-9c4x-gm8v-wgc4) | filelock==3.32.7 | 4.2.1 | Soft-lock backend. The supported state store uses native OS locks. |
| [GHSA-9j6q-wvj5-jgjg](https://osv.dev/vulnerability/GHSA-9j6q-wvj5-jgjg) | filelock==3.32.7 | 4.2.1 | Soft-lock backend. The supported state store uses native OS locks. |
| [GHSA-9vhv-jxww-xfm5](https://osv.dev/vulnerability/GHSA-9vhv-jxww-xfm5) | filelock==3.32.7 | 4.2.1 | Read/write-lock backend. The application uses exclusive native locks. |
| [GHSA-cwqr-hh33-gh44](https://osv.dev/vulnerability/GHSA-cwqr-hh33-gh44) | filelock==3.32.7 | 4.2.1 | Read/write-lock backend. The application uses exclusive native locks. |
| [GHSA-fq56-3cx3-fjxp](https://osv.dev/vulnerability/GHSA-fq56-3cx3-fjxp) | filelock==3.32.7 | 4.2.1 | Soft-lock backend. The supported state store uses native OS locks. |
| [GHSA-j8f7-rjxc-mr56](https://osv.dev/vulnerability/GHSA-j8f7-rjxc-mr56) | filelock==3.32.7 | 4.0.9 | Read/write-lock backend. The application uses exclusive native locks. |
| [GHSA-m462-7rxw-wvpg](https://osv.dev/vulnerability/GHSA-m462-7rxw-wvpg) | filelock==3.32.7 | 4.2.1 | Soft-lock backend. The supported state store uses native OS locks. |
| [GHSA-rfpc-qcw5-3pc4](https://osv.dev/vulnerability/GHSA-rfpc-qcw5-3pc4) | filelock==3.32.7 | 4.2.1 | Soft-lock backend. The supported state store uses native OS locks. |
| [GHSA-v4x8-3wr5-3wq8](https://osv.dev/vulnerability/GHSA-v4x8-3wr5-3wq8) | filelock==3.32.7 | 4.2.1 | Read/write-lock backend. The application uses exclusive native locks. |
| [GHSA-68rp-wp8r-4726](https://osv.dev/vulnerability/GHSA-68rp-wp8r-4726) | Flask==3.1.2 | 3.1.3 | Signed dashboard sessions are used. Private responses disable caching. |
| [GHSA-65pc-fj4g-8rjx](https://osv.dev/vulnerability/GHSA-65pc-fj4g-8rjx) | idna==3.10 | 3.15 | Requests performs hostname processing. Media origins are validated before attaching credentials. |
| [GHSA-5239-wwwm-4pmq](https://osv.dev/vulnerability/GHSA-5239-wwwm-4pmq) | Pygments==2.19.1 | 2.20.0 | Syntax highlighting arrives through a transitive dependency. No dashboard highlighting path was identified. |
| [GHSA-mf9w-mj56-hr94](https://osv.dev/vulnerability/GHSA-mf9w-mj56-hr94) | python-dotenv==1.1.1 | 1.2.2 | The service reads one explicit environment file. It does not invoke dotenv file-editing APIs. |
| [GHSA-9hjg-9r4m-mvj7](https://osv.dev/vulnerability/GHSA-9hjg-9r4m-mvj7) | requests==2.32.3 | 2.32.4 | Ambient credentials affect request authentication. Media requests explicitly control authorization. |
| [GHSA-gc5v-m9x4-r6x2](https://osv.dev/vulnerability/GHSA-gc5v-m9x4-r6x2) | requests==2.32.3 | 2.33.0 | ZIP-based certificate/path extraction. The supported install uses ordinary wheels and a virtual environment. |
| [GHSA-2xpw-w6gg-jr37](https://osv.dev/vulnerability/GHSA-2xpw-w6gg-jr37) | urllib3==2.4.0 | 2.6.0 | Streaming and decoding are relevant to remote media. Test interrupted streams and verify decoded media. |
| [GHSA-38jv-5279-wg99](https://osv.dev/vulnerability/GHSA-38jv-5279-wg99) | urllib3==2.4.0 | 2.6.3 | HTTP redirect handling. Zoom transport handles redirects explicitly. |
| [GHSA-48p4-8xcf-vxj5](https://osv.dev/vulnerability/GHSA-48p4-8xcf-vxj5) | urllib3==2.4.0 | 2.5.0 | Browser runtime. The provider client runs in CPython. |
| [GHSA-8988-9cw3-xx77](https://osv.dev/vulnerability/GHSA-8988-9cw3-xx77) | urllib3==2.4.0 | 2.8.0 | Applicable to HTTP proxy configurations. Media redirect origins and headers are explicitly checked. |
| [GHSA-gm62-xv2j-4w53](https://osv.dev/vulnerability/GHSA-gm62-xv2j-4w53) | urllib3==2.4.0 | 2.6.0 | Streaming and decoding are relevant to remote media. Test interrupted streams and verify decoded media. |
| [GHSA-pq67-6m6q-mj2v](https://osv.dev/vulnerability/GHSA-pq67-6m6q-mj2v) | urllib3==2.4.0 | 2.5.0 | HTTP redirect handling. Zoom transport handles redirects explicitly. |
| [GHSA-qccp-gfcp-xxvc](https://osv.dev/vulnerability/GHSA-qccp-gfcp-xxvc) | urllib3==2.4.0 | 2.7.0 | Applicable to HTTP proxy configurations. Media redirect origins and headers are explicitly checked. |
| [GHSA-vxq7-64xx-v4gw](https://osv.dev/vulnerability/GHSA-vxq7-64xx-v4gw) | urllib3==2.4.0 | 2.8.0 | Streaming and decoding are relevant to remote media. Test interrupted streams and verify decoded media. |
| [GHSA-29vq-49wr-vm6x](https://osv.dev/vulnerability/GHSA-29vq-49wr-vm6x) | Werkzeug==3.1.5 | 3.1.6 | Flask serves static assets. Archive browsing exposes metadata and log filenames are constrained. |
| [GHSA-g6x2-hccm-hh4m](https://osv.dev/vulnerability/GHSA-g6x2-hccm-hh4m) | Werkzeug==3.1.5 | 3.1.9 | Flask serves static assets. Archive browsing exposes metadata and log filenames are constrained. |

The selected cryptography version is 50.0.2 and filelock is 4.3.2. Tests exercise Fernet data, process and thread exclusion, stale ownership and restart with these versions. Requests 2.34.2 and urllib3 2.8.0 run against controlled provider fixtures. Waitress 3.0.2 provides the loopback WSGI listener. The serviced environment targets CPython 3.12–3.13. The clean Windows run used 3.13.3. One pinned transitive distribution requires Python 3.12 or newer. Install a separate interpreter and retain the previous environment for rollback. [PyCA changelog](https://cryptography.io/en/latest/changelog/) · [Waitress deployment](https://flask.palletsprojects.com/en/stable/deploying/waitress/)

The synthetic decoder tests used the preinstalled FFmpeg 7.1.1 Windows binary. The FFmpeg project lists security fixes for later releases. Provision a maintained, patched build for each deployment and test media validation on it. Check the distribution's exact build/backport history separately from Python package metadata. The project does not distribute the decoder. [FFmpeg security releases](https://ffmpeg.org/security.html)


The test-only npm lock contains Playwright 1.62.1, playwright-core 1.62.1, axe-core 4.10.3 and the optional macOS filesystem watcher. The clean Windows test installation used npm install --ignore-scripts. npm audit checked the locked graph against the public npm advisory registry on November 30, 2026 and reported zero known vulnerabilities. No Node package loads in the deployed dashboard. The browser test invokes a separately installed Chromium executable. [Browser package lock](../../package-lock.json)

## Python test-only dependencies

Beautiful Soup 4.14.3 and Soup Sieve 4.1.3 support the synthetic dashboard tests. Both final releases returned zero active advisories on November 30, 2026. Run `python tools/check_dependencies.py --include-dev` to reproduce the 33-pin check. The initial test pin of Soup Sieve 2.8.1 matched eight distinct advisories. Four additional PYSEC records repeated the same underlying CVEs. The tests supply their own selectors and parse locally generated pages. Production uses neither package. [Published 2.8.1 metadata](https://pypi.org/pypi/soupsieve/2.8.1/json) · [Soup Sieve release history](https://facelessuser.github.io/soupsieve/about/changelog/)

| Original advisory | Affected parser or matcher behavior | Published fix |
|---|---|---|
| GHSA-836r-79rf-4m37 | Attribute selector processing can consume excessive CPU. | 2.8.4 |
| GHSA-2wc2-fm75-p42x | Large selector lists can consume excessive memory. | 2.8.4 |
| GHSA-j934-xhv5-fg8f | Trimming selector text can consume excessive CPU. | 2.9.0 |
| GHSA-gjv8-xp57-g29c | Identifier matching can consume excessive CPU. | 2.9.0 |
| GHSA-4j63-6c4x-wfg4 | Matching sibling relationships can become expensive. | 2.10.0 |
| GHSA-mmhr-3c5m-f64f | Matching descendants can become expensive in nested documents. | 4.0.0 |
| GHSA-7g44-g9rc-x53w | Deeply nested selectors can exhaust parser recursion. | 3.0.2 |
| GHSA-6655-6qjp-jx7x | Processing escaped identifiers can consume excessive CPU. | 3.0.2 |

The final release requires Python 3.11.5 or newer, within the project's supported range. The 95 Python tests and 13 browser views passed after the test-only upgrade.
