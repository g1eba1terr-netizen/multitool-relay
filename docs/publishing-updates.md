# Publishing Relay updates

Relay uses a project-specific release key, **not** a Windows Authenticode certificate. Windows may still warn about the first installer downloaded by hand. The updater trusts only updates signed with the public key embedded in the installed copy. A checksum on its own is not accepted as an update signature.

## Publish a version

### One-command route

After pushing the version commit to `main`, run the publisher on the Windows account that owns the release key. It builds, tests and signs, then verifies the uploaded assets while the GitHub release is still a draft.

```powershell
powershell.exe -NoProfile -File .\installer\publish-update.ps1 -Tag vX.Y.Z-beta.N -NotesFile .\release-notes.md
```

Use `-WhatIf` to preview the action. This command requires the same Windows build tools as Setup plus an authenticated GitHub CLI. It never replaces an existing release tag.
### Manual route

1. Keep the installer metadata and WidgetVersion in sync, commit the version, and run the Windows widget and installer tests.
2. Build a new EXE on Windows. Sign only that tested build, on the Windows account that owns the protected release key:

   ```powershell
   powershell.exe -NoProfile -File .\installer\build.ps1 -OutputDirectory .\installer\dist\next
   powershell.exe -NoProfile -STA -File .\installer\test-package.ps1 -Executable .\installer\dist\next\MultiTool-Relay-Setup.exe
   powershell.exe -NoProfile -File .\installer\sign-update.ps1 -Executable .\installer\dist\next\MultiTool-Relay-Setup.exe -Tag vX.Y.Z-beta.N
   ```

   Replace `vX.Y.Z-beta.N` with the exact version shown in the EXE's Properties. The signer rejects a mismatched version and never overwrites a previous signed manifest.
3. On GitHub, create a draft release for that exact tested commit and tag. Attach **MultiTool-Relay-Setup.exe**, **relay-update.json**, and **relay-update.json.sig**. The public SHA-256 file and offline guide are optional for users but recommended. Check the uploaded EXE digest, then publish the draft as a prerelease for beta tags, or as a normal release for stable tags. A git push alone does not trigger client updates.
4. Do not replace an installer or its update assets after publication. Fixes go out under a new version. Clients reject older versions and changed or unsigned manifests.

## Which releases can install automatically

Users can check releases and configure notifications under Settings → Updates. To install compatible releases automatically, they separately opt in after installing an EXE with updater support. The first updater can replace the widget, its display data and icons, the guide and Setup. A release that changes the bridge, worker, model protocol, Python or a dependency requires the regular installer. An opted-in client waits for MultiTool, OpenCode and T3 to close and for the local bridge port to be free; it never closes those apps on the user's behalf. Beta installations can move to newer beta or stable releases; stable installations do not switch to beta automatically.

## Protect the release key

The public pin `installer/update-public-key.xml` goes in the repository. The private key is outside the repo and protected with Windows DPAPI for the current Windows account. Do not upload it to GitHub or copy it into a release. Keep the publishing Windows account and its recovery access safe. A DPAPI blob alone is **not** a portable backup: it cannot normally be restored on a different account or computer. If the private key is lost or compromised, stop publishing updates with that pin. Users need to install a new verified installer with a replacement pin manually; simply generating a new key will not recover existing updaters.