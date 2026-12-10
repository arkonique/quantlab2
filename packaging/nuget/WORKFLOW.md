# Publish the verified NuGet package

In GitHub, open **Actions → Publish verified Windows package → Run workflow** on the default branch. Enter `2.10.4` for the current release. The input accepts numeric `major.minor.patch` versions only.

The corresponding published stable release, `v2.10.4`, must contain:

- `QuantLab2.Windows.2.10.4.nupkg`
- `QuantLab2.Windows.2.10.4.nupkg.sha256`

The workflow downloads those assets from this repository, verifies SHA256 and the package's ID/version/repository metadata, and pushes the existing package without rebuilding it. It then discovers the registry's package-content endpoint, downloads that version and compares its exact bytes with the release asset. Success appears in the job summary with the package link and hash. A duplicate version is accepted only when the downloaded registry bytes match.

Only the job's short-lived `GITHUB_TOKEN` is used. The workflow requests `contents: read` and `packages: write`; its temporary NuGet configuration is stored under `RUNNER_TEMP` and removed in `finally`. No personal token or repository secret is required. The repository must remain private. New packages are private by default; this workflow does not change visibility.

If authorization fails, check the package's repository/Actions access and workflow permissions. A failed verification does not delete or replace a published version.

References: [GitHub NuGet authentication and permissions](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-nuget-registry), [release asset downloads](https://docs.github.com/en/rest/releases/assets), [NuGet package-content API](https://learn.microsoft.com/en-us/nuget/api/package-base-address-resource).
