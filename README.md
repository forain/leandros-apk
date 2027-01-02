# leandros-apk

Signed [Alpine](https://alpinelinux.org) APK repository with the custom packages for LeandrOS. Packages are built
in `alpine:edge` containers on GitHub Actions (x86_64 and aarch64, native runners) and published to GitHub Pages.
Package names never reuse an Alpine name.

Repository line: `https://forain.github.io/leandros-apk/edge/leandros`

## Packages

| package | what |
|---|---|
| `rpi-ffmpeg` (+ `-libs`, `-tools`, `-dev`) | FFmpeg 8.1 with the Raspberry Pi V4L2-request HEVC hwaccel and SAND formats (jc-kynesim/rpi-ffmpeg), sonames libavcodec.so.62 etc. |
| `rpi-ffmpeg9` (+ `-libs`, `-tools`, `-dev`, `-dbg`) | aarch64 only. FFmpeg 9.1 (Alpine's tarball, patches and configure line) with the Raspberry Pi patch set rebased onto n9.1 (V4L2 DRM_PRIME `hevc_v4l2m2m`, V4L2-request HEVC, SAND). `-libs` provides and replaces Alpine's `ffmpeg-lib*` names (libavcodec.so.63 etc.), `-tools` provides `ffmpeg`. |
| `mesa-leandros` (+ `-dri-gallium`, `-egl`, `-gles`, `-gbm`, `-vulkan-virtio`, `-vulkan-broadcom` (aarch64), `-vulkan-intel`, `-vulkan-nouveau`, `-vulkan-radeon`, `-dri-radeonsi`, `-va-radeonsi` (x86_64), `-dev`, `-dbg`) | Mesa 26.3.3 with LeandrOS patches: zink, virgl, softpipe, v3d/vc4 + v3dv on aarch64, iris + ANV + NVK on x86_64, Venus. Subpackages provide Alpine's `mesa-*` names. `-dbg` is published as a GitHub Release (`dbg-mesa-leandros-<ver>`), not on Pages. |
| `linux-pam-leandros` | Alpine's `linux-pam` with `unix_chkpwd` setuid root (Alpine: setgid `shadow`), because LeandrOS has `/etc/shadow` as root:root 0600 and no group `shadow`. Provides and replaces `linux-pam`; headers and manuals stay Alpine's |
| `gvfs-leandros` (+ `-lang`) | Alpine's `gvfs` without OneDrive, Google, online accounts and the password store (they bring GTK 4, libadwaita and gnome-keyring). Trash, sftp and the udisks2 monitor stay; Alpine's split backends (`gvfs-smb`, `gvfs-dav`, ...) still fit. Provides and replaces `gvfs` |
| `llocate` | `locate` and `updatedb` of our own (forain/llocate): trigram index over zstd-compressed paths. Conflicts with Alpine's `plocate`, `mlocate` and `findutils-locate`. A daily job is in `/etc/periodic`; without a cron run `updatedb` by hand |
| `libfprint-validity` (+ `-dev`, `-setup`) | libfprint master 6f9479c3 plus the 138a:00ab Synaptics/Validity driver of the unmerged upstream MR !626, pinned at commit fa2892d9f854a811b1f160c832831858469a01fc. Provides and replaces Alpine's `libfprint` (same soname) so Alpine's `fprintd` works unchanged. `-setup` ships `fprint-validity-setup`: after an explicit y/N consent it downloads the vendor-derived runtime data (libfprint-validity-data, pinned commit) and, only for a factory-empty sensor, HP's firmware extension from SoftPaq sp135736, with sha256 checks. None of that data is in this repository or in any package. |
| `cosmic-comp-leandros`, `cosmic-idle-leandros` | Alpine 1.12.0 `cosmic-comp` / `cosmic-idle` (same tarball and checksum, generated from Alpine's APKBUILD) plus the LeandrOS patches (comp: weak toplevel window, frame callbacks while DPMS off, idle inhibit ignores powered-off outputs, a too large corner radius is reduced to fit, windows with an outline of their own (skins) keep their size and get no border, render margin follows the refresh rate, cheaper blur levels, smithay: fences once per frame and damage-sized scissor; idle: screen-off inhibit does not wake). comp is built with `--no-default-features` (no systemd/logind). Provide and replace Alpine's names at Alpine's exact version. |

`rpi-ffmpeg-libs` replaces Alpine's `ffmpeg8-lib*` files and has a higher provider priority; install it
explicitly (`apk add rpi-ffmpeg-libs`) to select it.

## Use on Alpine / LeandrOS

```sh
wget -O /etc/apk/keys/leandros-apk-20261201.rsa.pub \
  https://forain.github.io/leandros-apk/keys/leandros-apk-20261201.rsa.pub
echo https://forain.github.io/leandros-apk/edge/leandros >> /etc/apk/repositories
apk update && apk add rpi-ffmpeg-libs rpi-ffmpeg-tools
```

Public keys are in `keys/` (and at `/keys/` on the Pages site). The key file name must stay as is: apk matches
signatures by it.

## Layout and CI

- `leandros/<pkg>/APKBUILD`: aports-like recipes.
- `ci/build.sh`, `ci/publish.sh`: run inside `alpine:edge@<digest>` (`ci/ALPINE_DIGEST`).
- `.github/workflows/build.yml`: PRs build with a throwaway key; pushes to `main` build with the real key (GitHub
  Environment `publish`, main only), then assemble the signed index per arch and deploy to Pages. Source tarballs
  are archived in the Release `distfiles`.
- Only changed packages are built: `ci/plan.sh` maps changed files to packages (a recipe or its smoke test to that package,
  the build and publish scripts to one small canary). To build everything, run the `build` workflow with an empty `pkgs`.
- Only `actions/*` actions, pinned by commit SHA, kept current by Dependabot.

Add a package: create `leandros/<name>/APKBUILD` (with `sha512sums`), open a PR, merge after CI is green.

## Licenses and source

Recipes: MIT (LICENSE). Packaged software keeps its own license; see [SOURCES.md](SOURCES.md) for source availability
(GPL).

## Automatic updates

`.github/workflows/autoupdate.yml` runs daily (and on `workflow_dispatch`): `ci/autoupdate/detect.py` compares every
`leandros/<pkg>/autoupdate.toml` upstream with the recipe (apk version semantics), `bump.py` rewrites the recipe in an
`alpine:edge` container (real checksum fetch, patches re-applied, already-upstream patches dropped, sha512 cross-check
against Alpine's APKBUILD), a PR `autoupdate/<pkg>` is opened, `build.yml` (build + package tests, required check `ci-ok`) is dispatched on that branch, and `gh pr merge --auto --squash` lets GitHub merge only when that check is green (branch protection on `main`: `ci-ok` required, up to date).
Policy per package (`[policy] mode` in `autoupdate.toml`): `auto` arms auto-merge once the PR is opened and
the bump level is in `auto_levels` (then dispatches the publish), `manual` leaves the PR for a human, `issue` only
opens an issue. A bump that cannot be applied opens or refreshes an issue and is not proposed. Without a GitHub App the
workflow uses `GITHUB_TOKEN`; set the variable `AUTOUPDATE_APP_ID` (+ secret `AUTOUPDATE_APP_KEY`) to switch to App mode.
Variable `AUTOUPDATE_ENABLED=false` stops it.

Alpine revisions: a recipe whose `provides=` carries an Alpine revision (`name=VER-rN`, from `_alpver` or from our own
`$pkgrel`) and that tracks an aport (`kind = "alpine"`, or `[recipe] alpine` for the tag kinds) is also bumped when Alpine
rebuilds the same pkgver with a higher pkgrel (a soname rebuild, a patch, a dependency change). `detect.py` proposes
`<pkg>: upgrade to VER-rN`; `bump.py` sets the revision variable (`[recipe] alpine_rev_var`, else our pkgrel is raised to at
least Alpine's rN, otherwise by 1), and copies what Alpine changed between the two aports commits as far as the recipe copies
it: makedepends, configure options, local patch files with their source= entries. Any other change in the aport fails the
bump, which opens or refreshes an issue with the diff (nothing is skipped silently). `pin.skip` holds a version or a
`VER-rN`. A newer pkgver is the normal version path whatever its revision. `ci/check-alpine-match.py` prints
`REVISION BEHIND` (a warning, never a failure) for a recipe whose provides revision is below Alpine edge's; the next daily run
proposes the bump. `alpine-follow` recipes compare Alpine's whole APKBUILD and already follow every revision.

All packages currently use policy `auto` (decision 2026-12-18), including Mesa (every level), e2fsprogs, libfprint-validity
and rpi-ffmpeg9. The safety gates are automatic: a bump merges only when build + package tests pass in the same run, a
patch that no longer applies (or a failed build) opens/refreshes an issue instead, and an Alpine sha512 mismatch aborts
the bump. To make a package PR-only again, set `mode = "manual"` (or `auto_levels`) in its `autoupdate.toml`.

## Following Alpine aports (version-match rule)

A patched package that has an Alpine counterpart must carry Alpine edge's version. `*-leandros` recipes with
`alpine.ref` are generated by `ci/autoupdate/follow.py` from Alpine's APKBUILD at the pinned aports commit: pkgname becomes
`<name>-leandros`, pkgver is Alpine's, `provides="<name>=$pkgver-r<Alpine pkgrel>"`, `replaces`, `provider_priority=100`, our
`*.patch` files are appended to `source=`, and `delta.sh` applies the small per-package delta (features, arch, options).
The committed APKBUILD is the generated one (CI re-generates and compares). `autoupdate.toml` uses `kind = "alpine-follow"`:
a change of Alpine's APKBUILD regenerates the recipe, a patch that no longer applies opens an issue and publishes nothing.
`ci/check-alpine-match.py` (job `alpine-match`, required by `ci-ok`) compares every recipe's `provides=` with the Alpine
edge APKINDEX (x86_64 and aarch64); deliberate skews are listed with a reason in `ci/alpine-match.exempt`.
