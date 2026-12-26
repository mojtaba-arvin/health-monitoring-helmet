# Manufacturer source register

All sources below are manufacturer-controlled. Where a manufacturer page has no numbered revision, that fact is stated rather than inventing one.

| Item | Manufacturer part number | Official source | Revision / source state |
|---|---|---|---|
| Optical AFE | MAX86141ENP+ | https://www.analog.com/media/en/technical-documentation/data-sheets/max86140-max86141.pdf | MAX86140/MAX86141 Data Sheet Rev. 5, 2023-08-24; package drawing 21-100134; 20-pin WLP, 5x4, 0.4 mm pitch |
| Host module | NINA-B306-01B-00 | https://content.u-blox.com/sites/default/files/NINA-B3_DataSheet_UBX-17052099.pdf | u-blox UBX-17052099 R15, 2026-02-16; NINA-B306 open-CPU module based on nRF52840 |
| C1 22 uF | GRM155R60J226ME11D | https://www.murata.com/en-global/products/productdetail?partno=GRM155R60J226ME11D | Murata product specification; no numbered revision published; accessed 2026-12-26 |
| C2 0.1 uF | GRM155R71C104KA88D | https://www.murata.com/en-global/products/productdetail?partno=GRM155R71C104KA88D | Murata product specification; no numbered revision published; accessed 2026-12-26 |
| C3 1 uF | GRM155R61A105KE15D | https://www.murata.com/en-global/products/productdetail?partno=GRM155R61A105KE15D | Murata product specification; no numbered revision published; accessed 2026-12-26 |
| C4 10 uF | GRM188R61E106MA73D | https://www.murata.com/en-global/products/productdetail?partno=GRM188R61E106MA73D | Murata product specification; no numbered revision published; accessed 2026-12-26 |
| J1/J2 2x5 header | TSW-105-07-G-D | https://www.samtec.com/products/tsw-105-07-g-d | TSW series product page; no numbered revision published; accessed 2026-12-26 |

## Package and layout provenance

- Analog Devices identifies MAX86141ENP+ as a 20-pin WLP, 2.048 x 1.848 mm, 5 x 4, 0.4 mm ball pitch.
- The MAX86141 datasheet references package drawing 21-100134 and Application Note 1891 for WLP land-pattern guidance. The current footprint is therefore marked provisional pending a package-orientation and land-pattern review.
- The u-blox NINA-B3 datasheet identifies NINA-B306-01B-00 as the open-CPU, internal-PCB-antenna module variant without the internal 32.768 kHz crystal.
- Samtec's product page is the source for the connector family and ordering code. The generic 2x5 footprint is not claimed to be a manufacturer-certified land pattern.


## WLP assembly reference

- Analog Devices / Maxim Application Note 1891, *Wafer-Level Packaging (WLP) and Its Applications*: https://www.analog.com/media/en/technical-documentation/tech-articles/waferlevel-packaging-wlp-and-its-applications.pdf. This is general WLP assembly guidance; it does not replace verification of the MAX86141 package-specific land pattern.
