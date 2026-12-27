First-Time Launch on Mac
========================
ImageShrink 1.1.0 for macOS ({architecture})

1. Unzip the release in Finder. Keep ImageShrink.app and
   Unblock_ImageShrink.command together in the extracted folder.
2. Double-click Unblock_ImageShrink.command. When Terminal shows the
   green confirmation, double-click ImageShrink.app normally. You can
   then move ImageShrink.app to Applications.

To open it using System Settings, try opening ImageShrink.app once.
Then open System Settings > Privacy & Security, scroll to Security,
choose Open Anyway for ImageShrink, and confirm.

Use these steps for a copy from the official ImageShrink release that
you trust. The app has no Developer ID signature or Apple notarization.
https://support.apple.com/guide/mac-help/mh40616/mac

This build runs locally and includes its Python runtime and image codecs.
Use an arm64 build for Apple silicon or an x86_64 build for an Intel Mac.

Compress images
---------------
Double-click the app, drop files or folders into the window, choose a preset
and click Compress Images. You can also drop files or folders directly onto
the app icon for immediate Balanced compression. Finder requests received
during a batch are queued. Stop finishes active files and clears the queue.
Allow access to the selected folder when macOS asks.

Supported still images include JPG/JPEG, PNG, WebP and AVIF. Originals stay
in place. Results go into compressed_output inside the chosen folder or
beside selected files. Include subfolders mirrors the source tree there.
Overwrite replaces earlier results. Auto-rename keeps older results.

Balanced caps the long edge at 2560 px. Ultra starts at 2048 px and can
reduce dimensions further to reach 1,000,000 bytes. Original Dimensions
keeps pixel dimensions. For pixel-exact PNGs, use Original Dimensions.
Incompatible size and dimension limits produce a file error. Already
optimized copies retain their original metadata, including any GPS data.

In Advanced Options, enter a target such as 250 KB or 1.5 MB. Leave the
field blank or enter 0 to switch off the limit. Save Preset... makes your
settings available in the preset dropdown and in Terminal. Select a
saved preset and choose Delete Preset to remove it.

Finder Quick Action
-------------------
1. In Automator, choose File > New > Quick Action.
2. Set the workflow to receive "files or folders" in "Finder".
3. Add Run Shell Script. Choose /bin/zsh and pass input "as arguments".
4. Replace the sample script with this line (including the quotes):

   /usr/bin/open -a "/Applications/ImageShrink.app" "$@"

5. Save as "Compress with ImageShrink". Select files or folders in Finder,
   Control-click and choose Quick Actions > Compress with ImageShrink.
   If necessary, enable the action under Finder's Quick Actions > Customize.

Terminal
--------
APP="/Applications/ImageShrink.app/Contents/MacOS/ImageShrink"
"$APP" --cli "$HOME/Pictures/Exports" -r --preset ultra
"$APP" --cli "photo.jpg" "graphic.png" --format avif --target-kb 300 --rename
"$APP" --cli "photo.jpg" --preset "Shopify Product WebP" --target-mb 1.5
"$APP" --help

Exit codes are 0 for success, 1 for cancellation or fatal errors, and 2
for per-file errors. Ctrl+C finishes images already in progress.

