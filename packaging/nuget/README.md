# QuantLab2 Windows application package

`QuantLab2.Windows` contains the Windows x64 portable application under
`tools/QuantLab2/`. Adding a PackageReference does not install or launch it.
The application files match the corresponding release ZIP byte for byte.
Its source commit is recorded in the package repository metadata.

## Retrieve and run

Configure access to the private GitHub Packages NuGet feed using
[GitHub's NuGet instructions](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-nuget-registry).
Keep registry credentials outside the repository and scripts. With an authorized
source configured, retrieve the exact version:

```powershell
nuget install QuantLab2.Windows -Version 0.12.4 -Source https://nuget.pkg.github.com/arkonique/index.json -OutputDirectory packages
```

Open `packages/QuantLab2.Windows.0.12.4/tools/QuantLab2/README.md` and use the
included Windows installer/launcher instructions. A supported 64-bit Python and
WebView2 Runtime are required; optional pinned solvers and the optional managed IBKR Gateway are set up by
the explicit application installer. IBKR setup includes private Java and a
private localhost certificate pinned by QuantLab2. Windows trust is unchanged;
review any browser certificate warning yourself. Login/MFA remain interactive. Leaving IBKR off suppresses its startup checks. NuGet extraction itself installs no Python environment,
creates no shortcuts and executes no application setup script. There are no
NuGet `init.ps1`, `install.ps1` or `uninstall.ps1` hooks.

Personal state, API keys, data entitlements and provider sign-ins are configured
separately. No environment file containing keys, books, private workspace state
or downloaded solver environment is included. `.env.example` is a template.
Retain the third-party notices shipped with the application. This package adds
no project license or copyright grant; it declares no invented SPDX license.

## Build and verify

From the repository root on Windows with Python available:

```powershell
powershell -File packaging/nuget/package.ps1
```

The script verifies the final ZIP checksum and complete payload manifest,
checks Microsoft's Authenticode signature on the official NuGet CLI, and packs
the exact payload with this README. Existing package/checksum files are
preserved. No registry push occurs. The local CLI's version/signature/SHA are
recorded under `build/nuget-tools/`; the package checksum is stored beside the
`.nupkg`.

Release QA additionally checks package CRCs, every payload byte, repository/version
metadata, offline local-feed extraction, 35 native desktop policy checks and
native pricing/replay in isolated state. Its `.nupkg.validation.json` records
those actual checks. Runtime QA does not imply market-data entitlement or a
trading result.

NuGet packaging behavior follows Microsoft's
[pack command](https://learn.microsoft.com/en-us/nuget/reference/cli-reference/cli-ref-pack)
and [nuspec specification](https://learn.microsoft.com/en-us/nuget/reference/nuspec).

