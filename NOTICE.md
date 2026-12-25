# License and third-party notices

SPDX-License-Identifier: GPL-3.0-or-later

Design Factory's original source code, Python adapters (including Blender API scripts), build and test scripts, CI workflows, schemas, documentation and synthetic demonstration assets are distributed under the GNU General Public License, version 3 or (at your option) any later version published by the Free Software Foundation. See the unmodified full license text in [LICENSE](LICENSE). Copyright in original contributions remains with their respective rights holders. Retain applicable copyright and license notices. No warranty is provided, to the extent permitted by applicable law.

## Separately licensed software

- **FreeCAD:** https://github.com/FreeCAD/FreeCAD and https://www.freecad.org/ . FreeCAD and its dependencies retain their own component-specific license terms, including LGPL-family terms. See the upstream source and license notices for the specific distribution used.
- **Blender:** https://www.blender.org/about/license/ . Blender is GPL-licensed; its component dependencies have their own terms. Design Factory's distributed scripts using Blender's Python API are GPL-3.0-or-later.
- **GitHub Actions:** the workflows reference separately obtained third-party actions pinned to exact commits. Their own licenses apply to those actions; their code is not bundled here.

The operator provisions native tools separately from pinned upstream distributions or the historical Ubuntu package set. This repository does not distribute FreeCAD or Blender binaries, bundled libraries, third-party visual assets, or proprietary materials. The upstream projects do not endorse or sponsor Design Factory. Any future redistribution of third-party software must be assessed against the licenses and notices of the exact redistributed components.

## Administratively admitted standalone distributions

See the [accepted dependency licensing policy](docs/Factory_Dependency_Licensing_Policy_Amendment.md) and [A02 distribution admission](docs/DF-MESH-01-R1_A02_Distribution_Admission.md) for the exact standalone Trimesh, Cython, python-fcl, NumPy and SciPy identities, acquisition restrictions and controlling legal companions. The policy text is preserved as accepted; A02 records its owner-approved admission. No dependency binary, corresponding source or notice-distribution wrapper has been published here. The complete register and legal companions remain in private custody. Direct-upstream use eligibility is not downstream redistribution permission; all source, notice, relinking and privacy limitations remain in force. These standalone distributions are not integrated runtime dependencies or newly qualified Factory capabilities.

Ordinary user-generated designs and rendered outputs are not automatically licensed under the project's GPL solely because they were produced with the software. Users remain responsible for rights in any supplied inputs and third-party material.

The synthetic examples are non-load-rated demonstrations, not certified engineering or fabrication plans. Public CI is intended for synthetic inputs only. Keep personal files, credentials, private designs and private infrastructure out of Git history and Actions artifacts.
