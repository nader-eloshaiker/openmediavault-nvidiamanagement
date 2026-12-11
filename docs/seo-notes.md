# Search visibility notes

Maintainer notes for the GitHub settings and the Pages site. Excluded from
the Pages build in `_config.yml`, with `design.md` and
`testing-driver-install.md`, which are read on GitHub.

## Repository description (About box)

> OpenMediaVault 8 plugin for NVIDIA GPUs: load, memory, temperature, the programs and containers using the card, driver checks, one-click driver install and email alerts.

Website field: `https://nader-eloshaiker.github.io/openmediavault-nvidiamanagement/`.

## Topics

`openmediavault`, `omv`, `openmediavault-plugin`, `nvidia`, `nvidia-gpu`,
`nvidia-smi`, `nvidia-driver`, `gpu-monitoring`, `nvenc`, `plex`,
`jellyfin`, `docker`, `nas`, `homelab`, `self-hosted`, `debian`

## Social preview

`docs/images/banner.png` (1600×840): the site's preview image
(jekyll-seo-tag og:image) and GitHub's social preview. Upload it under
Settings › General › Social preview (GitHub has no API for it). The
banner and icons are drawn in the family style of the other plugin sites
(papaya, near-black and blue), not in NVIDIA's colours or with its logo.

## Search phrases targeted

- OpenMediaVault NVIDIA driver install / OMV 8 NVIDIA driver
- OpenMediaVault GPU monitoring / nvidia-smi web interface NAS
- NVIDIA GPU disappears after kernel update / DKMS driver missing
- which container is using my GPU / docker GPU memory usage
- Plex / Jellyfin hardware transcoding NVIDIA OpenMediaVault
- NVIDIA Xid error meaning

## Google Search Console

The site uses the same HTML verification file as the other plugin sites
(`googlef4b3a21d0a442387.html`): Google's file belongs to the account, not
to the site. In Search Console, add the URL-prefix property
`https://nader-eloshaiker.github.io/openmediavault-nvidiamanagement/`,
verify it with the HTML file, then submit `sitemap.xml`.

## On-page setup

- The home page has its own search title and description in its front
  matter.
- Every page shares `images/banner.png` as its link preview image.
- The home page adds SoftwareApplication structured data
  (`_includes/software-jsonld.html`): free, GPL-3.0, OpenMediaVault 8.
- No visitor counter. Search Console shows search clicks and impressions.
- Icons: `favicon.svg` is the source. `favicon.ico` (16, 32, 48 px),
  `favicon-32.png` and `apple-touch-icon.png` (180 px) are rendered from it.
- `sitemap.xml` comes from jekyll-sitemap. Crawlers only read `robots.txt`
  at the domain root, which this project site doesn't have, so they don't
  find the sitemap line in the `robots.txt` that jekyll-sitemap makes. Submit
  `sitemap.xml` in Search Console instead.
- The site says it is not made by NVIDIA, and links to the QNAP plugin
  site where it helps a reader.
