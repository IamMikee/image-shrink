ImageShrink 1.1.0 for Windows x64
================================
Extract the ZIP to a folder you plan to keep. Double-click ImageShrink.exe.
Everything runs locally. No installation, Python, extra codecs or internet
connection is needed. The single executable extracts its runtime to the
Windows temporary folder at launch.

Choose a folder, select individual files, or drop them into the window.
Choose a preset and click Compress Images. JPG/JPEG, PNG, WebP and AVIF
still images are supported. Animations are skipped to avoid losing frames.
Stop finishes images already in progress. Originals stay in place.

Output goes in compressed_output under the chosen folder. Recursive jobs
mirror the folder tree there. Individually selected files use their own
parent folders. Scans skip compressed_output and compressed_output_*.
Overwrite replaces previous results. Auto-rename keeps older versions.
Conflicting names within one batch get numbers automatically.

Settings
--------
Balanced caps the long edge at 2560 px (JPEG Q80, WebP/AVIF Q82).
Ultra caps it at 2048 px and targets 1,000,000 bytes.
Original Dimensions keeps the pixel dimensions. JPEG, WebP and AVIF
still use lossy compression. Custom lets you choose the settings.
In Advanced Options, enter a target such as 250 KB or 1.5 MB. Leave the
field blank or enter 0 to turn the limit off. One KB is 1,000 bytes and
one MB is 1,000,000 bytes. For lossy formats, the target search can use
Q45 through Q92. A quality override sets the upper bound up to Q92.
Dimensions can shrink further if needed to meet the target. PNG uses a reduced
palette when useful. Lossless PNG skips palette reduction. Set max edge
to 0 as well to prevent resizing. If the size limit conflicts with locked
dimensions or lossless PNG, the file is reported and no oversized result
is written. Choose WebP or AVIF for smaller photographic PNGs.

Choose Save Preset... to keep the current settings under a name. Saved
presets appear in the dropdown. Select one and choose Delete Preset to
remove it. Presets are stored in .imageshrink/presets.json in your home
folder and can also be loaded by name from the command line.

Re-encoding applies EXIF orientation and removes metadata including GPS.
Compatible ICC profiles are retained. JPG conversion uses a white background.
When a same-format re-encode would not shrink a file and the original fits
the target, ImageShrink copies the original bytes instead. These copies
retain ALL original metadata and dimensions. Review before sharing.
Results depend on content. Check fine text, gradients and color before use.

Windows Send To
---------------
1. Copy ImageShrink.exe in File Explorer (Ctrl+C).
2. Press Win+R, type shell:sendto and press Enter.
3. Right-click empty space and choose Paste shortcut. Rename the shortcut
   ImageShrink. Keep the original executable in its permanent location.
4. Select files or folders, right-click, then Send to > ImageShrink.
   Windows 11 may put Send to under Show more options.
Dropping paths onto the EXE also opens a compact progress window.

Command line
------------
Use --cli for headless operation. This is a Windows GUI executable, so some
interactive shells return immediately. In PowerShell pipe to Out-Host to
wait, then read $LASTEXITCODE. In cmd.exe use start "" /wait ImageShrink.exe
followed by the same arguments. Batch files can call the EXE directly.

.\ImageShrink.exe --cli "C:\Photos" -r --preset ultra | Out-Host
.\ImageShrink.exe --cli "a.jpg" "b.png" --format avif --target-kb 300 | Out-Host
.\ImageShrink.exe --cli "a.jpg" --preset "Shopify Product WebP" --target-mb 1.5 | Out-Host
.\ImageShrink.exe --cli "C:\Art" --format webp --quality 85 --max-size 1800 --output-dir "D:\Exports" --rename | Out-Host
.\ImageShrink.exe --help | Out-Host

--preset NAME      --format keep|webp|avif|jpg   --quality 50..95
--max-size PIXELS  --target-kb KB or --target-mb MB (0 disables)
--recursive or -r  --output-dir FOLDER    --overwrite or --rename
--lossless-png     --cli                  Ctrl+C requests a graceful stop

Exit 0 means success (including an empty scan), 1 means a fatal input,
usage error or cancellation, and 2 means one or more file errors. Savings
include only successful files. Converting formats can increase file size.

