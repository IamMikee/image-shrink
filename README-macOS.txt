ImageShrink 1.0 for macOS ({architecture})
==========================================
Unzip the release in Finder and drag ImageShrink.app to Applications.
This build runs locally and includes its Python runtime and image codecs.
Use an arm64 build for Apple silicon or an x86_64 build for an Intel Mac.

First launch
------------
This app has no Developer ID signature or Apple notarization. Only open
a copy whose source you trust. On versions of macOS that offer the option,
Control-click (right-click) ImageShrink.app, choose Open, then confirm Open.
If macOS blocks it, try launching once, then go to System Settings >
Privacy & Security. Find the entry for ImageShrink, choose Open Anyway
if available, and confirm. Managed Macs may restrict this option.
https://support.apple.com/guide/mac-help/mh40616/mac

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
"$APP" --cli "photo.jpg" "graphic.png" --format avif --target-mb 1 --rename
"$APP" --help

Exit codes are 0 for success, 1 for cancellation or fatal errors, and 2
for per-file errors. Ctrl+C finishes images already in progress.

