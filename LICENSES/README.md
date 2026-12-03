# License map

This repository uses separate licenses for distinct classes of project material. A file's explicit license notice takes precedence over these defaults. Third-party material is never relicensed by these general notices. The CC-BY-4.0 default applies to original written documentation and diagrams, not to software source code embedded in documentation, third-party excerpts, or assets with separate notices.

| Material | Default license | Scope |
|---|---|---|
| Software source and software build files | MPL-2.0 | Root LICENSE; SPDX: MPL-2.0 |
| Original project documentation, specifications, diagrams, and written research notes | CC BY 4.0 | SPDX: CC-BY-4.0; official legal code: https://creativecommons.org/licenses/by/4.0/legalcode |
| Hardware design source (schematics, PCB layouts, mechanical CAD, HDL intended to define hardware, and manufacturing source) | CERN-OHL-S-2.0 only when explicitly marked | SPDX: CERN-OHL-S-2.0; official CERN license text: https://ohwr.org/cern_ohl_s_v2.txt |
| Third-party code, data, media, standards excerpts, and assets | Their own license | Preserve upstream notices and record provenance |

## Applying the hardware license

CERN-OHL-S-2.0 is selected as the project's intended strongly reciprocal license for hardware design source. It is **not automatically applied to every file in this repository**. A hardware design directory must contain a license notice and the applicable license text before any design files are represented as covered. The current repository does not yet designate a complete hardware-design source directory under this license. Until such a directory is explicitly designated and its design files carry the license notice, no existing hardware-related document or source file should be assumed to be licensed under CERN-OHL-S-2.0.

When the first distributable hardware design is added:
1. confirm that the project has the rights to license every design contribution;
2. add the unmodified official CERN-OHL-S-2.0 text in the design directory;
3. add a source notice identifying the covered design files and their license;
4. preserve third-party component, footprint, symbol, and CAD-library notices; and
5. verify that the complete preferred source needed to modify and manufacture the design is included or clearly referenced.

The strong-reciprocal choice is intended to keep modifications to covered hardware design source available to downstream users. It does not mean that all software used to operate a physical product is automatically covered by CERN-OHL-S-2.0.

## Patent and trademark boundaries

MPL-2.0 and CERN-OHL-S-2.0 contain license-specific patent provisions. Neither license grants project trademark rights or guarantees patentability. Public disclosure can affect patent novelty in some jurisdictions. Review potentially patentable inventions before publishing enabling details or accepting third-party contributions that may affect ownership. The CLA is not retroactive: existing contributions must be audited separately before any alternative-license or commercial relicensing offer.
