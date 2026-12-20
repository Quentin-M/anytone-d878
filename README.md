<p align="center">
  <img src="assets/banner.svg" alt="anytone-d878: firmware fixes, a CPS and a CLI for the AnyTone AT-D878UVII" width="100%">
</p>

**anytone-d878** fixes and programs the AnyTone AT-D878UVII on firmware 4.00. A patch to the stock firmware puts FM
voice and every DMR message on one channel. An open CPS, with a GUI and a headless CLI, programs the radio and flashes
firmware from macOS, Linux or Windows.

## Firmware fixes

<p align="center">
  <img src="assets/firmware.svg" alt="Stock 4.00 needs two channels on two VFOs and loses DMR messages; the patched firmware carries FM voice, DMR SMS, DMR GPS and Call Tip on one A+D channel, plus eight fixes to daily use" width="100%">
</p>

The patch adds code to unused flash and redirects stock calls into it. It never ships the vendor's image: you bring
the official V4.00 package, `fw/` patches it. Design, hook addresses and proof: [`fw/README.md`](fw/README.md).

## What's inside

| Folder | What it is |
|---|---|
| [`fw/`](fw/README.md) | the firmware patch, and a simulator that runs the real firmware of two radios against each other |
| [`cps/`](cps/README.md) | Qt programming software, and `anytone-cli`: read, build, dry-run and write codeplugs, flash firmware |
| [`codeplug/`](codeplug/README.md) | one JSON config plus RepeaterBook, BrandMeister and radioid.net data in, codeplugs for two radios out |

## Quick start

    cmake -S cps -B build -DANYTONE_BUILD_CLI=ON && cmake --build build -j
    build/cli/anytone-cli ports                                  # find the radio
    build/cli/anytone-cli read <port> backup.atd                 # back up first

    cd fw && ./setup.sh ~/Downloads/<V4.00 package>.zip          # Ghidra 12.2, about 5 min
    sh patch/build.sh && python3 patch/package.py                # work/package/patched/*.spi
    ../build/cli/anytone-cli firmware flash <port> work/package/patched/<name>.spi --yes

Flashing erases the codeplug: write `backup.atd` back afterwards. Steps for update mode are in
[`cps/README.md`](cps/README.md#firmware-update).

## License

MIT. The CPS started from [xbenkozx/anytone-cps](https://github.com/xbenkozx/anytone-cps). Not affiliated with
AnyTone or Qixiang.
