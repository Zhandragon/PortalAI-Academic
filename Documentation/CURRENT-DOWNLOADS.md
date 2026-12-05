# Current PortalAI Academic downloads

r94 fixes saved-context attribution, structured tool-call correction, hardware-fit
preview delays, the blank slow-model dialog and guided-tour redraw lag.
[Changes and validation scope](RELEASE-r94.txt).

These are small **online installers**. They contain application changes, installer
code, configuration and checksum-pinned inventories. Environments, models and
optional companion packages download separately. The published r93 shared runtime
baseline is reused at its exact SHA-256; r94 does not upload another copy of it.

| Download | ZIP size | Platform |
| --- | --- | --- |
| [Windows](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.05-bundle15/PortalAI-Academic-Windows-Bundle-2026.12.05-bundle15.zip) | 1.17 MiB | x64 |
| [Mac](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.05-bundle15/PortalAI-Academic-Mac-Bundle-2026.12.05-bundle15.zip) | 0.50 MiB | Experimental native Mac |
| [Linux](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.05-bundle15/PortalAI-Academic-Linux-Bundle-2026.12.05-bundle15.zip) | 0.61 MiB | Experimental native Linux |
| [Universal](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.05-bundle15/PortalAI-Academic-Universal-Bundle-2026.12.05-bundle15.zip) | 2.19 MiB | All three installers |

## Install or update

Extract the whole ZIP to a writable folder and keep its files together.
Windows: open **Install PortalAI.exe**. Mac: open **Install PortalAI.command**
(or run it with bash if executable permissions were lost). Linux: run
**sh Install-PortalAI.sh**. Universal uses **Prepare All Three Systems** launchers;
it prepares each native installer under **Prepared**, without installing other OSes.
Run a prepared installer on its matching operating system.

Core preparation needs no private GitHub account. The shared initial downloads
are approximately 632 MiB Windows, 562 MiB Mac or 508 MiB Linux; Universal fetches
all three. Windows also fetches a verified 11 MiB Python bootstrap. Keep at least
8 GiB free for preparation, plus the installation/model space calculated by setup.
Verified Downloads cache files are reusable. Prepared folders are working files,
not part of the small installer distribution. Offline setup needs these verified
downloads cached first; the tiny kit by itself is not an offline installer.

Choose the destination and optional components in the native installer. Exit an
existing PortalAI normally first, then choose **Update existing** on Windows or
the native **--upgrade** workflow on Mac/Linux. Accounts, preferences and model
weights remain in place; recovery is retained. Do not merge application folders.
Use NTFS for Windows, APFS for Mac or executable native Linux storage.
[Installation and upgrade details](INSTALLATION.md).

## Models and optional companions

The complete optional model catalog is retained. Qwen4 35B-A3B Q4_K_M and its
matching projector use a separate compatible native runtime. Full additionally
offers its abliterated partner; Academic retains standard model boundaries.
The Full pair and projectors need about 65.6 GiB before runtime and filesystem
overhead. Existing smaller chat and vision models retain their roles.
[Qwen4 hardware tiers, streaming and limits](Qwen4_r93.txt).

Model weights download only after selection and publisher-license review.
FLUX requires the recipient's own publisher access. No credentials are bundled.
Optional Projection and Home Assistant 0.5.13/Recovery 0.1.0 download as pinned
shared components only if selected. Their matching host patch is retained.
Full Windows also offers the separate Portable Abliterator setup. Existing
companion Connections and state are protected; setup does not pair devices.

**Keep installer copy** downloads the current small Windows, Mac, Linux or
Universal bundle into Utilities/Installers. GitHub's exact release asset SHA-256
is required before copying. Installing the other edition remains a separate
choice and prepares its current online kit first. Private Full release copies
still require the recipient's GitHub access; core store-kit setup does not.

## Verification

Each kit contains KIT-SHA256.json and BOOTSTRAP-SHA256SUMS. The Windows launcher
pins the inventory hash; launchers verify kit files before preparation. Downloads
are size/SHA-256 checked, metadata deltas require exact base and target hashes,
and every resulting application member is checked before native setup.

[Whole-download checksums](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.05-bundle15/SHA256SUMS.txt) · [Test evidence](VALIDATION-r94.json)

Windows-host source, policy and package tests do not establish native Mac/Linux GUI acceptance or physical 3090/4090 inference throughput. Streaming remains experimental and opt-in.
