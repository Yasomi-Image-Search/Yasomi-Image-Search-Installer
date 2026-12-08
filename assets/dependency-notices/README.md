# Reviewed upstream notice supplements

These are complete original license texts at the exact Git revisions recorded in the corresponding registry packages' `.cargo_vcs_info.json`. `manifest.json` binds each file's SHA-256 and pinned source URL to its crate name, version, repository and packaged revision. The inventory copies a supplement only when all those identities match; altered text fails its checksum. There are no runtime upstream-license downloads.

The original packaged notices are retained, including nested SDK licenses. Dart's embedded SDK BSD notice is independent of dart-sys's MIT/Apache terms. A nested third-party notice by itself does not satisfy a missing crate-level license record.

The inventory conservatively covers Cargo's resolved build/test/runtime graph. Exact normal/build release dependency trees accompany hosted review artifacts; they do not prove every resolved package is linked into a shipped runtime executable. The three unresolved optional records drm-fourcc 2.2.0, libseat 0.2.4 and libseat-sys 0.2.0 had no license text in their pinned upstream trees and are absent from the reviewed clients' selected release trees. Their missing texts remain explicit, with no generic replacement. skia-bindings records its packaged dirty-VCS flag; the pinned upstream license does not assert an exact source-tree match for those dirty changes.

Flutter/Dart root texts were reviewed from the checksum-matched published source archives and their recorded Git revisions. The BSD SDK file was also present in the dart-sys archive itself. Root project GPL, Slint, engine and font notices remain separately preserved with corresponding source.
