# Current PortalAI Academic downloads

[Back to downloads](../README.md#download-and-install)

**Bundle 2026.12.04-bundle14** includes the native installers, complete optional model download catalogs, and compatible optional companions. Models download during installation; their weights are not embedded in these ZIPs.

| Choice | Application |
| --- | --- |
| [Windows](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.04-bundle14/PortalAI-Academic-Windows-Bundle-2026.12.04-bundle14.zip) | r93, x64 |
| [Mac](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.04-bundle14/PortalAI-Academic-Mac-Bundle-2026.12.04-bundle14.zip) | Experimental r93, Apple silicon / Intel |
| [Linux](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.04-bundle14/PortalAI-Academic-Linux-Bundle-2026.12.04-bundle14.zip) | Experimental r93, x86-64 |
| [All three OSes](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.04-bundle14/PortalAI-Academic-Universal-Bundle-2026.12.04-bundle14.zip) | Windows r93; Mac/Linux r93 |

## Install at the drive root or a folder you choose

1. Extract the entire ZIP into a new folder. Keep **Packages**, **Setup**, **Utilities** and the setup scripts together. The standalone launcher asset alone is not a complete installer bundle.
2. Windows: open **Start Setup.cmd**. Mac: open **Start Setup.command**. Linux: run **bash prepare-setup.sh**.
3. Choose the **installation root directory**. The default is the drive containing the bundle. Windows offers an editable field, **Browse** and **Drive root**; Mac/Linux ask in the terminal.
4. Choose the components, review model licenses, and install. Windows **All components** selects the current edition's models, native companions and current installer ZIP copies; **Express** remains a small starter setup. Mac/Linux offer **Select all** in their model chooser and a separate optional suite chooser.

For a Windows root of `E:\`, the application goes in `E:\PortalAI Windows` and selected companions in `E:\Utilities`. Mac/Linux use **PortalAI Mac** and **PortalAI Linux** under their chosen root. **Platforms** contains prepared installer files only. Extracting the ZIP into a deeply nested folder does not change where the application is installed.

Existing application and selected companion folders are protected against accidental replacement. An unrelated **Utilities / Installers** folder is allowed. If setup has already prepared **Platforms**, run the native installer there directly; it also defaults to its drive root. Use **Update existing** or the native **--upgrade** workflow for an installed application.

Use NTFS on Windows, APFS on Mac, or executable ext4 on Linux. Each OS completes its own native installation; carrying all three installers on NTFS does not make Mac/Linux runtimes installed or supported on NTFS. [Requirements](INSTALLATION.md).

## Complete optional model downloads

Qwen4 35B-A3B Q4_K_M adds the standard model with revision-pinned weights, projectors, license and publisher cards. The standard weights/projector need about 33.5 GB; the Full standard/abliterated pair needs about 70.4 GB, before the native engine and filesystem overhead. The 24 GB CUDA target tiers are 32 GB system RAM with 8,192 context and 64 GB RAM with 16,384 context; fresh memory checks remain authoritative. Older small and vision models retain their roles. [Qwen4 setup, streaming controls and limits](Qwen4_r93.txt).

Qwen 3.6 35B-A3B Q3 and GLM 5.3 Flash Standard IQ2_XXS are separate optional downloads with native runtime packages. GLM is experimental, manual-only and very slow on a 32 GiB host when disk-backed. Mac/Linux collect native streaming choices before downloads begin. [Performance and portability limits](RELEASE-r93.txt).

Windows offers an unchecked Qwen-Image-Edit-2511 + Lightning download with publisher terms review. Its weights are not included in the ZIP. Supported NVIDIA CUDA hardware can use one to three references; Settings also retains the existing editor and optional guided planning. Native Mac/Linux do not yet support this editor.

Academic includes its complete eligible standard-model catalog, including ACE-Step 4B, Whisper Turbo and FLUX 9B FP8. Full-only assets and Portable Abliterator remain excluded. The complete selection size depends on optional models, engines and retained installer copies; setup calculates the selected files and temporary space before downloading.

All model choices remain optional and retain their license and intended-use review. Selecting a model does not guarantee it fits the computer's RAM/VRAM or that every experimental Mac/Linux backend supports it. You can also supply your own compatible model.

FLUX downloads require the recipient's own publisher access and Hugging Face read token after accepting the publisher's terms. Tokens start empty, are used only during that installation, and are not stored in bundle files or receipts. GitHub credentials for private downloads are entered separately.

Setup verifies selected files and available space before installation. After a successful installation it removes verified completed temporary downloads; interrupted downloads remain available for retry. Enough space for the temporary downloads and final installation is required.

## Keep current installers on the drive

**Keep installer copy** choices save the current complete Windows, Mac, Linux or all-three-OS ZIP in **Utilities / Installers / edition / platform**. Setup requires the exact current release's published SHA-256 digest before downloading; it never falls back to an older native kit. The all-three-OS ZIP recreates this same setup workflow after extraction.

Windows **All components** also selects these installer copies. Installing the other edition's application remains a separate choice; its Windows payload is r93. Academic offers only Academic installer copies.

## Optional companions

Projection and **Home Assistant 0.5.13 + Recovery 0.1.0** are included in **Utilities / your OS**. Selecting Projection in the native suite chooser installs the clean bundled Projection and HA setup together in the root's **Utilities** folder. It does not pair a device or configure Home Assistant. Configure your own connection only when wanted; no credentials or user data are bundled.

Academic excludes Portable Abliterator and Full-only model assets.

Windows reset and Weight-Space Editor launchers remain in the native application where supported. Use them from the application's Utilities page. For an existing companion, preserve **Connections** and **state** and follow the [guarded upgrade guide](RELEASE-HA-0.5.13.md).

## Verification and current versions

r93 adds Qwen4 hardware recommendations, shared Settings/Chat effort and variant controls, lazy embedding-table reads and memory-gated MoE streaming acceleration. Independent native streaming, memory placement warnings and synchronized Chat/Settings controls remain available on all three OSes. Existing media workflows remain available within their platform limits. See the measured validation and release notes below.

- [Whole-download checksums](https://github.com/Zhandragon/PortalAI-Academic/releases/download/v2026.12.04-bundle14/SHA256SUMS.txt)
- [Bundle manifest and build validation](DOWNLOAD-BUNDLES.json)
- [r93 all-platform update](RELEASE-r93.txt), [Home Assistant 0.5.13](RELEASE-HA-0.5.13.md)
- [Release history and tracked changes](RELEASE-HISTORY.md)

Each ZIP contains **bundle.json**, **BUNDLE-CONTENTS.json** and **SHA256SUMS**. PowerShell **-VerifyOnly** and Bash **--verify-only** verify preparation inputs without launching; **-ExtractOnly** / **--extract-only** prepares the native installer without launching.

Archive contents and installer metadata are verified. Physical Mac/Linux installations were not rerun. Physical 3090/4090 inference and throughput acceptance remain pending. Application, policy, installer, native-build and package checks are recorded in [r93 validation](VALIDATION-r93.json).
