# Third-party notices

Plaso Studio is a graphical front end for [plaso](https://github.com/log2timeline/plaso). The
standalone `PlasoStudio.exe` bundles plaso, its libraries and a Python runtime so that it runs on a
machine with nothing installed. **All of the forensic processing is done by these projects;** Plaso
Studio only drives them. Their authors deserve the credit, and their licenses apply to them.

Every component is redistributed **unmodified**. The full license texts are inside the app, in the
`licenses` folder next to `PlasoStudio.exe` (in the portable zip, or in the folder the single exe
unpacks itself to), and each component's source code is available from the link in the table.

## Notes on specific licenses

- **LGPL-3.0** — 37 components, including the libyal format libraries (libewf, libvshadow,
  libbde, libfsntfs, ...) by Joachim Metz, Qt for Python (PySide6, shiboken6) and talloc inside
  pytsk3. They are used as separate, dynamically loaded modules (`.pyd` / `.dll` files in the app's
  `_internal` folder). You may replace any of them with your own build of the same library; the
  portable zip makes this easy. Their source is published at the links below.
- **The Sleuth Kit** (inside pytsk3) is under the Common Public License 1.0 and the IBM Public License
  1.0. Source: <https://github.com/sleuthkit/sleuthkit>.
- **certifi** is under the Mozilla Public License 2.0. Source: <https://github.com/certifi/python-certifi>.
- **PyInstaller**'s bootloader is GPL-2.0 with an exception that allows distributing applications
  built with it under any license.
- **Apache-2.0** components (plaso, dfvfs, dfwinreg, dfdatetime, artifacts, ...) include their
  `NOTICE` / `AUTHORS` / `ACKNOWLEDGEMENTS` files where the project ships them.

## Components

| Component | Version | License | Source |
|---|---|---|---|
| acstore | 20260411 | Apache-2.0 | <https://github.com/log2timeline/acstore> |
| altair | 6.4.0 | BSD-3-Clause | <https://github.com/vega/altair> |
| artifacts | 20260421 | Apache-2.0 | <https://github.com/ForensicArtifacts/artifacts> |
| attrs | 26.1.0 | MIT | <https://pypi.org/project/attrs/> |
| beautifulsoup4 | 4.15.0 | MIT License | <https://www.crummy.com/software/BeautifulSoup/bs4/> |
| bencode.py | 4.1.0 | BitTorrent Open Source License | <https://github.com/fuzeman/bencode.py> |
| certifi | 2026.11.20 | MPL-2.0 | <https://github.com/certifi/python-certifi> |
| cffi | 2.1.1 | MIT-0 | <https://github.com/python-cffi/cffi> |
| charset-normalizer | 3.5.3 | MIT | <https://github.com/jawah/charset_normalizer> |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | <https://github.com/pyca/cryptography/> |
| defusedxml | 0.7.1 | PSFL | <https://github.com/tiran/defusedxml> |
| dfdatetime | 20261205 | Apache-2.0 | <https://github.com/log2timeline/dfdatetime> |
| dfvfs | 20260924 | Apache-2.0 | <https://github.com/log2timeline/dfvfs> |
| dfwinreg | 20260411 | Apache-2.0 | <https://github.com/log2timeline/dfwinreg> |
| dtfabric | 20260506 | Apache-2.0 | <https://github.com/libyal/dtfabric> |
| Events | 0.5 | BSD | <http://github.com/pyeve/events> |
| Flor | 1.1.3 | BSD3 | <https://github.com/DCSO/flor> |
| google-auth | 2.63.5 | Apache 2.0 | <https://github.com/googleapis/google-cloud-python/tree/main/packages/google-auth> |
| google-auth-oauthlib | 1.5.0 | Apache 2.0 | <https://github.com/googleapis/google-cloud-python/tree/main/packages/google-auth-oauthlib> |
| grpcio | 1.86.0 | Apache-2.0 | <https://github.com/grpc/grpc> |
| idna | 3.22 | BSD-3-Clause | <https://github.com/kjd/idna> |
| Jinja2 | 3.1.6 | BSD License | <https://github.com/pallets/jinja/> |
| jsonschema | 4.26.0 | MIT | <https://github.com/python-jsonschema/jsonschema> |
| jsonschema-specifications | 2025.9.1 | MIT | <https://github.com/python-jsonschema/jsonschema-specifications> |
| libbde-python | 20260916 | LGPL-3.0-or-later | <https://github.com/libyal/libbde> |
| libcaes-python | 20261028 | LGPL-3.0-or-later | <https://github.com/libyal/libcaes> |
| libcreg-python | 20260523 | LGPL-3.0-or-later | <https://github.com/libyal/libcreg> |
| libesedb-python | 20260704 | LGPL-3.0-or-later | <https://github.com/libyal/libesedb> |
| libevt-python | 20260705 | LGPL-3.0-or-later | <https://github.com/libyal/libevt> |
| libevtx-python | 20260705 | LGPL-3.0-or-later | <https://github.com/libyal/libevtx> |
| libewf-python | 20260924 | LGPL-3.0-or-later | <https://github.com/libyal/libewf> |
| libfcrypto-python | 20260521 | LGPL-3.0-or-later | <https://github.com/libyal/libfcrypto> |
| libfsapfs-python | 20261030 | LGPL-3.0-or-later | <https://github.com/libyal/libfsapfs> |
| libfsext-python | 20260821 | LGPL-3.0-or-later | <https://github.com/libyal/libfsext> |
| libfsfat-python | 20260826 | LGPL-3.0-or-later | <https://github.com/libyal/libfsfat> |
| libfshfs-python | 20260922 | LGPL-3.0-or-later | <https://github.com/libyal/libfshfs> |
| libfsntfs-python | 20260827 | LGPL-3.0-or-later | <https://github.com/libyal/libfsntfs> |
| libfsxfs-python | 20260901 | LGPL-3.0-or-later | <https://github.com/libyal/libfsxfs> |
| libfvde-python | 20260923 | LGPL-3.0-or-later | <https://github.com/libyal/libfvde> |
| libfwnt-python | 20260602 | LGPL-3.0-or-later | <https://github.com/libyal/libfwnt> |
| libfwsi-python | 20260522 | LGPL-3.0-or-later | <https://github.com/libyal/libfwsi> |
| liblnk-python | 20260525 | LGPL-3.0-or-later | <https://github.com/libyal/liblnk> |
| libluksde-python | 20260902 | LGPL-3.0-or-later | <https://github.com/libyal/libluksde> |
| libmodi-python | 20260902 | LGPL-3.0-or-later | <https://github.com/libyal/libmodi> |
| libmsiecf-python | 20260525 | LGPL-3.0-or-later | <https://github.com/libyal/libmsiecf> |
| libolecf-python | 20260526 | LGPL-3.0-or-later | <https://github.com/libyal/libolecf> |
| libphdi-python | 20260902 | LGPL-3.0-or-later | <https://github.com/libyal/libphdi> |
| libqcow-python | 20260703 | LGPL-3.0-or-later | <https://github.com/libyal/libqcow> |
| libregf-python | 20260526 | LGPL-3.0-or-later | <https://github.com/libyal/libregf> |
| libscca-python | 20260527 | LGPL-3.0-or-later | <https://github.com/libyal/libscca> |
| libsigscan-python | 20260902 | LGPL-3.0-or-later | <https://github.com/libyal/libsigscan> |
| libsmdev-python | 20260902 | LGPL-3.0-or-later | <https://github.com/libyal/libsmdev> |
| libsmraw-python | 20260902 | LGPL-3.0-or-later | <https://github.com/libyal/libsmraw> |
| libvhdi-python | 20260901 | LGPL-3.0-or-later | <https://github.com/libyal/libvhdi> |
| libvmdk-python | 20260714 | LGPL-3.0-or-later | <https://github.com/libyal/libvmdk> |
| libvsapm-python | 20260713 | LGPL-3.0-or-later | <https://github.com/libyal/libvsapm> |
| libvsgpt-python | 20260911 | LGPL-3.0-or-later | <https://github.com/libyal/libvsgpt> |
| libvshadow-python | 20260714 | LGPL-3.0-or-later | <https://github.com/libyal/libvshadow> |
| libvslvm-python | 20260901 | LGPL-3.0-or-later | <https://github.com/libyal/libvslvm> |
| lz4 | 4.4.5 | BSD License | <https://github.com/python-lz4/python-lz4> |
| MarkupSafe | 3.0.4 | BSD-3-Clause | <https://github.com/pallets/markupsafe/> |
| narwhals | 2.31.0 | MIT | <https://github.com/narwhals-dev/narwhals> |
| networkx | 3.7 | BSD-3-Clause | <https://github.com/networkx/networkx> |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | <https://github.com/numpy/numpy> |
| oauthlib | 4.0.1 | BSD-3-Clause | <https://github.com/oauthlib/oauthlib> |
| opensearch-protobufs | 1.2.0 | Apache-2.0 | <https://github.com/opensearch-project/opensearch-protobufs> |
| opensearch-py | 3.2.0 | Apache-2.0 | <https://github.com/opensearch-project/opensearch-py> |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | <https://github.com/pypa/packaging> |
| pandas | 3.1.2 | BSD-3-Clause | <https://github.com/pandas-dev/pandas> |
| plaso | 20261027 | Apache-2.0 | <https://github.com/log2timeline/plaso> |
| protobuf | 7.37.0 | BSD-3-Clause | <https://developers.google.com/protocol-buffers/> |
| psutil | 7.2.2 | BSD-3-Clause | <https://github.com/giampaolo/psutil> |
| pyasn1 | 0.6.5 | BSD-2-Clause | <https://github.com/pyasn1/pyasn1> |
| pyasn1_modules | 0.4.2 | BSD | <https://github.com/pyasn1/pyasn1-modules> |
| pycparser | 3.12 | BSD-3-Clause | <https://github.com/eliben/pycparser> |
| pyparsing | 3.3.3 | MIT | <https://github.com/pyparsing/pyparsing.git> |
| PySide6_Essentials | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | <https://code.qt.io/cgit/pyside/pyside-setup.git/> |
| python-dateutil | 4.0.0 | BSD-3-Clause | <https://github.com/dateutil/dateutil> |
| pytsk3 | 20261210 | Apache-2.0 | <https://github.com/py4n6/pytsk> |
| pytz | 2026.6 | MIT | <https://github.com/stub42/pytz.git> |
| PyYAML | 6.0.4 | MIT | <https://github.com/yaml/pyyaml> |
| pyzmq | 27.3.0 | BSD-3-Clause | <https://github.com/zeromq/pyzmq> |
| redis | 8.2.0 | MIT | <https://github.com/redis/redis-py> |
| referencing | 0.37.0 | MIT | <https://github.com/python-jsonschema/referencing> |
| requests | 2.34.2 | Apache-2.0 | <https://github.com/psf/requests> |
| requests-oauthlib | 2.0.0 | ISC | <https://github.com/requests/requests-oauthlib> |
| rpds-py | 2026.9.1 | MIT | <https://github.com/crate-py/rpds> |
| shiboken6 | 6.12.1 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | <https://code.qt.io/cgit/pyside/pyside-setup.git/> |
| soupsieve | 4.1.5 | MIT | <https://github.com/facelessuser/soupsieve> |
| timesketch-api-client | 20261014 | Apache License, Version 2.0 | <http://www.timesketch.org/> |
| timesketch-import-client | 20261014 | Apache License, Version 2.0 | <http://www.timesketch.org/> |
| typing_extensions | 4.16.0 | PSF-2.0 | <https://github.com/python/typing_extensions> |
| tzdata | 2026.6 | Apache-2.0 | <https://github.com/python/tzdata> |
| urllib3 | 2.8.0 | MIT | <https://github.com/urllib3/urllib3> |
| xlrd | 2.0.2 | BSD | <http://www.python-excel.org/> |
| xlsxwriter | 3.3.5 | BSD-2-Clause | <https://github.com/jmcnamara/XlsxWriter> |
| yara-python | 4.5.4 | Apache 2.0 | <https://github.com/VirusTotal/yara-python> |
| zstd | 1.5.7.2 | BSD | <https://github.com/sergey-dryabzhinsky/python-zstd> |
| Python | 3.13.17 | PSF-2.0 (includes OpenSSL, libffi, SQLite, zlib, bzip2, xz notices) | <https://www.python.org/> |
| PyInstaller (bootloader) | 6.22.3 | GPL-2.0-or-later with the PyInstaller bootloader exception | <https://github.com/pyinstaller/pyinstaller> |

_Generated by `packaging/collect_licenses.py` on 2026-12-14 from the installed package metadata of the build._
