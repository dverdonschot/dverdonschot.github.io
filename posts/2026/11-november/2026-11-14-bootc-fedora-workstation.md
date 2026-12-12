---
title: "Bootc: My Fedora Workstation Is a Container Image Now"
date: 2026-11-14
description: What bootc containers are, why an immutable core keeps a workstation predictable, how the image, Flatpak and Nix layers stay flexible - and how updates now stage themselves in the background.
tags: [Linux, Fedora, bootc, Immutable, Containers, Nix]
image: /images/blog/2026/bootc-layers-hero.webp
imageAlt: "Realistic cartoon home office at dusk — a man in a plaid shirt leans back at his desk beside a retro computer whose tower is a stack of translucent labeled blocks: $HOME + /etc on top, then /nix, /var, and a glowing foundation block /usr — the atomic image etched with a penguin; a small robot helper beside the keyboard holds a freshly printed green checkmark label"
---

My workstation runs Fedora, but the operating system on it is a container image I build myself: a plain `Containerfile`, a weekly CI job, and a signed image in a registry that the machine boots from. The whole thing lives in [github.com/dverdonschot/fedora-gnome-bootc-ewt](https://github.com/dverdonschot/fedora-gnome-bootc-ewt) - this post is the tour: what bootc is, why an immutable core suits a workstation, what is still rough for people who are not comfortable in a terminal, and how the setup splits into a core that updates itself plus a Nix layer for everything that moves faster.

## A few words on the vocabulary

If the terms below are new to you, these are the short versions (the hands-on post has the full table with links):

| Term | What it means |
|---|---|
| ostree-native container | Fedora's way of putting an immutable system inside a container image: `/usr` comes from the image, everything mutable lives elsewhere |
| rpm-ostree | the client-side tool on Fedora Atomic that stages image updates, keeps rollbacks and merges config |
| rebase | switching a machine to a different image and rebooting into it; fetching a newer build of the current image is an upgrade |

## What a bootc container actually is

A bootc image is an ordinary container image that happens to contain a whole operating system: kernel, systemd, desktop, the lot. You build it with `buildah` or Podman, push it to a registry, and the machine boots *that image* - not a mixture of the image plus whatever was installed on top later.

**The system is one artifact.** `/usr` arrives as a single unit from the registry, so there is no "I installed this package last March" state to reconcile. An upgrade means: pull the next image, stage it, boot into it.

**Configuration and data live outside the artifact.** OSTree three-way-merges `/etc` when it creates or finalizes a deployment, so your edits survive. `/var` is seeded once on first install, and `$HOME` is yours. The image can be thrown away and replaced without touching what you care about.

**The build pipeline is the container pipeline.** The OS build can reuse the container workflow: a `Containerfile`, a CI job, a registry, a signature. Caching, digests and keyless signing apply to the OS too.

## Why an immutable core suits a workstation

Immutability buys a property that is hard to get otherwise: **the system is exactly what was built, every time.** There is nowhere for drift to hide - a change means a new image, and a new image means a commit to a `Containerfile` that shows up in a `git diff`. My own Tailscale install made this concrete: it used to be layered on by hand, which both drifts and blocks clean updates, so it moved *into* the image. Now it arrives with every build.

Updates also stop being a gradual mutation and become a swap. The previous deployment stays on disk, so a bad update is one reboot away from being undone - no package database surgery, no wondering which of forty updates broke something. And because CI builds the image from a clean checkout every week, an install from the same image digest reproduces the `/usr` I run, months later.

## Modularity: swap one layer, keep the rest

Immutability sounds rigid, and it is - for the part you *want* to be rigid. The flexibility comes from splitting the machine into layers that update independently:

```text
┌──────────────────────────────────────────────────────┐
│  $HOME + /etc      your data and config, always yours│
├──────────────────────────────────────────────────────┤
│  /nix              CLI/dev toolchain, managed        │
│                    separately, no OS reboot          │
├──────────────────────────────────────────────────────┤
│  /var              Flatpaks (GUI apps), updates with │
│                    `flatpak update`, no reboot       │
├──────────────────────────────────────────────────────┤
│  /usr              the atomic image: kernel, desktop,│
│                    daemons. Replaced as a whole.     │
└──────────────────────────────────────────────────────┘
```

Each row has its own cadence: the kernel and system daemons change slowly and must change together, GUI apps move fast in `/var`, and version-sensitive developer tools live in `/nix`. A change in one row never forces a reboot of the others.

Variants are cheap because the "system" is just a `Containerfile` plus a few overlay files: a different desktop, a kiosk setup or a gaming machine is mostly one `FROM` line and one package block, and machine-specific bits - kernel arguments, service defaults - are declarative files in the repo rather than commands someone has to remember.

## Updates now stage themselves

Two automatic pieces meet in the middle:

**The image publishes itself.** CI rebuilds every Monday at 04:30 UTC, pulls the latest Fedora base, and pushes a fresh signed image to `ghcr.io`.

**The machine stages itself.** The image ships `AutomaticUpdatePolicy=stage` plus an enabled `rpm-ostreed-automatic.timer`: about an hour after boot, and then once a day while the machine is on, rpm-ostree downloads and unpacks the next deployment in the background. What it does *not* do is reboot me - the new deployment simply boots at the next power-on. For a workstation that is only on for a few hours a day, that is the right shape: leave it on for the timer and the update is ready for a later reboot.

You can watch it work with `rpm-ostree status`, which shows the staged deployment waiting. Flatpaks and the Nix toolchain are deliberately outside this loop. Flatpaks update with `flatpak update`; the Nix profile is managed separately from `nix/apps.nix`. Neither needs an OS reboot. Prefer to trigger the OS update yourself? `bootc upgrade` pulls and stages on your command - see the [hands-on post](/blog/2026-12-10-bootc-hands-on-build-your-own-image.html) for the update commands and rollout details.

## My setup: fedora-gnome-bootc-ewt

One `Containerfile` builds the image from Fedora's GNOME base, ends its build steps with `bootc container lint`, and is published by CI with keyless cosign signing. That gives me a signature tied to the GitHub workflow without a long-lived private signing key to manage. I verify the published image with `cosign verify`, pinning both the GitHub OIDC issuer and this repository's workflow identity. Signing the image alone does not configure other machines to enforce that signature; client-side enforcement also needs a container policy. Packages are installed with `dnf5` rather than `rpm-ostree install`, which does not work inside container builds.

I will not repeat the build recipe here - the [companion post](/blog/2026-12-10-bootc-hands-on-build-your-own-image.html) is the step-by-step: building your own Containerfile, verifying its signature, installing the image, switching between desktops, and where Flatpak, Homebrew and Nix fit in. What belongs on *this* page is the picture of how the pieces stack:

![Diagram of the bootc setup: the Containerfile built from the Fedora base image, rebuilt and signed weekly by CI, published to ghcr.io, with the workstation below showing /usr as the atomic image and /etc, /var and /nix as the mutable layers on top](/images/blog/2026/bootc-layers.svg)

## The flexible layer: nix/apps.nix

One piece of the stack deserves its own paragraph: the image ships Fedora's `nix` packages, but the Nix store lives outside the image - so anything installed there survives rebases and never bloats the artifact. My user toolchain is declared in [`nix/apps.nix`](https://github.com/dverdonschot/fedora-gnome-bootc-ewt/blob/main/nix/apps.nix). **This is not a flake**; it is a plain Nix expression selecting packages from the NixOS 25.11 branch. The companion post covers where Flatpak, Homebrew and Nix each fit.

That is the shape of it: a small core that rebuilds and stages itself, with the fast-moving pieces stacked on top, each following its own update path.

## Where the experience is still rough

Based on what I hit myself, especially for someone who does not want to recover a workstation from a terminal:

- **Installing still feels like a text adventure.** A fresh install is `bootc install to-disk` with a device path; adopting an existing Fedora Atomic install starts with a rebase using the unverified registry transport. Both are terminal-only, and enforcing signatures on later pulls needs additional client policy.
- **Kernel arguments do not follow a rebase.** Install-time kargs from the image apply at `bootc install` only; on the rebase path they have to be applied once by hand.
- **`/var` seeding surprises people.** Flatpaks are only seeded on first install and never refreshed by upgrades, so I ship a manifest and a small installer script instead of baking them in.
- **Offline installation has another learning curve.** [Image Builder can create ISOs from bootc containers](https://osbuild.org/docs/developer-guide/projects/image-builder/advanced/bootc/isos/), but that is a separate build process rather than a point-and-click installer for a custom workstation.

## Where this is heading

The remaining work is mostly about onboarding: a friendlier install flow, smoother kernel-argument handling across rebases, and an easier route from a custom image to a USB installer. Until then the shape stays the one I would recommend today - a small immutable core that updates itself in the background, and whatever changes fast stacked above it.
