# Security policy

YMD Video Preflight is an early-stage, local-first tool. It opens media using a
separately installed FFmpeg. Use a maintained FFmpeg build, do not run the
application with unnecessary privileges, and only open files you are authorized
to handle. The Windows portable prerelease is unsigned; its published SHA-256
checks the bytes, not the identity of a code signer.

## Supported scope

Please report problems in the current published prerelease or current default
branch. Older prereleases are not maintained separately. There is no guaranteed
response or remediation time for this volunteer project.

## Report privately

If GitHub shows **Report a vulnerability** under the repository's
[Security advisories](https://github.com/engyousefmd-netizen/ymd-video-preflight/security/advisories),
use that private channel. Do not post exploitable details in an open issue. If
the private button is not available, open a minimal issue requesting a private
contact route, with no technical details, attachments, sensitive filenames,
credentials, or client content.

Include the affected version, OS and FFmpeg version, what a user would be
affected by, and a redacted or synthetic reproduction if appropriate. Do not
send footage you are not allowed to share. If the defect is in FFmpeg itself
rather than YMD, refer to [FFmpeg's security information](https://ffmpeg.org/security.html).
