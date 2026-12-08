# v0.1.0 source release — distribution review

Date: 2026-12-08. Reviewed inventory at `473c8f9d18653b33089be07f16acae593abb86bd`.

The operator supplied an archive containing the Git tree inventory, host tool versions, local wheel lock and the extracted wheel metadata/license notices. SHA-256 of that evidence archive: `9d54f5535efd84401609e023bf3bf32dce3ea6d74ddf83a0c5f59a52bd3a2b8a`.

## Findings

- The inventory contains 458 regular tracked files, 6.461 MiB uncompressed. No wheel, model-weight, audio or compiled executable file extensions occur. This is a filename/mode inventory check, not a content audit of all historical files or Git history.
- CPython 3.14.10; rustc 1.100.0; GCC 16.2.1; PipeWire 1.6.11; FFmpeg n9.0.2 (GPL enabled and version3 enabled). These are host-provided, not redistributed in the source archive.
- NumPy 2.3.5 and SciPy 1.17.0 wheel tags are cp314-cp314-manylinux_2_27_x86_64 and manylinux_2_28_x86_64. SciPy declares NumPy >=1.26.4,<2.7. The supplied wheel manifest matches the repository lock. Wheel payloads themselves were not included in the review archive and were not independently hashed here.
- Both wheel notices list OpenBLAS (BSD-3-Clause), LAPACK (BSD-3-Clause-Open-MPI), libgfortran (GPL-3.0-or-later WITH GCC-exception-3.1) and libquadmath (LGPL-2.1-or-later). NumPy also lists lapack-lite, dragon4, libdivide and vendored build tools under their respective terms. These notices do not by themselves establish that the corresponding source obligation for the actual binary wheels has been satisfied.

## Distribution decision

Ship source only for the initial public release. Retain the existing explicit upstream download and hash-checked local installation paths. No wheels, native binaries, host tools or models included. Do not publish a wheel-inclusive offline bundle until the exact corresponding source, build modifications and license/notice distribution obligations have been checked. The GCC runtime exception is not a blanket waiver when distributing the runtime libraries themselves. See https://www.gnu.org/licenses/gcc-exception-3.1-faq.html and https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html (section 4). This is an engineering distribution decision, not a legal certification.

Keep the complete committed source snapshot, including research and proofs, because the accepted source checkout was tested as a whole. This is not a separately pruned runtime bundle. Build with `tools/build_source_release.py` from a clean tracked tree; the script checks allowed changes since the accepted checkpoint, file types, Git blob identities and executable modes, and generates a manifest and SHA-256 list. Review the actual archive and sign its checksum file and release tag before publication. No automatic publication or signature creation.

See [clean checkout acceptance](clean-install-evidence.md). An independent clean OS test is not established. Physical acceptance and the proof scope remain as documented. No new runtime or Lean changes are required by this distribution decision.

## Extracted notice hashes

| Evidence file | SHA-256 |
| --- | --- |
| `./notices/scipy/scipy-1.17.0.dist-info/WHEEL` | `8275f82e0b32533a2bbaa0240b869def60116df230bc2425658cc7cc9a63a4af` |
| `./notices/scipy/scipy-1.17.0.dist-info/METADATA` | `6a5fbbbd6ccb4bedd34782730dd78cb840429a82e2f69e55390af1b51bf7999b` |
| `./notices/scipy/scipy-1.17.0.dist-info/LICENSE.txt` | `4daf14e37432e7026165979ecb7a39930707a3e89bef4876cfaf9dad36ed364a` |
| `./notices/numpy/numpy-2.3.5.dist-info/WHEEL` | `8275f82e0b32533a2bbaa0240b869def60116df230bc2425658cc7cc9a63a4af` |
| `./notices/numpy/numpy-2.3.5.dist-info/METADATA` | `6002f29765e5bc1a3be4a1b92ed56b64968a0fecba73e7f81cd536d0c40f4fa3` |
| `./notices/numpy/numpy-2.3.5.dist-info/LICENSE.txt` | `2046a3130e50b11c01659b3a0d963e6ae0b7436ff8e89cbcfd9e87bc6112d595` |
