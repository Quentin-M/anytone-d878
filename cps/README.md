# cps: programming software and `anytone-cli`

A cross-platform CPS for the AT-D878UVII on firmware 4.00 (radio reports `ID878UV2` / `V101`), in C++ and Qt 6, plus
`anytone-cli`, the same codeplug engine without the GUI. Based on
[xbenkozx/anytone-cps](https://github.com/xbenkozx/anytone-cps) (MIT). Keep a backup of your codeplug.

## Build

    cmake -S cps -B build -DANYTONE_BUILD_CLI=ON -DANYTONE_BUILD_TESTS=ON
    cmake --build build -j
    (cd build && ctest)

Needs CMake 3.16+ and Qt 6 (Widgets, SerialPort, Multimedia). `build/desktop/anytone-cps` is the GUI, `build/cli/anytone-cli` the CLI.

## `anytone-cli`

    anytone-cli read <port> radio.atd                    read the radio
    anytone-cli build in.atd out.atd --channels c.csv --zones z.csv ...
    anytone-cli dryrun out.atd                           encode, decode, compare
    anytone-cli write <port> out.atd --yes               write radio data (contacts and images stay)

`build` matches channels by name and frequency, never by slot, and sets the startup zones and channels by name.
`codeplug/` drives it from one JSON config.

## Firmware update
Writes a vendor firmware package (`<name>.spi` with its `.CDI` and `.CDD`) to the radio over the USB serial port, the
exchange of the vendor's CPS, so it works on macOS and Linux as well as Windows.

    anytone-cli ports                                    serial ports with their USB vendor:product id
    anytone-cli firmware check <pkg.spi>                 read the package and check it, opens no port
    anytone-cli firmware probe <port>                    radio in update mode: ask who it is, writes nothing
    anytone-cli firmware flash <port> <pkg.spi> --yes    check the package and the radio, then write the firmware

1. `anytone-cli read <port> backup.atd` (the update deletes the codeplug and the digital contacts); GPS and APRS off in the radio menu; full battery.
2. Switch the radio off, then on while holding PTT and PF3 (red LED blinks: update mode). `anytone-cli ports` shows its port.
3. `firmware probe <port>`, then `firmware flash <port> <pkg.spi> --yes`.
4. Switch the radio off, then on while holding PTT and PF1; confirm the initialization with the green menu key; set date and time; `write` the codeplug again.

`flash` writes nothing unless the three files agree, the image lies above the bootloader with a plausible vector table,
and the radio identified itself as the package's model and hardware version. Each 32-byte block is acknowledged and
sent again up to three times; the bootloader is never touched, so an interrupted update is repeated with the same
command. The exchange follows the description in [reald/anytone-flash-tools](https://github.com/reald/anytone-flash-tools)
(GPL-2.0, tested there on D878UV firmware 1.20p and 1.21); the code is written from that description.
`firmware-update-test` and the ctest `firmware_cli` check it against a simulated bootloader (lost, late and refused
acknowledgements, a wrong model, a cancelled transfer, the serial code through a pseudo-terminal).

## Developer tools
Headless checks (not part of the default build, `-DANYTONE_BUILD_TESTS=ON`):
- `list-order-test <codeplug.atd>|synthetic` sorts/moves every list and checks that the object graph is unchanged in memory, after the write encoder + read decoder, and after saving and loading `.atd`.
- `xml-roundtrip-test [seeds]` fills an in-memory radio image with random data, reads it, saves it to `.atd` XML, loads it again and compares what would be written to the radio.
- `contacts-tool dry|write|verify` writes the contact database from a codeplug file to an in-memory image or to the radio (contact regions only) and verifies it byte by byte.
- `serial-peek <port> <hex-address>...` reads 16-byte blocks from the radio (PROGRAM, read and END only, nothing is written).

> Never write single 16-byte blocks to the radio to change one setting: the D878UVII erases the surrounding flash block when the session ends. Always write complete regions, as the CPS does.

## Version number
The version is written in one place, the file `VERSION` (`MAJOR.MINOR.PATCH`). CMake reads it, the
application shows it in the About window next to the changelog, and the build stops if the first
release heading of [CHANGELOG.md](CHANGELOG.md) carries a different number. A new feature visible to
the user raises the minor number, every fix raises the patch number.

## Feature parity
Compared against the official AnyTone D878UVII CPS (v4.00, screenshots of every menu entry and dialog) and the code in this repository.

Legend: **R/W** = read from and write to the radio implemented; **R** = read only; **File** = editable and saved in the `.atd` codeplug file only, no radio transfer; **-** = not implemented. R/W means the code path exists; it has not necessarily been verified on every firmware.

### Common Setting
| Official CPS item | anytone-cps | Radio | Notes |
| - | :---: | :---: | - |
| Channel | Yes | R/W | List + full edit dialog (all fields visible in the official dialog: APRS, digital, encryption, 5Tone/2Tone/DTMF, scrambler). Copy/cut/paste, sort and reorder |
| Zone | Yes | R/W | A/B channel, hide flag, member editor (add/remove, Up/Down) |
| Scan List | Yes | R/W | Priority channels, look-back, dropout, dwell |
| Roaming Channel | Yes | R/W | |
| Roaming Zone | Yes | R/W | |
| FM | Yes | R/W | |
| Auto Repeater Offset Frequencies | Yes | R/W | |
| Device Information | Yes | R | Model, bands and version |
| Optional Setting | Yes | R/W | All 17 tabs: Power-on, Alert Tone, Alert Tone1, Display, GPS/Ranging, VFO Scan, Auto repeater, Record, Volume/Audio, Work Mode, Vox/BT, STE, FM, Power Save, Key Function, Other, Digital Func |
| Alarm Setting (Emergency Information) | Yes | R/W | Analog alarm, digital alarm, work alone, man down |
| Local Information | Yes | R | Read-only; editing is under Tool -> Expert Options |
| Hot Key | Yes | R/W | Analog Quick Call, State Information, Hot Key tabs |
| APRS | Yes | R/W | Digital + analog channels, 8 fix positions, receive filters, report flags |
| GPS Roaming | Yes | R/W | |

### Digital
| Official CPS item | anytone-cps | Radio | Notes |
| - | :---: | :---: | - |
| Master ID | Yes | R/W | |
| Radio ID List | Yes | R/W | |
| Contact/Talk Group | Yes | R/W | |
| Prefabricated SMS | Yes | R | Writing is disabled: the radio does not show templates written with the known layout |
| Receive Group Call List | Yes | R/W | |
| Encryption Code | Yes | R/W | |
| AES Encryption Code | Yes | R/W | |
| ARC4 Encryption Code | Yes | R/W | |
| Digital Contact List (1-500,000) | Yes | R/W | 25 pages of 20,000 contacts |
| Friends List | CLI | W (unverified on radio) | `anytone-cli build --friends f.csv` (Name,DMR ID) sets Call Alert bit 4 on digital contacts, adding missing ones; no GUI dialog |
| Talk Alias Settings | Yes | R/W | |

### Analog
| Official CPS item | anytone-cps | Radio | Notes |
| - | :---: | :---: | - |
| Analog Address Book | Yes | R/W | |
| 5Tone Setting | Yes | R/W | Decode, encode, information codes, PTT ID BOT/EOT, special call |
| 2Tone Setting | Yes | R/W | Encode and decode tabs |
| DTMF Setting | Yes | R/W | M1-M16, PTT ID, remote kill/stun, special call |

### Menus and tools
| Official CPS item | anytone-cps | Notes |
| - | :---: | - |
| File: New / Open / Save / Save As | Yes | Codeplug stored as `.atd` (XML); the official `.rdt` format is not read or written |
| Model / Model Information / Set Com | Yes | |
| Read from / Write to radio | Yes | Selectable regions: radio data, digital contacts, boot image, standby pictures |
| Import / Export | Yes | CSV lists; channel, zone and talk group imports, przemienniki.net repeater lists |
| Boot Image, Standby BK Picture 1/2 | Yes | R/W |
| Default Channel Information | Yes | |
| Expert Options (AT_OPTIONS) | Yes | R/W of the 0x100 local information block |
| Firmware and Icon Updates | - | Menu entry present but disabled |
| APRS Information Manager | - | Menu entry present but disabled |
| View menu, toolbar read/write shortcuts | - | |
| Per-row sort/move of lists | Extra | Not in the official CPS: sort by column and move to top/up/down/bottom with all references remapped |

Other differences:
- Additional channel fields exist in anytone-cps (Compand, QDC 1200, custom scrambler, DMR CRC ignore, TX interrupt) that are not visible in the official channel dialog screenshot.
- Only FW 4.00 (radio reports `ID878UV2` / `V101`) is supported. D890UV (FW 1.03) pages (AM Air, AM Zone, Repeater Whitelist, Satellite) exist in the code but are outside this comparison.


## Serial port on Linux

    sudo usermod -a -G dialout $USER     # then log out and in again
